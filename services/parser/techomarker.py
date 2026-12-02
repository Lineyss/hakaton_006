import re
from typing import Any
from services.parser import BrowserParser, ParserBase

BRAND_SEL = ".text-blue-600.uppercase"
TITLE_SEL = "h3"
PRICE_SEL = ".text-xl.font-bold"
OLD_SEL = "span.line-through"
BADGE_SEL = "span.absolute.top-3.left-3"
PROMO_SEL = "div.mt-3.rounded-lg"
SPEC_UL = "ul.space-y-1"
CARD_SEL = "article.group"
LINK_SEL = "a[href]"
NEXT_SEL = "a[aria-label*='Следующая'], a:has-text('Дальше'), .pagination-next, a.next, button[aria-label*='Следующая']"


def _clean_price(text: str) -> int | None:
    if not text:
        return None
    digits = re.sub(r"[^\d]", "", text)
    return int(digits) if digits else None


def _clean_text(text: str | None) -> str:
    return (text or "").strip()

@ParserBase.register
class TechnomarketParser(BrowserParser):
    SOURCE_CODE = "technomarket"
    _card_selector = CARD_SEL

    async def _collect_links(self) -> list[str]:
        logger = __import__("logging").getLogger(__name__)
        logger.info("Technomarket: открываю %s", self.start_url)
        await self._page.goto(self.start_url, wait_until="domcontentloaded")
        await self._delay(3, 5)
        if not await self._wait_card():
            return []

        links: set[str] = set()
        for page_num in range(1, self.max_pages + 1):
            for _ in range(3):
                await self._page.mouse.wheel(0, 1200)
                await self._delay(0.4, 0.9)
            await self._delay(2.5, 2.5)

            cards = await self._page.query_selector_all(CARD_SEL)
            for card in cards:
                link_el = await card.query_selector(LINK_SEL)
                if link_el:
                    href = await link_el.get_attribute("href")
                    if href:
                        full = self.start_url.rstrip("/") + "/" + href.lstrip("/") if not href.startswith("http") else href
                        links.add(full.split("?")[0])
                else:
                    title_el = await card.query_selector(TITLE_SEL)
                    if title_el:
                        title = _clean_text(await title_el.text_content())
                        if title:
                            links.add(title)

            if page_num < self.max_pages:
                next_btn = None
                for sel in NEXT_SEL.split(", "):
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

        logger.info("Technomarket: собрано %d карточек", len(links))
        return list(links)

    async def _parse_product(self, url_or_title: str) -> dict[str, Any] | None:
        is_url = url_or_title.startswith("http")
        if is_url:
            await self._page.goto(url_or_title, wait_until="domcontentloaded")
            await self._delay(2, 4)
            card = await self._page.query_selector(CARD_SEL)
            if card is None:
                card = self._page
        else:
            await self._delay(1, 2)
            cards = await self._page.query_selector_all(CARD_SEL)
            card = None
            for c in cards:
                t = await c.query_selector(TITLE_SEL)
                if t and _clean_text(await t.text_content()) == url_or_title:
                    card = c
                    break
            if card is None:
                return None

        brand_el = await card.query_selector(BRAND_SEL)
        title_el = await card.query_selector(TITLE_SEL)
        price_el = await card.query_selector(PRICE_SEL)
        old_el = await card.query_selector(OLD_SEL)
        badge_el = await card.query_selector(BADGE_SEL)
        promo_el = await card.query_selector(PROMO_SEL)

        title = _clean_text(await title_el.text_content() if title_el else None)
        if not title or title == "—":
            return None

        brand = _clean_text(await brand_el.text_content() if brand_el else None)
        price = _clean_price(await price_el.text_content() if price_el else None)
        old_price = _clean_price(await old_el.text_content() if old_el else None)

        specs: dict[str, str] = {}
        try:
            for li in await card.query_selector_all(SPEC_UL + " li"):
                parts = (await li.text_content() or "").strip().split(":", 1)
                if len(parts) == 2:
                    specs[parts[0].strip().lower()] = parts[1].strip()
        except Exception:
            pass

        description_parts = []
        if specs:
            description_parts.append("; ".join(f"{k}: {v}" for k, v in specs.items()))
        promo_text = _clean_text(await promo_el.text_content() if promo_el else None)
        if promo_text:
            description_parts.append(promo_text)
        badge_text = _clean_text(await badge_el.text_content() if badge_el else None)
        if badge_text:
            description_parts.append(badge_text)

        images: list[str] = []
        try:
            for img in await card.query_selector_all("img"):
                src = await img.get_attribute("src")
                if src and src not in images:
                    images.append(src)
            for svg in await card.query_selector_all("svg"):
                for attr in ("data-src", "src"):
                    v = await svg.get_attribute(attr)
                    if v and v not in images:
                        images.append(v)
        except Exception:
            pass

        result = {
            "id": None,
            "name": title,
            "price": price,
            "oldPrice": old_price,
            "brand": brand or None,
            "category": "ноутбуки",
            "description": "; ".join(description_parts) if description_parts else None,
            "images": images,
            "rating": None,
            "reviews": None,
            "url": url_or_title if is_url else None,
            "_source_code": self.SOURCE_CODE,
        }
        logger = __import__("logging").getLogger(__name__)
        logger.info("Technomarket: %s | %s ₽ (было %s)", title[:45], price, old_price)
        return result