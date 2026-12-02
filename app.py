import logging
from services.server.server import Server
from services.db.dbWorker import PgWorker
from services.parser import ParserBase
from services.parser.parsers import *
from services.integrations.middleware  import IngestionService
from services.exceptions import DatabaseError, ParserError, ConfigurationError

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


class App:
    db = None
    ingestions = None

    def _load_db(self):
        try:
            logger.info("Инициализация подключения к БД...")
            self.db = PgWorker()
            logger.info("Подключение к БД успешно")
        except DatabaseError:
            raise
        except Exception as e:
            msg = f"Не удалось подключиться к БД: {e}"
            logger.error(msg)
            raise DatabaseError(msg) from e

    def _load_parser(self):
        try:
            logger.info("Инициализация парсеров...")
            registry = ParserBase.get_registry()
            logger.info("Зарегистрировано парсеров: %d", len(registry))
            for source_code, parser_cls in registry.items():
                logger.info("  - %s (%s)", source_code, parser_cls.__name__)
        except Exception as e:
            msg = f"Не удалось инициализировать парсеры: {e}"
            logger.error(msg)
            raise ParserError(msg) from e

    def _load_ingestion_service(self):
        if not self.db:
            raise DatabaseError("База данных не подключена")

        parsers = {}
        for source_code, parser_cls in ParserBase.get_registry().items():
            parsers[source_code] = parser_cls()

        self.ingestions = IngestionService(self.db, parsers)

    def _load_services(self):
        logger.info("=" * 50)
        logger.info("Запуск приложения")
        logger.info("=" * 50)

        try:
            self._load_db()
        except DatabaseError:
            logger.critical("Критическая ошибка: БД недоступна. Запуск невозможен.")
            raise

        try:
            self._load_parser()
        except ParserError:
            logger.warning("Парсер не доступен, но БД работает")
            self.parser = None

        self._load_ingestion_service()

        logger.info("Все сервисы загружены")
    
    def start(self):
        self._load_services()
        try:
            logger.info("Запуск веб-сервера на http://localhost:8000")
            server = Server(self.db, self.ingestions)
            server.start()
        except ConfigurationError as e:
            logger.critical("Ошибка конфигурации: %s", e.message)
        except DatabaseError as e:
            logger.critical("Ошибка БД: %s", e.message)
        except ParserError as e:
            logger.error("Ошибка парсера: %s", e.message)
        except KeyboardInterrupt:
            logger.info("Приложение остановлено пользователем")
        except Exception as e:
            logger.critical("Неожиданная ошибка: %s", e, exc_info=True)
        finally:
            logger.info("Приложение остановлено")

if __name__ == "__main__":
    App().start()
