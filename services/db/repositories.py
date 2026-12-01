from __future__ import annotations

from decimal import Decimal
from typing import Optional

from sqlalchemy import select, func, delete
from sqlalchemy.orm import Session, selectinload

from .models import (
    Source,
    FoundProduct,
    Category,
    ProductMatch,
    MasterProduct,
    Task,
)


class SourceRepo:
    def __init__(self, session: Session):
        self._s = session

    def get_by_code(self, code: str) -> Optional[Source]:
        return self._s.scalar(select(Source).where(Source.code == code))

    def create(self, code: str, name: str, base_url: str | None = None) -> Source:
        src = Source(code=code, name=name, base_url=base_url)
        self._s.add(src)
        self._s.flush()
        return src

    def upsert(self, code: str, name: str, base_url: str | None = None) -> Source:
        src = self.get_by_code(code)
        if src is None:
            return self.create(code, name, base_url)
        src.name = name
        if base_url:
            src.base_url = base_url
        return src

    def all(self) -> list[Source]:
        return list(self._s.scalars(select(Source).order_by(Source.name)).all())


class FoundProductRepo:
    def __init__(self, session: Session):
        self._s = session

    def get_by_source_and_article(self, source_id: int, external_article: str) -> Optional[FoundProduct]:
        return self._s.scalar(
            select(FoundProduct).where(
                FoundProduct.source_id == source_id,
                FoundProduct.external_article == external_article,
            )
        )

    def create(self, source_id: int, task_id: int, **kwargs) -> FoundProduct:
        fp = FoundProduct(source_id=source_id, task_id=task_id, **kwargs)
        self._s.add(fp)
        self._s.flush()
        return fp

    def upsert(self, source_id: int, task_id: int, external_article: str, **kwargs) -> FoundProduct:
        fp = self.get_by_source_and_article(source_id, external_article)
        if fp is None:
            return self.create(source_id, task_id, external_article=external_article, **kwargs)
        for key, val in kwargs.items():
            if val is not None:
                setattr(fp, key, val)
        return fp

    def get_with_relations(
        self,
        search: Optional[str] = None,
        category: Optional[str] = None,
        limit: int = 100,
    ) -> list[FoundProduct]:
        query = (
            select(FoundProduct)
            .join(Source, FoundProduct.source_id == Source.id)
            .options(
                selectinload(FoundProduct.matches).selectinload(ProductMatch.master_product),
                selectinload(FoundProduct.task),
                selectinload(FoundProduct.source),
            )
        )

        if search:
            search_term = f"%{search}%"
            query = query.where(FoundProduct.name.ilike(search_term))

        if category:
            query = query.where(
                FoundProduct.attributes["category"].astext == category
            )

        query = query.order_by(FoundProduct.task.created_at.desc()).limit(limit)
        return list(self._s.execute(query).scalars().all())

    def get_by_id(self, product_id: int) -> Optional[FoundProduct]:
        return self._s.execute(
            select(FoundProduct)
            .options(
                selectinload(FoundProduct.matches).selectinload(ProductMatch.master_product),
                selectinload(FoundProduct.task),
                selectinload(FoundProduct.source),
            )
            .where(FoundProduct.id == product_id)
        ).scalar_one_or_none()

    def get_by_master_product(self, master_id: int) -> list[FoundProduct]:
        return list(
            self._s.execute(
                select(FoundProduct)
                .join(ProductMatch, FoundProduct.id == ProductMatch.found_product_id)
                .options(
                    selectinload(FoundProduct.task),
                    selectinload(FoundProduct.source),
                )
                .where(ProductMatch.master_product_id == master_id)
                .order_by(FoundProduct.task_id)
            ).scalars().all()
        )

    def total_count(self) -> int:
        return self._s.scalar(select(func.count(FoundProduct.id)))


class TaskRepo:
    def __init__(self, session: Session):
        self._s = session

    def create(self, total_items: int = 0) -> Task:
        task = Task(total_items=total_items)
        self._s.add(task)
        self._s.flush()
        return task

    def update_stats(self, task_id: int, matched: int, unmatched: int, new_masters: int, status: str = "completed", error_message: str | None = None) -> None:
        task = self._s.get(Task, task_id)
        if task:
            task.total_matched = matched
            task.total_unmatched = unmatched
            task.total_new_masters = new_masters
            task.status = status
            task.error_message = error_message
            self._s.flush()

    def all(self, limit: int = 10) -> list[Task]:
        return list(self._s.scalars(select(Task).order_by(Task.created_at.desc()).limit(limit)).all())

    def get_by_id(self, task_id: int) -> Task | None:
        return self._s.get(Task, task_id)

    def total_count(self) -> int:
        return self._s.scalar(select(func.count(Task.id)))


class MatchRepo:
    def __init__(self, session: Session):
        self._s = session

    def create(self, master_product_id: int, found_product_id: int, **kwargs) -> ProductMatch:
        m = ProductMatch(
            master_product_id=master_product_id,
            found_product_id=found_product_id,
            **kwargs,
        )
        self._s.add(m)
        return m

    def delete_for_found_product(self, found_id: int) -> None:
        self._s.execute(
            delete(ProductMatch).where(ProductMatch.found_product_id == found_id)
        )

    def get_for_found_product(self, found_id: int) -> list[ProductMatch]:
        return list(
            self._s.execute(
                select(ProductMatch)
                .options(selectinload(ProductMatch.master_product))
                .where(ProductMatch.found_product_id == found_id)
            ).scalars().all()
        )

    def get_for_master_product(self, master_id: int) -> list[ProductMatch]:
        return list(
            self._s.execute(
                select(ProductMatch)
                .options(selectinload(ProductMatch.found_product))
                .where(ProductMatch.master_product_id == master_id)
            ).scalars().all()
        )

    def total_count(self) -> int:
        return self._s.scalar(select(func.count(ProductMatch.id)))


class CategoryRepo:
    def __init__(self, session: Session):
        self._s = session

    def all(self) -> list[Category]:
        return list(self._s.scalars(select(Category).order_by(Category.name)).all())

    def get_by_name(self, name: str) -> Optional[Category]:
        return self._s.scalar(select(Category).where(Category.name == name))

    def create(self, name: str) -> Category:
        cat = Category(name=name)
        self._s.add(cat)
        self._s.flush()
        return cat

    def upsert(self, name: str) -> Category:
        cat = self.get_by_name(name)
        if cat is None:
            return self.create(name)
        return cat


class MasterProductRepo:
    def __init__(self, session: Session):
        self._s = session

    def all(self) -> list[MasterProduct]:
        return list(self._s.scalars(select(MasterProduct)).all())

    def get_with_relations(
        self,
        search: Optional[str] = None,
        category: Optional[str] = None,
        limit: int = 100,
    ) -> list[MasterProduct]:
        query = (
            select(MasterProduct)
            .options(
                selectinload(MasterProduct.matches).selectinload(ProductMatch.found_product).selectinload(FoundProduct.task),
            )
        )

        if search:
            search_term = f"%{search}%"
            query = query.where(MasterProduct.name.ilike(search_term))

        if category:
            query = query.where(MasterProduct.attributes["category"].astext == category)

        query = query.order_by(MasterProduct.id).limit(limit)
        return list(self._s.execute(query).scalars().all())

    def get_by_id(self, id: int) -> Optional[MasterProduct]:
        return self._s.get(MasterProduct, id)

    def create(self, category_id: int, name: str, **kwargs) -> MasterProduct:
        mp = MasterProduct(category_id=category_id, name=name, **kwargs)
        self._s.add(mp)
        self._s.flush()
        return mp

    def total_count(self) -> int:
        return self._s.scalar(select(func.count(MasterProduct.id)))


def source_total_count(session: Session) -> int:
    return session.scalar(select(func.count(Source.id)))
