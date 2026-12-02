import logging
import os
import re
from typing import Optional
from pathlib import Path

import uvicorn

from fastapi import FastAPI, HTTPException, Query, UploadFile, File, Body
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session
from sqlalchemy import select

from services.base import ServiceBase
from services.db.repositories import (
    MasterProductRepo,
    FoundProductRepo,
    TaskRepo,
    CategoryRepo,
    MatchRepo,
    source_total_count,
)
from services.db.serializers import master_to_dict, found_to_dict
from services.db.models import FoundProduct, Source, Task

logger = logging.getLogger(__name__)

class Server(ServiceBase):
    _instance = None

    def __new__(cls, db=None, integration=None):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self, db=None, integration=None):
        if not hasattr(self, "app"):
            self.app = FastAPI(title="Hakaton Price Tracker")
        self.db = db
        self.integration = integration
        self.app.mount("/static", StaticFiles(directory=str(self.STATIC_PATH)), name="static")
        self._init_routes()

    def start(self):
        uvicorn.run(
            self.app,
            host="0.0.0.0",
            port=8000,
            log_level="info",
        )

    def _session(self) -> Session:
        if not self.db:
            raise HTTPException(status_code=503, detail="База данных не подключена")
        return self.db.SessionLocal()

    def _init_routes(self):
        @self.app.get("/api/products")
        def get_products(
            search: Optional[str] = Query(None, description="Поиск по названию"),
            category: Optional[str] = Query(None, description="Фильтр по категории"),
            limit: int = Query(100, ge=1, le=500),
        ):
            session = self._session()
            try:
                repo = MasterProductRepo(session)
                products = repo.get_with_relations(search=search, category=category, limit=limit)
                return [master_to_dict(p) for p in products]
            finally:
                session.close()

        @self.app.get("/api/products/{product_id}/found-products")
        def get_found_products(product_id: int):
            session = self._session()
            try:
                repo = FoundProductRepo(session)
                products = repo.get_by_master_product(product_id)

                result = []
                for fp in products:
                    task = fp.task
                    source = fp.source
                    price = float(fp.current_price) if fp.current_price else None
                    old_price = float(fp.price_before_discount) if fp.price_before_discount else None
                    result.append({
                        "id": fp.id,
                        "price": price,
                        "old_price": old_price,
                        "collected_at": task.created_at.isoformat() if task else None,
                        "source_name": source.name if source else "Неизвестно",
                        "source_code": source.code if source else "unknown",
                    })

                return result
            except Exception as e:
                logger.error("Error in get_found_products: %s", e, exc_info=True)
                raise HTTPException(status_code=500, detail=str(e))
            finally:
                session.close()

        @self.app.get("/api/categories")
        def get_categories():
            session = self._session()
            try:
                repo = CategoryRepo(session)
                return [{"id": c.id, "name": c.name} for c in repo.all()]
            finally:
                session.close()

        @self.app.post("/api/scan")
        def run_scan(request: Optional[dict] = Body(default=None)):
            if not self.integration:
                raise HTTPException(status_code=503, detail="Сервис ingestion не инициализирован")
            try:
                wb_url = None
                if request:
                    wb_url = request.get("url")
                
                if wb_url:
                    logger.info("Сканирование WB URL: %s", wb_url)
                    self.integration.download_html_from_url(wb_url)
                
                html_path = Path(self.HTML_PATH)
                uploaded_files = [f.name for f in html_path.iterdir() if f.suffix.lower() == '.html']
                
                if not uploaded_files:
                    raise HTTPException(status_code=400, detail="Нет HTML файлов для сканирования")
                
                stats = self.integration.run_html()
                
                for filename in uploaded_files:
                    file_path = html_path / filename
                    if file_path.exists():
                        file_path.unlink()
                        logger.info("Удалён загруженный файл: %s", filename)
                
                return {"status": "success", "stats": stats}
            except HTTPException:
                raise
            except Exception as e:
                logger.error("Ошибка при сканировании: %s", e, exc_info=True)
                raise HTTPException(status_code=500, detail=str(e))

        @self.app.post("/api/upload")
        async def upload_file(file: UploadFile = File(...)):
            try:
                if not file.filename or not file.filename.endswith('.html'):
                    raise HTTPException(status_code=400, detail="Допустимы только .html файлы")

                html_path = Path(self.HTML_PATH)
                html_path.mkdir(parents=True, exist_ok=True)
                file_path = html_path / file.filename

                with open(file_path, 'wb') as f:
                    content = await file.read()
                    f.write(content)

                return JSONResponse(content={
                    "status": "success",
                    "filename": file.filename,
                })
            except HTTPException:
                raise
            except Exception as e:
                logger.error("Ошибка загрузки файла: %s", e, exc_info=True)
                raise HTTPException(status_code=500, detail=str(e))

        @self.app.get("/api/uploaded-files")
        def get_uploaded_files():
            try:
                html_path = Path(self.HTML_PATH)
                if not html_path.exists():
                    return []
                files = [f for f in html_path.iterdir() if f.suffix.lower() == '.html']
                return [f.name for f in files]
            except Exception as e:
                logger.error("Ошибка получения списка файлов: %s", e, exc_info=True)
                raise HTTPException(status_code=500, detail=str(e))

        @self.app.delete("/api/uploaded-files/{filename}")
        async def remove_uploaded_file(filename: str):
            try:
                html_path = Path(self.HTML_PATH)
                file_path = html_path / filename
                if not file_path.exists():
                    raise HTTPException(status_code=404, detail="Файл не найден")
                file_path.unlink()
                return {"status": "success", "filename": filename}
            except HTTPException:
                raise
            except Exception as e:
                logger.error("Ошибка удаления файла: %s", e, exc_info=True)
                raise HTTPException(status_code=500, detail=str(e))

        @self.app.post("/api/scan/ozon")
        def run_ozon_scan(request: dict = Body(default=None)):
            if not self.integration:
                raise HTTPException(status_code=503, detail="Сервис ingestion не инициализирован")
            try:
                if not request:
                    raise HTTPException(status_code=400, detail="Отсутствуют параметры")
                
                url = request.get("url", "").strip()
                max_pages = request.get("max_pages", 1)
                max_products = request.get("max_products", 10)
                
                if not url:
                    raise HTTPException(status_code=400, detail="URL обязателен")
                
                ozon_pattern = r"^https?://(www\.)?ozon\."
                if not re.match(ozon_pattern, url):
                    raise HTTPException(status_code=400, detail="URL должен быть ozon.ru")
                
                logger.info("Сканирование Ozon: url=%s pages=%d products=%d", url, max_pages, max_products)
                
                stats = self.integration.run_ozon(
                    url=url,
                    max_pages=int(max_pages),
                    max_products=int(max_products),
                )
                
                return {"status": "success", "stats": stats}
            except HTTPException:
                raise
            except Exception as e:
                logger.error("Ошибка при сканировании Ozon: %s", e, exc_info=True)
                raise HTTPException(status_code=500, detail=str(e))

        @self.app.get("/api/tasks")
        def get_tasks(limit: int = Query(10, ge=1, le=50)):
            session = self._session()
            try:
                task_repo = TaskRepo(session)
                tasks = task_repo.all(limit=limit)
                return [
                    {
                        "id": t.id,
                        "created_at": t.created_at.isoformat() if t.created_at else None,
                        "total_items": t.total_items,
                        "total_matched": t.total_matched,
                        "total_unmatched": t.total_unmatched,
                        "total_new_masters": t.total_new_masters,
                        "status": t.status,
                    }
                    for t in tasks
                ]
            finally:
                session.close()

        @self.app.get("/api/tasks/{task_id}")
        def get_task_detail(task_id: int):
            session = self._session()
            try:
                task_repo = TaskRepo(session)
                task = task_repo.get_by_id(task_id)
                if not task:
                    raise HTTPException(status_code=404, detail="Задача не найдена")
                return {
                    "id": task.id,
                    "created_at": task.created_at.isoformat() if task.created_at else None,
                    "total_items": task.total_items,
                    "total_matched": task.total_matched,
                    "total_unmatched": task.total_unmatched,
                    "total_new_masters": task.total_new_masters,
                    "status": task.status,
                    "error_message": task.error_message,
                }
            except HTTPException:
                raise
            finally:
                session.close()

        @self.app.get("/api/stats")
        def get_stats():
            session = self._session()
            try:
                fp_repo = FoundProductRepo(session)
                task_repo = TaskRepo(session)
                match_repo = MatchRepo(session)

                return {
                    "total_products": fp_repo.total_count(),
                    "total_sources": source_total_count(session),
                    "total_matches": match_repo.total_count(),
                    "total_tasks": task_repo.total_count(),
                }
            finally:
                session.close()

        @self.app.get("/", response_class=HTMLResponse)
        def serve_index():
            try:
                index_path = self.STATIC_PATH / "index.html"
                return HTMLResponse(content=index_path.read_text(encoding="utf-8"))
            except FileNotFoundError:
                return HTMLResponse("<h1>Загружаю интерфейс...</h1>")
