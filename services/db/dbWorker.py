import logging
import time
from contextlib import contextmanager

from sqlalchemy import create_engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import sessionmaker

from .models import PgTable
from .load_data import seed_reference_data
from ..base import ServiceBase
from ..exceptions import DatabaseError

logger = logging.getLogger(__name__)

DB_CONNECT_RETRIES = 5
DB_CONNECT_DELAY = 3  # секунды
SESSION_RETRIES = 3
SESSION_DELAY = 1  # секунды


class PgWorker(ServiceBase):
    _instance = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def _get_db_url(self):
        return f"postgresql+psycopg2://{self.DB_USER}:{self.DB_PASSWORD}@{self.DB_HOST}:{self.DB_PORT}/{self.DB_NAME}"

    def __init__(self):
        try:
            db_url = self._get_db_url()

            logger.info("Подключаемся к БД (попытка 1/%d)...", DB_CONNECT_RETRIES)
            engine = self._create_engine_with_retry(db_url)
            self.SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
            logger.info("Подключились к БД")

            logger.info("Создаем таблицы")
            self._init_tables(engine)
            logger.info("Таблицы созданы")

            logger.info("Загружаем данные")
            # self._load_reference_data()
            logger.info("Данные загружены")
        except DatabaseError:
            raise
        except Exception as e:
            msg = f"Ошибка инициализации БД: {e}"
            logger.error(msg)
            raise DatabaseError(msg) from e

    def _create_engine_with_retry(self, db_url: str):
        last_error = None
        for attempt in range(1, DB_CONNECT_RETRIES + 1):
            try:
                engine = create_engine(db_url, echo=False, pool_pre_ping=True)
                # Проверяем соединение
                with engine.connect() as conn:
                    conn.execute(__import__('sqlalchemy').text("SELECT 1"))
                logger.info("Подключение к БД успешно (попытка %d/%d)", attempt, DB_CONNECT_RETRIES)
                return engine
            except OperationalError as e:
                last_error = e
                logger.warning(
                    "Попытка %d/%d не удалась: %s",
                    attempt, DB_CONNECT_RETRIES, e
                )
                if attempt < DB_CONNECT_RETRIES:
                    logger.info("Повторная попытка через %d сек...", DB_CONNECT_DELAY)
                    time.sleep(DB_CONNECT_DELAY)
            except Exception as e:
                msg = f"Не удалось подключиться к БД: {e}"
                logger.error(msg)
                raise DatabaseError(msg) from e

        msg = f"Не удалось подключиться к БД после {DB_CONNECT_RETRIES} попыток: {last_error}"
        logger.critical(msg)
        raise DatabaseError(msg) from last_error

    def _init_tables(self, engine):
        inspector = __import__('sqlalchemy').inspect(engine)
        tables = inspector.get_table_names()
        
        if 'tasks' in tables:
            columns = [c['name'] for c in inspector.get_columns('tasks')]
            from sqlalchemy import text
            with engine.connect() as conn:
                if 'total_matched' not in columns:
                    conn.execute(text("ALTER TABLE tasks ADD COLUMN total_matched INTEGER DEFAULT 0"))
                if 'total_unmatched' not in columns:
                    conn.execute(text("ALTER TABLE tasks ADD COLUMN total_unmatched INTEGER DEFAULT 0"))
                if 'total_new_masters' not in columns:
                    conn.execute(text("ALTER TABLE tasks ADD COLUMN total_new_masters INTEGER DEFAULT 0"))
                if 'status' not in columns:
                    conn.execute(text("ALTER TABLE tasks ADD COLUMN status VARCHAR(20) DEFAULT 'active'"))
                if 'error_message' not in columns:
                    conn.execute(text("ALTER TABLE tasks ADD COLUMN error_message TEXT"))
                conn.commit()
        
        PgTable.metadata.create_all(bind=engine)

    @contextmanager
    def generate_session(self):
        session = self.SessionLocal()
        try:
            yield session
            session.commit()
        except OperationalError as e:
            session.rollback()
            logger.error("OperationalError в сессии: %s", e)
            raise DatabaseError(f"Ошибка БД: {e}") from e
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    def _load_reference_data(self): 
        with self.generate_session() as session: 
            seed_reference_data(session)
