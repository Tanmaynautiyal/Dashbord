import logging
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.api.admin import router as admin_router
from app.api.auth import router as auth_router
from app.api.chat import router as chat_router
from app.api.dashboard import router as dashboard_router
from app.api.email import router as email_router
from app.api.notifications import router as notifications_router
from app.api.quiz import router as quiz_router
from app.api.scrape import router as scrape_router
from app.api.tools import router as tools_router
from app.core.config import get_settings
from app.database.base import Base
from app.database.seed import seed_content_if_needed
from app.database.session import SessionLocal, engine


logger = logging.getLogger(__name__)


def create_app() -> FastAPI:
    settings = get_settings()

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        if not settings.production and engine.dialect.name == "sqlite":
            # Development convenience for fresh local databases.
            Base.metadata.create_all(bind=engine)
            with SessionLocal() as db:
                seed_content_if_needed(db)
        yield

    app = FastAPI(
        title="Developer Productivity Dashboard API", debug=False, lifespan=lifespan,
        docs_url=None if settings.production else "/docs",
        redoc_url=None if settings.production else "/redoc",
        openapi_url=None if settings.production else "/openapi.json",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
    )

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, __: RequestValidationError) -> JSONResponse:
        return JSONResponse(status_code=422, content={"detail": "Invalid request data. Check the submitted fields."})

    @app.middleware("http")
    async def protect_responses(request: Request, call_next):
        try:
            response = await call_next(request)
        except Exception as exc:
            logger.error("Unhandled API error (%s).", type(exc).__name__)
            response = JSONResponse(status_code=500, content={"detail": "An internal error occurred."})
        response.headers["X-Content-Type-Options"] = "nosniff"
        if request.url.path.startswith(("/auth/", "/api/auth/")):
            response.headers["Cache-Control"] = "no-store"
        return response

    routes = APIRouter()
    routes.add_api_route("/health", health_check, methods=["GET"])
    routes.add_api_route("/", root_check, methods=["GET"])
    for router in (
        auth_router, dashboard_router, scrape_router, admin_router, tools_router,
        chat_router, quiz_router, notifications_router, email_router,
    ):
        routes.include_router(router)
    app.include_router(routes)
    app.include_router(routes, prefix="/api")
    return app


def health_check():
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except SQLAlchemyError:
        return JSONResponse(status_code=503, content={"status": "unavailable", "service": "dashboard-api"})
    return {"status": "ok", "service": "dashboard-api"}


def root_check() -> dict:
    return {"status": "ok", "service": "dashboard-api"}


app = create_app()
