import settings


class ServiceBase:
    """Общий контейнер переменных окружения. Использует settings для доступа к env."""

    HTML_PATH = settings.HTML_PATH
    DB_USER = settings.DB_USER
    DB_PASSWORD = settings.DB_PASSWORD
    DB_HOST = settings.DB_HOST
    DB_PORT = settings.DB_PORT
    DB_NAME = settings.DB_NAME
    STATIC_PATH = settings.STATIC_DIR
    CHROME_PATH = settings.CHROME_PATH
