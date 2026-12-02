import asyncio
import json
import logging
import random
import re
from pathlib import Path
from typing import Any
from services.parser import ParserBase
from patchright.async_api import async_playwright

try:
    from ..exceptions import ParserError
except ImportError:
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from services.exceptions import ParserError

logger = logging.getLogger(__name__)


@ParserBase.register
class OzonParser(ParserBase):
    """Отдаёт «сырые» товары в форме, ожидаемой normalize_to_offer()."""

    SOURCE_CODE = "ozon"

    def __init__(self):
        self._playwright = None
        self._browser = None
        self._context = None
        self._page = None

    def start(self, start_url, max_pages, max_products) -> list[dict[str, Any]]:
        self.start_url = start_url.strip()
        self.max_pages = max_pages
        self.max_products = max_products
        return asyncio.run(self._run())

    async def _run(self) -> list[dict[str, Any]]:
        try:
            await self._setup_browser()
            links = await self._collect_links()
            products: list[dict[str, Any]] = []
            for link in links[: self.max_products]:
                item = await self._parse_product(link)
                if item:
                    products.append(item)
                await self._delay(1.5, 3.0)
            logger.info("Ozon: собрано %d товаров", len(products))
            return products
        except Exception as e:
            logger.error("OzonParser: сбой: %s", e, exc_info=True)
            raise ParserError(f"Ozon: {e}") from e
        finally:
            await self._close()

    async def _setup_browser(self):
        self._playwright = await async_playwright().start()
        self._browser = await self._playwright.chromium.launch(
            headless=True,
            args=[
                "--disable-blink-features=AutomationControlled",
                "--no-sandbox",
                "--disable-dev-shm-usage",
            ],
        )
        storage = "./chrome-profile/state.json" if Path("./chrome-profile/state.json").exists() else None
        self._context = await self._browser.new_context(
            viewport={"width": 1920, "height": 1080},
            user_agent=(
                "Mozilla/5.0 (X11; Linux x86_64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
            ),
            locale="ru-RU",
            timezone_id="Europe/Moscow",
            ignore_https_errors=True,
            storage_state=storage,
        )
        self._page = await self._context.new_page()
        self._page.set_default_timeout(90_000)
        self._page.set_default_navigation_timeout(90_000)

    async def _close(self):
        try:
            if self._context:
                try:
                    await self._context.storage_state(path="./chrome-profile/state.json")
                except Exception:
                    pass
            if self._browser:
                await self._browser.close()
            if self._playwright:
                await self._playwright.stop()
        except Exception:
            pass

    async def _delay(self, lo=1.0, hi=3.0):
        await asyncio.sleep(random.uniform(lo, hi))


    async def _collect_links(self) -> list[str]:
        logger.info("Ozon: открываю %s", self.start_url)
        await self._page.goto(self.start_url, wait_until="domcontentloaded")
        await self._delay(3, 5)
        try:
            await self._page.wait_for_selector("div[data-widget='product']", timeout=20000)
        except Exception:
            logger.warning("Ozon: карточка товара не появилась за 20с")
            return []

        links: set[str] = set()
        for page_num in range(1, self.max_pages + 1):
            for _ in range(3):
                await self._page.mouse.wheel(0, 1200)
                await self._delay(0.4, 0.9)
            await self._delay(2.5, 2.5)
            anchors = await self._page.query_selector_all("a[href*='/product/']")
            for a in anchors:
                href = await a.get_attribute("href")
                if not href:
                    continue
                full = "https://www.ozon.ru" + href if href.startswith("/") else href
                clean = full.split("?")[0]
                if "/product/" in clean:
                    links.add(clean)
            if page_num < self.max_pages:
                next_btn = None
                for sel in (
                    "a[aria-label*='Следующая']",
                    "a[data-widget='paginator-next']",
                    "a:has-text('Дальше')",
                ):
                    next_btn = await self._page.query_selector(sel)
                    if next_btn:
                        break
                if not next_btn:
                    break
                try:
                    await next_btn.scroll_into_view_if_needed()
                    await self._delay(1, 2)
                    await next_btn.click()
                    await self._delay(3, 5)
                except Exception:
                    break
        logger.info("Ozon: найдено ссылок %d", len(links))
        return list(links)


    async def _parse_product(self, url: str) -> dict[str, Any] | None:
        try:
            await self._page.goto(url, wait_until="domcontentloaded")
            await self._delay(2, 4)

            title = await self._get_title()
            if not title or title == "—":
                logger.warning("Ozon: пустой title у %s", url)
                return None

            sku = self._extract_sku(url)
            price, old_price = await self._get_prices()
            brand, category = await self._get_brand_category()
            description = await self._get_description()
            images = await self._get_images()
            rating, reviews = await self._get_rating_reviews()

            result = {
                "id": sku,
                "name": title,
                "price": price,
                "oldPrice": old_price,
                "brand": brand,
                "category": category,
                "description": description,
                "images": images,
                "rating": rating,
                "reviews": reviews,
                "url": url,
                "_source_code": self.SOURCE_CODE,
            }
            logger.info(
                "Ozon: %s | %s ₽ (было %s) | ★%s",
                title[:45], price, old_price, rating,
            )
            return result
        except Exception as e:
            logger.warning("Ozon: ошибка парсинга %s: %s", url, e)
            return None

    async def _get_title(self) -> str:
        try:
            h1 = await self._page.query_selector("h1")
            if h1:
                return (await h1.text_content() or "").strip() or "—"
        except Exception:
            pass
        return "—"

    @staticmethod
    def _extract_sku(url: str) -> str | None:
        m = re.search(r"/product/[^/]*?-(\d+)/?$", url)
        if m:
            return m.group(1)
        m = re.search(r"/product/(\d+)", url)
        return m.group(1) if m else None

    async def _get_prices(self) -> tuple[int | None, int | None]:
        try:
            handles = await self._page.query_selector_all("[data-state]")
            for h in handles:
                raw = await h.get_attribute("data-state")
                if not raw or "price" not in raw.lower():
                    continue
                try:
                    data = json.loads(raw.replace("&quot;", '"'))
                except Exception:
                    continue
                current = self._walk_int(
                    data, ("price", "currentPrice", "finalPrice", "cardPrice")
                )
                original = self._walk_int(
                    data, ("originalPrice", "basePrice", "oldPrice", "priceBeforeDiscount")
                )
                if current:
                    return current, original
        except Exception:
            pass
        try:
            body = (await self._page.text_content("body")) or ""
            prices = re.findall(r"(\d[\d\s\u00a0\u2009]{2,})\s*₽", body)
            parsed = [int(re.sub(r"\D", "", p)) for p in prices[:3] if re.sub(r"\D", "", p)]
            if parsed:
                current = parsed[0]
                old = None
                if len(parsed) > 1 and parsed[1] > current:
                    old = parsed[1]
                return current, old
        except Exception:
            pass
        return None, None

    @staticmethod
    def _walk_int(obj, keys: tuple[str, ...]) -> int | None:
        if isinstance(obj, dict):
            for k, v in obj.items():
                if str(k) in keys:
                    if isinstance(v, (int, float)) and v > 0:
                        return int(v)
                    if isinstance(v, str) and v.isdigit():
                        return int(v)
                r = OzonParser._walk_int(v, keys)
                if r:
                    return r
        elif isinstance(obj, list):
            for it in obj:
                r = OzonParser._walk_int(it, keys)
                if r:
                    return r
        return None

    async def _get_brand_category(self) -> tuple[str | None, str | None]:
        brand = None
        category = None
        try:
            handles = await self._page.query_selector_all("[data-state]")
            for h in handles:
                raw = await h.get_attribute("data-state")
                if not raw:
                    continue
                try:
                    data = json.loads(raw.replace("&quot;", '"'))
                except Exception:
                    continue
                b = self._walk_str(data, ("brand", "brandName"))
                c = self._walk_str(data, ("categoryName", "category"))
                if b and not brand:
                    brand = b
                if c and not category:
                    category = c
                if brand and category:
                    break
        except Exception:
            pass

        if not brand or not category:
            try:
                body = (await self._page.text_content("body")) or ""
                if not brand:
                    m = re.search(r"Бренд[:\s]+([^\n]{1,50})", body)
                    if m:
                        brand = m.group(1).strip()
                if not category:
                    m = re.search(r"Категория[:\s]+([^\n]{1,80})", body)
                    if m:
                        category = m.group(1).strip()
            except Exception:
                pass
        return brand, category

    @staticmethod
    def _walk_str(obj, keys: tuple[str, ...]) -> str | None:
        if isinstance(obj, dict):
            for k, v in obj.items():
                if str(k) in keys and isinstance(v, str) and v.strip():
                    return v.strip()
                r = OzonParser._walk_str(v, keys)
                if r:
                    return r
        elif isinstance(obj, list):
            for it in obj:
                r = OzonParser._walk_str(it, keys)
                if r:
                    return r
        return None

    async def _get_description(self) -> str | None:
        for sel in (
            "div[data-widget='webDescription']",
            "div[data-widget='description']",
            "#section-description",
        ):
            try:
                el = await self._page.query_selector(sel)
                if el:
                    text = (await el.text_content() or "").strip()
                    if text:
                        return text[:1000]
            except Exception:
                continue
        return None

    async def _get_images(self) -> list[str]:
        imgs: list[str] = []
        try:
            handles = await self._page.query_selector_all("img[src*='ozone.ru']")
            for h in handles[:10]:
                src = await h.get_attribute("src")
                if src and src not in imgs:
                    imgs.append(src)
        except Exception:
            pass
        return imgs

    async def _get_rating_reviews(self) -> tuple[float | None, int | None]:
        rating = None
        reviews = None
        try:
            body = (await self._page.text_content("body")) or ""
            m = re.search(r"\b([1-5][.,]\d)\b", body)
            if m:
                rating = float(m.group(1).replace(",", "."))
            m2 = re.search(r"(\d[\d\s\u00a0]{0,})\s*отзыв", body)
            if m2:
                digits = re.sub(r"\D", "", m2.group(1))
                if digits:
                    reviews = int(digits)
        except Exception:
            pass
        return rating, reviews