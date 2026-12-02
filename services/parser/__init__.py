import os
import asyncio
import logging
import random
from services.base import ServiceBase

logger = logging.getLogger(__name__)

class ParserBase(ServiceBase):
    _registry: dict[str, type] = {}

    SOURCE_CODE: str = ""

    def start(self, *args, **kwargs):
        raise NotImplementedError

    @classmethod
    def register(cls, parser_cls: type):
        if hasattr(parser_cls, "SOURCE_CODE") and parser_cls.SOURCE_CODE:
            cls._registry[parser_cls.SOURCE_CODE] = parser_cls
        return parser_cls

    @classmethod
    def get_registry(cls) -> dict[str, type]:
        return cls._registry.copy()


class BrowserParser(ParserBase):
    """Базовый класс для парсеров через headless-браузер.
    Наследник задаёт _card_selector и переопределяет _collect_links/_parse_product.
    _run/_setup_browser/_close/_delay/_wait_card — здесь, не дублируются в наследниках."""

    SOURCE_CODE = ""

    PROFILE_PATH = "./chrome-profile/state.json"
    VIEWPORT = {"width": 1920, "height": 1080}
    LOCALE = "ru-RU"
    TIMEZONE = "Europe/Moscow"
    _card_selector: str = ""

    def __init__(self):
        self._playwright = None
        self._browser = None
        self._context = None
        self._page = None

    def start(self, start_url, max_pages, max_products):
        self.start_url = start_url.strip()
        self.max_pages = max_pages
        self.max_products = max_products
        return asyncio.run(self._run())

    async def _run(self):
        try:
            await self._setup_browser()
            links = await self._collect_links()
            products: list[dict] = []
            for link in links[: self.max_products]:
                item = await self._parse_product(link)
                if item:
                    products.append(item)
                await self._delay(1.5, 3.0)
            logger.info("%s: собрано %d товаров", self.SOURCE_CODE, len(products))
            return products
        except Exception as e:
            logger.error("%sParser: сбой: %s", self.SOURCE_CODE, e, exc_info=True)
            from services.exceptions import ParserError
            raise ParserError(f"{self.SOURCE_CODE}: {e}") from e
        finally:
            await self._close()

    async def _setup_browser(self):
        from patchright.async_api import async_playwright

        self._playwright = await async_playwright().start()
        self._browser = await self._playwright.chromium.launch(
            headless=True,
            args=[
                "--disable-blink-features=AutomationControlled",
                "--no-sandbox",
                "--disable-dev-shm-usage",
            ],
        )
        storage = self.PROFILE_PATH if os.path.exists(self.PROFILE_PATH) else None
        self._context = await self._browser.new_context(
            viewport=self.VIEWPORT,
            user_agent=(
                "Mozilla/5.0 (X11; Linux x86_64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
            ),
            locale=self.LOCALE,
            timezone_id=self.TIMEZONE,
            ignore_https_errors=True,
            storage_state=storage,
        )
        self._page = await self._context.new_page()
        self._page.set_default_timeout(60_000)
        self._page.set_default_navigation_timeout(90_000)

    async def _close(self):
        try:
            if self._context:
                try:
                    await self._context.storage_state(path=self.PROFILE_PATH)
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

    async def _wait_card(self, timeout=60_000):
        if not self._card_selector:
            return True
        try:
            await self._page.wait_for_selector(self._card_selector, timeout=timeout)
            return True
        except Exception:
            logger.warning("%s: карточка товара не появилась за %dms", self.SOURCE_CODE, timeout)
            return False