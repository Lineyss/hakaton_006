"""
Unit-тест для OzonParser.

Успешным прохождением считается получение непустого результата —
парсер должен собрать хотя бы один товар.

Запуск:
    pytest tests/test_ozon_parser.py -v
    или
    python -m pytest tests/test_ozon_parser.py -v
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from services.parser.ozonParser import OzonParser


# URL для тестирования — стабильная категория, которая всегда содержит товары
TEST_URL = "https://www.ozon.ru/category/bluzy-i-rubashki-zhenskie-7511/"
MAX_PAGES = 1
MAX_PRODUCTS = 3


def test_ozon_parser_returns_products():
    """Парсер должен вернуть хотя бы один распаршенный товар."""
    parser = OzonParser()
    products = parser.start(TEST_URL, MAX_PAGES, MAX_PRODUCTS)

    assert isinstance(products, list), "Результат должен быть списком"
    assert len(products) > 0, (
        f"Парсер вернул пустой список. "
        f"Ожидается хотя бы 1 товар. "
        f"URL: {TEST_URL}"
    )

    product = products[0]
    assert isinstance(product, dict), "Каждый товар должен быть словарём"
    assert "name" in product, "Товар должен содержать поле 'name'"
    assert product["name"], "Название товара не должно быть пустым"
    assert "_source_code" in product, "Товар должен содержать '_source_code'"
    assert product["_source_code"] == "ozon", "Source code должен быть 'ozon'"


def test_ozon_parser_product_structure():
    """Проверка структуры возвращаемых данных."""
    parser = OzonParser()
    products = parser.start(TEST_URL, MAX_PAGES, MAX_PRODUCTS)

    assert len(products) > 0

    required_fields = {
        "id", "name", "price", "oldPrice",
        "brand", "category", "description",
        "images", "rating", "reviews", "url", "_source_code",
    }

    for i, product in enumerate(products):
        missing = required_fields - set(product.keys())
        assert not missing, (
            f"Товар #{i} ({product.get('name', 'unknown')}) "
            f"не содержит полей: {missing}"
        )


def test_ozon_parser_price_extraction():
    """Проверка, что цены извлекаются корректно."""
    parser = OzonParser()
    products = parser.start(TEST_URL, MAX_PAGES, MAX_PRODUCTS)

    assert len(products) > 0

    for i, product in enumerate(products):
        price = product.get("price")
        if price is not None:
            assert isinstance(price, int), (
                f"Цена должна быть int, получено {type(price)}"
            )
            assert price > 0, f"Цена должна быть положительной, получено {price}"
