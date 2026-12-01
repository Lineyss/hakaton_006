import logging
from services.server.server import Server
from services.db.dbWorker import PgWorker
from services.parser.mocParser import Parser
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
            logger.info("Инициализация парсера...")
            self.parser = Parser()
            logger.info("Парсер инициализирован")
        except ParserError:
            raise
        except Exception as e:
            msg = f"Не удалось инициализировать парсер: {e}"
            logger.error(msg)
            raise ParserError(msg) from e        

    def _load_ingestion_service(self):
        if not self.db:
            raise DatabaseError("База данных не подключена")
        if not self.parser:
            logger.warning("Парсер не доступен, ingestion сервис не инициализирован")
            self.ingestions = None
            return

        self.ingestions = IngestionService(self.db, self.parser)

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
