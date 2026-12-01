import logging
from contextlib import contextmanager

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from .models import PgTable
from .load_data import seed_reference_data
from ..base import ServiceBase
from ..exceptions import DatabaseError

logger = logging.getLogger(__name__)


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

            logger.info("Подключаемся к БД")
            engine = create_engine(db_url, echo=False, pool_pre_ping=True)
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
        except Exception: 
            session.rollback() 
            raise 
        finally: 
            session.close()

    def _load_reference_data(self): 
        with self.generate_session() as session: 
            seed_reference_data(session)
