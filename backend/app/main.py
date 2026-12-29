"""FamilySpend FastAPI application entrypoint."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Response, status
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session

import app.models  # noqa: F401  Ensure ORM metadata is loaded
from app.config import get_settings
from app.database import Base, SessionLocal, check_database_connection, engine, get_db
from app.middleware.error_handlers import register_exception_handlers
from app.routers import (
    analytics,
    auth,
    budgets,
    categories,
    dashboard,
    expenses,
    families,
    notifications,
)
from app.services.category_service import seed_default_categories
from app.websocket.router import router as ws_router

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger("familyspend")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    if settings.AUTO_CREATE_TABLES:
        Base.metadata.create_all(bind=engine)
    if settings.SEED_DEFAULT_CATEGORIES:
        db = SessionLocal()
        try:
            seed_default_categories(db)
        except Exception:
            logger.warning("Skipping default category seed at startup (schema may not be migrated yet).")
        finally:
            db.close()
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.APP_NAME,
        version="1.0.0",
        description="Collaborative real-time family expense tracker API.",
        docs_url=None if settings.is_production else "/docs",
        redoc_url=None if settings.is_production else "/redoc",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    )

    register_exception_handlers(app)

    prefix = settings.API_PREFIX.rstrip("/")
    app.include_router(auth.router, prefix=prefix)
    app.include_router(families.router, prefix=prefix)
    app.include_router(categories.router, prefix=prefix)
    app.include_router(expenses.router, prefix=prefix)
    app.include_router(dashboard.router, prefix=prefix)
    app.include_router(budgets.router, prefix=prefix)
    app.include_router(analytics.router, prefix=prefix)
    app.include_router(notifications.router, prefix=prefix)
    app.include_router(ws_router)

    @app.get("/health", tags=["Health"])
    def health_check(response: Response, db: Session = Depends(get_db)) -> dict:
        try:
            check_database_connection(db)
            return {
                "status": "healthy",
                "service": settings.APP_NAME,
                "database": "connected",
            }
        except Exception:
            response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
            return {
                "status": "unhealthy",
                "service": settings.APP_NAME,
                "database": "disconnected",
            }

    return app


app = create_app()
