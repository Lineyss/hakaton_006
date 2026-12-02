import os
from pathlib import Path

# Загружаем переменные окружения из .env
_env_path = os.path.join(os.path.dirname(__file__), "..", ".env")
if os.path.exists(_env_path):
    with open(_env_path, "r") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip())

# Глобальные переменные приложения
HTML_PATH = os.getenv("HTML_PATH", "ds")
DB_HOST = os.getenv("DB_HOST", "postgres")
DB_PORT = os.getenv("DB_PORT", "5432")
DB_NAME = os.getenv("DB_NAME", "hakaton_db")
DB_USER = os.getenv("DB_USER", "hakaton_user")
DB_PASSWORD = os.getenv("DB_PASSWORD", "hakaton_secure_password_2024")

CHROME_PATH = os.getenv("CHROME_PATH", "chrome")

STATIC_DIR = Path(__file__).parent / "static"
