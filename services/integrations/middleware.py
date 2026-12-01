import os
import logging
from pathlib import Path
from rapidfuzz import fuzz
from decimal import Decimal
from sqlalchemy import select, delete
from sqlalchemy.orm import Session
from curl_cffi import requests
from ..base import ServiceBase
from ..parser.mocParser import Parser
from ..db.dbWorker import PgWorker
from ..db.models import (
    Source, FoundProduct, ProductMatch, MasterProduct, Task,
)
from services.db.repositories import (
    MasterProductRepo, FoundProductRepo, TaskRepo, MatchRepo, CategoryRepo,
)

logger = logging.getLogger(__name__)


class IngestionService(ServiceBase):
    MATCH_THRESHOLD = 0.6

    def __init__(self, db_worker: PgWorker, parser: Parser):
        self.db = db_worker
        self.parser = parser
        self._source_cache = {}

    def _normalize_keys(self, raw: dict) -> dict:
        return {k.lower(): v for k, v in raw.items()}

    def _extract_by_keywords(self, raw: dict, keywords: tuple[str, ...]) -> str | None:
        for key, value in raw.items():
            for kw in keywords:
                if kw in key and value is not None:
                    return str(value)
        return None

    def _to_decimal(self, v) -> Decimal | None:
        if v is None:
            return None
        if isinstance(v, (int, float)):
            try:
                return Decimal(str(v))
            except (ValueError):
                return None
        if isinstance(v, str):
            cleaned = v.replace(" ", "").replace(",", "").replace("\u20bd", "").strip()
            try:
                return Decimal(cleaned)
            except (ValueError):
                return None
        return None

    def _calc_discount(self, price, old_price) -> Decimal | None:
        if price and old_price and old_price > 0:
            pct = (old_price - price) / old_price * 100
            return pct.quantize(Decimal("0.01"))
        return None

    def _extract_model_from_name(self, name: str) -> str | None:
        if not name:
            return None
        parts = name.split(",")
        if len(parts) < 2:
            return None
        brand_part = parts[0].strip()
        rest = parts[1].strip()
        brand_words = set(brand_part.lower().split())
        model_words = [w for w in rest.split() if w.lower() not in brand_words]
        if model_words:
            return " ".join(model_words)
        return None

    def normalize_to_offer(self, raw: dict, source_code: str) -> dict:
        raw_lower = self._normalize_keys(raw)

        name = self._extract_by_keywords(raw_lower, ("name", "fullName", "shortName", "title", "product"))
        description = self._extract_by_keywords(raw_lower, ("description", "desc", "summary", "about"))
        price = self._extract_by_keywords(raw_lower, ("price", "cost", "amount"))
        old_price = self._extract_by_keywords(raw_lower, ("oldprice", "previousprice", "wasprice", "was", "compareprice"))
        brand = self._extract_by_keywords(raw_lower, ("brand", "manufacturer", "maker"))
        model = self._extract_by_keywords(raw_lower, ("model", "sku", "article"))
        category = self._extract_by_keywords(raw_lower, ("category", "cat", "type", "kind"))

        if not model and name:
            model = self._extract_model_from_name(name)

        price_dec = self._to_decimal(price) if price else None
        old_price_dec = self._to_decimal(old_price) if old_price else None
        discount = self._calc_discount(price_dec, old_price_dec)

        used_keys = {
            "name", "title", "product",
            "description", "desc", "summary", "about",
            "price", "cost", "amount",
            "oldprice", "previousprice", "wasprice", "was", "compareprice",
            "brand", "manufacturer", "maker",
            "model", "sku", "article",
            "category", "cat", "type", "kind",
            "id",
            "_source_code",
        }

        attributes = {}
        for key, value in raw_lower.items():
            if value is None:
                continue
            if key in used_keys:
                continue
            if any(kw in key for kw in used_keys):
                continue
            if isinstance(value, (dict, list)):
                attributes[key] = value
            else:
                attributes[key] = str(value)

        if brand:
            attributes["brand"] = brand
        if model:
            attributes["model"] = model
        if category:
            attributes["category"] = category

        attributes["_source_code"] = source_code

        return {
            "source_code": source_code,
            "external_article": str(raw.get("id", "")),
            "name": name or "Unknown",
            "description": description,
            "url": None,
            "attributes": attributes,
            "current_price": price_dec,
            "current_availability": "in_stock",
            "price_before_discount": old_price_dec,
            "discount_percent": discount,
        }

    def download_html_from_url(self, url: str) -> Path | None:
        try:
            logger.info("Скачиваю HTML с URL: %s", url)
            response = requests.get(url, timeout=30, headers={"User-Agent": "Mozilla/5.0"})
            response.raise_for_status()
            
            html_path = Path(self.HTML_PATH)
            html_path.mkdir(parents=True, exist_ok=True)
            filename = f"wb_scan_{len(os.listdir(html_path)) + 1}.html"
            file_path = html_path / filename
            
            with open(file_path, 'wb') as f:
                f.write(response.content)
            
            logger.info("HTML сохранён: %s", file_path)
            return file_path
        except Exception as e:
            logger.error("Ошибка скачивания HTML: %s", e, exc_info=True)
            raise

    def to_models(self, json_data: list[dict]) -> list[dict]:
        models = []
        for raw in json_data:
            source_code = raw.get("_source_code", "unknown")
            norm = self.normalize_to_offer(raw, source_code)
            models.append(norm)
        return models

    def _process_offer(self, offer_data: dict, masters: list[MasterProduct], task_id: int, session: Session) -> tuple[MasterProduct | None, bool]:
        source_code = offer_data.get("attributes", {}).get("_source_code", "unknown")
        source_id = self._get_source_id(source_code, session)

        fp_repo = FoundProductRepo(session)
        fp = fp_repo.create(
            source_id=source_id,
            task_id=task_id,
            external_article=offer_data.get("external_article"),
            name=offer_data.get("name"),
            attributes=offer_data.get("attributes"),
            current_price=offer_data.get("current_price"),
            price_before_discount=offer_data.get("price_before_discount"),
        )

        master, score = self._match_offer_with_master(offer_data, masters)
        match_repo = MatchRepo(session)

        if master:
            match_repo.create(
                master_product_id=master.id,
                found_product_id=fp.id,
                match_score=Decimal(str(round(score, 4))),
                match_method="category+brand+model+name",
            )
            return master, True
        return None, False

    def _get_source_id(self, code: str, session) -> int:
        if code in self._source_cache:
            return self._source_cache[code]

        source = session.scalar(select(Source).where(Source.code == code))
        if source is None:
            source = Source(
                code=code,
                name=code.replace("_", " ").title(),
                base_url=f"file://{code}.html",
            )
            session.add(source)
            session.flush()
            logger.info("Создан новый источник: %s", code)

        self._source_cache[code] = source.id
        return source.id

    def _get_category_from_master(self, master: MasterProduct) -> str:
        if master.attributes and isinstance(master.attributes, dict):
            return master.attributes.get("category", "") or ""
        return ""

    def _get_brand_from_master(self, master: MasterProduct) -> str:
        if master.brand:
            return master.brand
        if master.attributes and isinstance(master.attributes, dict):
            return master.attributes.get("brand", "") or ""
        return ""

    def _get_model_from_master(self, master: MasterProduct) -> str:
        if master.model:
            return master.model
        if master.attributes and isinstance(master.attributes, dict):
            return master.attributes.get("model", "") or ""
        return ""

    def _compare_exact(self, a: str, b: str) -> bool:
        return a.lower().strip() == b.lower().strip()

    def _compare_fuzzy(self, a: str, b: str) -> float:
        if not a or not b:
            return 0.0
        return fuzz.token_set_ratio(a.lower(), b.lower()) / 100.0

    def _compare_field(self, a: str, b: str) -> float:
        if not a or not b:
            return 0.0
        if self._compare_exact(a, b):
            return 1.0
        return self._compare_fuzzy(a, b)

    def _match_offer_with_master(self, offer_data: dict, masters: list[MasterProduct]) -> tuple[MasterProduct | None, float]:
        if not masters:
            return None, 0.0

        offer_attrs = offer_data.get("attributes") or {}
        offer_category = offer_attrs.get("category") or ""
        offer_brand = offer_attrs.get("brand") or ""
        offer_model = offer_attrs.get("model") or ""
        offer_name = offer_data.get("name", "")

        best_match = None
        best_score = 0.0

        for master in masters:
            master_category = self._get_category_from_master(master)
            master_brand = self._get_brand_from_master(master)
            master_model = self._get_model_from_master(master)
            master_name = master.name

            category_score = self._compare_field(offer_category, master_category)
            brand_score = self._compare_field(offer_brand, master_brand)
            model_score = self._compare_field(offer_model, master_model)
            name_score = self._compare_field(offer_name, master_name)

            combined = (
                category_score * 0.3 +
                brand_score * 0.2 +
                model_score * 0.3 +
                name_score * 0.2
            )

            if category_score < 0.5:
                combined *= 0.3

            if combined > best_score:
                best_score = combined
                best_match = master

        if best_score >= self.MATCH_THRESHOLD:
            return best_match, best_score
        return None, best_score

    def _create_unmatched_masters(self, offers: list[dict], session: Session, task_id: int) -> list[MasterProduct]:
        new_masters = []
        cat_repo = CategoryRepo(session)
        default_cat = cat_repo.get_by_name("Uncategorized")
        if not default_cat:
            default_cat = cat_repo.create("Uncategorized")

        for offer_data in offers:
            attrs = offer_data.get("attributes") or {}
            category = attrs.get("category", "")
            brand = attrs.get("brand", "")
            model = attrs.get("model", "")

            category_obj = None
            if category:
                category_obj = cat_repo.get_by_name(category)
                if not category_obj:
                    category_obj = cat_repo.create(category)
            else:
                category_obj = default_cat

            master = MasterProduct(
                category_id=category_obj.id,
                name=offer_data.get("name"),
                brand=brand if brand else None,
                model=model if model else None,
                attributes=attrs,
            )
            session.add(master)
            session.flush()

            fp_repo = FoundProductRepo(session)
            source_code = offer_data.get("attributes", {}).get("_source_code", "unknown")
            source_id = self._get_source_id(source_code, session)

            fp = fp_repo.create(
                source_id=source_id,
                task_id=task_id,
                external_article=offer_data.get("external_article"),
                name=offer_data.get("name"),
                attributes=offer_data.get("attributes"),
                current_price=offer_data.get("current_price"),
                price_before_discount=offer_data.get("price_before_discount"),
            )

            match_repo = MatchRepo(session)
            match_repo.create(
                master_product_id=master.id,
                found_product_id=fp.id,
                match_score=Decimal("0.0000"),
                match_method="auto_created",
            )

            new_masters.append(master)

        return new_masters

    def run(self):
        html_files = [f for f in os.listdir(self.HTML_PATH) if f.endswith(".html")]

        with self.db.generate_session() as session:
            task_repo = TaskRepo(session)
            task = task_repo.create(total_items=len(html_files))

            masters = MasterProductRepo(session).all()

            all_offers = []
            matched_count = 0
            unmatched_list = []

            try:
                for filename in html_files:
                    filepath = Path(f"{self.HTML_PATH}/{filename}")
                    raw_data = self.parser.start(filepath)
                    offers = self.to_models(raw_data)

                    for offer in offers:
                        all_offers.append(offer)
                        master, is_matched = self._process_offer(offer, masters, task.id, session)
                        if is_matched:
                            matched_count += 1
                        else:
                            unmatched_list.append(offer)

                new_masters = self._create_unmatched_masters(unmatched_list, session, task.id)

                task.total_items = len(all_offers)

                task_repo.update_stats(
                    task_id=task.id,
                    matched=matched_count,
                    unmatched=len(unmatched_list),
                    new_masters=len(new_masters),
                    status="completed",
                )

                return {
                    "total_offers": len(all_offers),
                    "matched": matched_count,
                    "unmatched": len(unmatched_list),
                    "new_masters": len(new_masters),
                    "task_id": task.id,
                    "status": "completed",
                }
            except Exception as e:
                session.rollback()
                logger.error("Ошибка при выполнении задачи: %s", e, exc_info=True)
                task_repo.update_stats(
                    task_id=task.id,
                    matched=matched_count,
                    unmatched=len(unmatched_list),
                    new_masters=0,
                    status="failed",
                    error_message=str(e),
                )
                raise
