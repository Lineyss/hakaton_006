from datetime import datetime
from sqlalchemy import (
    String, Integer, BigInteger, Numeric, Boolean, Text,
    DateTime, ForeignKey, UniqueConstraint, func
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class PgTable(DeclarativeBase):
    pass


class Source(PgTable):
    __tablename__ = "sources"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(50), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    base_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), server_default=func.now())

    found_products: Mapped[list["FoundProduct"]] = relationship(back_populates="source")


class Category(PgTable):
    __tablename__ = "categories"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)

    master_products: Mapped[list["MasterProduct"]] = relationship(back_populates="category")


class MasterProduct(PgTable):
    __tablename__ = "master_products"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id"), nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    brand: Mapped[str | None] = mapped_column(String(100))
    model: Mapped[str | None] = mapped_column(String(200))
    attributes: Mapped[dict | None] = mapped_column(JSONB)

    category: Mapped["Category"] = relationship(back_populates="master_products")
    matches: Mapped[list["ProductMatch"]] = relationship(back_populates="master_product")


class FoundProduct(PgTable):
    __tablename__ = "found_products"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("sources.id"), nullable=False)
    task_id: Mapped[int | None] = mapped_column(ForeignKey("tasks.id"), nullable=True)
    external_article: Mapped[str | None] = mapped_column(String(100))
    name: Mapped[str] = mapped_column(Text, nullable=False)
    attributes: Mapped[dict | None] = mapped_column(JSONB)
    current_price: Mapped[float | None] = mapped_column(Numeric(12, 2))
    price_before_discount: Mapped[float | None] = mapped_column(Numeric(12, 2))

    source: Mapped["Source"] = relationship(back_populates="found_products")
    task: Mapped["Task"] = relationship(back_populates="found_products")
    matches: Mapped[list["ProductMatch"]] = relationship(back_populates="found_product")


class ProductMatch(PgTable):
    __tablename__ = "product_matches"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    master_product_id: Mapped[int] = mapped_column(ForeignKey("master_products.id"), nullable=False)
    found_product_id: Mapped[int] = mapped_column(ForeignKey("found_products.id"), nullable=False)
    match_score: Mapped[float | None] = mapped_column(Numeric(5, 4))
    match_method: Mapped[str | None] = mapped_column(String(50), default="characteristics+fuzzy")
    matched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        UniqueConstraint('master_product_id', 'found_product_id', name='uq_master_found'),
    )

    master_product: Mapped["MasterProduct"] = relationship(back_populates="matches")
    found_product: Mapped["FoundProduct"] = relationship(back_populates="matches")


class Task(PgTable):
    __tablename__ = "tasks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    total_items: Mapped[int | None] = mapped_column(Integer, default=0)
    total_matched: Mapped[int] = mapped_column(Integer, default=0)
    total_unmatched: Mapped[int] = mapped_column(Integer, default=0)
    total_new_masters: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(20), default="active")
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    found_products: Mapped[list["FoundProduct"]] = relationship(back_populates="task")
