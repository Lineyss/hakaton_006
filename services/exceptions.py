class AppError(Exception):
    """Базовое исключение приложения."""

    def __init__(self, message: str, details: str | None = None):
        self.message = message
        self.details = details
        super().__init__(self.message)


class DatabaseError(AppError):
    """Ошибка подключения или работы с БД."""
    pass


class ParserError(AppError):
    """Ошибка парсинга HTML."""
    pass


class FileNotFoundError(AppError):
    """Файл не найден."""
    pass


class ConfigurationError(AppError):
    """Ошибка конфигурации (не хватает переменных окружения)."""
    pass
