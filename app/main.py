"""FastAPI application entrypoint."""

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse

from app.api.ask import router as ask_router
from app.api.routes import router
from app.audit.http import AuditMiddleware
from app.config import get_settings
from app.exceptions import register_exception_handlers
from app.logging_config import get_logger, setup_logging

logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    logger.info("Starting %s v%s (%s)", settings.app_name, settings.api_version, settings.environment)
    yield
    logger.info("Shutting down %s", settings.app_name)


def create_app() -> FastAPI:
    settings = get_settings()
    setup_logging(settings)

    app = FastAPI(
        title=settings.app_name,
        version=settings.api_version,
        lifespan=lifespan,
        docs_url="/docs" if settings.expose_openapi else None,
        redoc_url="/redoc" if settings.expose_openapi else None,
        openapi_url="/openapi.json" if settings.expose_openapi else None,
    )
    app.add_middleware(AuditMiddleware)
    app.include_router(router)
    app.include_router(ask_router)
    register_exception_handlers(app)

    demo_page = Path(__file__).resolve().parent / "static" / "index.html"

    @app.get("/", include_in_schema=False)
    def demo_ui() -> FileResponse:
        return FileResponse(demo_page)

    return app