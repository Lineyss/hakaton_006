from sqlalchemy.dialects.postgresql import insert

from .models import Source, Category, MasterProduct

REFERENCE_SOURCES = [
    ("wildberries", "Wildberries", "https://www.wildberries.ru"),
    ("ozon", "Ozon", "https://www.ozon.ru"),
    ("yandex_market", "Яндекс Маркет", "https://market.yandex.ru"),
    ("dns", "DNS", "https://www.dns-shop.ru"),
    ("mvideo", "М.Видео", "https://www.mvideo.ru"),
    ("onlinetrade", "ОнлайнТрейд", "https://www.onlinetrade.ru"),
]

REFERENCE_CATEGORIES = [
    "Ноутбуки",
    "Смартфоны",
    "Внешние накопители",
    "Компьютерные мыши",
    "Клавиатуры",
]

REFERENCE_MASTER_PRODUCTS = [
    ("Ноутбуки", "Ноутбук ASUS Vivobook Go 15 E1504TA-BQ403, 15.6\", IPS, Intel N150 0.8 ГГц, 4-ядерный, 8 ГБ LPDDR5, 256 ГБ SSD, Intel Graphics, без операционной системы, серебристый."),
    ("Ноутбуки", "Ноутбук Huawei MateBook D 16 MCLG-X, 16\", 2024, IPS, Intel Core i7 13700H 2.4 ГГц, 14-ядерный, 16 ГБ LPDDR4x, 1 ТБ SSD, Intel Iris Xe Graphics, без операционной системы, серый космос."),
    ("Ноутбуки", "Ноутбук Acer Aspire Go AG14-I71M-53GM, 14\", IPS, Intel Core Ultra 5 125H 1.2 ГГц, 14-ядерный, 16 ГБ LPDDR5x, 512 ГБ SSD, Intel Arc, без операционной системы, серый."),
    ("Смартфоны", "Смартфон Apple iPhone 18 Pro 1Tb, 6.3\", OLED, 120 Гц, nano SIM + eSIM, бургунди."),
    ("Смартфоны", "Смартфон Samsung Galaxy S26 Ultra 12/256Gb, 6.9\", AMOLED, 120 Гц, 5000 мАч, 2 nano SIM + 2 eSIM, чёрный."),
    ("Смартфоны", "Смартфон TECNO Camon 50 12/256Gb, 6.78\", AMOLED, 144 Гц, 6500 мАч, 2 nano SIM, чёрный."),
    ("Внешние накопители", "Внешний жёсткий диск HDD Toshiba Canvio Basics HDTB510EK3AA, 1 ТБ, USB 3.0, чёрный."),
    ("Внешние накопители", "Внешний жёсткий диск HDD Seagate Expansion Portable STKM5000400, 5 ТБ, USB 3.0, чёрный."),
    ("Компьютерные мыши", "Мышь беспроводная Logitech M240 Silent, Bluetooth, оптическая, 4000 dpi, графитовая."),
    ("Компьютерные мыши", "Мышь беспроводная Genius NX-9000BT V2, Bluetooth, оптическая, 1600 dpi, графитовая и чёрная."),
    ("Компьютерные мыши", "Мышь беспроводная HYPERX Pulsefire Fuse, игровая, Bluetooth, оптическая, USB, 12000 dpi, чёрная."),
    ("Клавиатуры", "Клавиатура NUPHY AIR75-TW1-F, беспроводная, USB, Bluetooth/радиоканал, механическая, чёрная/серая."),
    ("Клавиатуры", "Клавиатура A4TECH Bloody MS98 PLUS, проводная, USB, механическая, магнитная, заводское нанесение кириллицы, чёрная/серая."),
    ("Клавиатуры", "Клавиатура A4TECH Bloody S98 Naraka, проводная, USB, механическая, чёрная/красная."),
]


def _extract_brand_from_name(name: str) -> str:
    parts = name.split(",")
    if len(parts) > 1:
        return parts[0].strip()
    return ""


def _category_rows(session) -> dict[str, int]:
    table = Category.__table__
    stmt = (
        table.select()
        .with_only_columns(table.c.id, table.c.name)
        .where(table.c.name.in_(REFERENCE_CATEGORIES))
    )
    rows = session.execute(stmt).fetchall()
    return {name: cat_id for cat_id, name in rows}


def _seed_categories(session) -> None:
    table = Category.__table__
    stmt = table.select().with_only_columns(table.c.name)
    existing = set(session.execute(stmt).scalars().all())

    missing = [{"name": name} for name in REFERENCE_CATEGORIES if name not in existing]
    if missing:
        session.execute(insert(table).on_conflict_do_nothing(index_elements=[table.c.name]), missing)


def _seed_sources(session) -> None:
    table = Source.__table__
    stmt = table.select().with_only_columns(table.c.code)
    existing = set(session.execute(stmt).scalars().all())

    missing = [
        {"code": code, "name": name, "base_url": url}
        for code, name, url in REFERENCE_SOURCES
        if code not in existing
    ]
    if missing:
        session.execute(insert(table).on_conflict_do_nothing(index_elements=[table.c.code]), missing)


def _seed_master_products(session, cat_ids: dict[str, int]) -> None:
    table = MasterProduct.__table__
    stmt = table.select().with_only_columns(table.c.category_id, table.c.name)
    existing = set(session.execute(stmt).fetchall())

    missing = []
    for cat_name, prod_name in REFERENCE_MASTER_PRODUCTS:
        if cat_name not in cat_ids:
            continue
        if (cat_ids[cat_name], prod_name) in existing:
            continue
        missing.append({
            "category_id": cat_ids[cat_name],
            "name": prod_name,
            "attributes": {
                "category": cat_name,
                "brand": _extract_brand_from_name(prod_name),
            },
        })

    if missing:
        session.execute(insert(table), missing)


def seed_reference_data(session) -> None:
    _seed_categories(session)
    _seed_sources(session)
    cat_ids = _category_rows(session)
    _seed_master_products(session, cat_ids)
