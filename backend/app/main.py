"""FastAPI application factory, lifespan, middleware, API routes, and static mount."""

import re
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.staticfiles import StaticFiles

from app.api.v1.health import router as health_router
from app.api.v1.router import api_v1_router
from app.core.config import Settings, get_settings
from app.core.errors import NotFoundError, register_exception_handlers
from app.core.logging import configure_logging, get_logger, request_id_var
from app.core.security import security_headers_for_env
from app.dependencies import build_container

logger = get_logger(__name__)
_STATIC_DIR = Path(__file__).resolve().parent / "static"


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Initialize adapters once on startup and close shared HTTP pool on shutdown."""
    settings: Settings = app.state.settings
    container = build_container(settings)
    app.state.container = container
    logger.info("Application started", extra={"adapters": container.adapters})
    try:
        yield
    finally:
        await container.http_client.aclose()
        logger.info("Application shutdown complete")


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the FastAPI application."""
    resolved_settings = settings or get_settings()
    configure_logging(resolved_settings.LOG_LEVEL)

    app = FastAPI(
        title=resolved_settings.APP_NAME,
        version=resolved_settings.APP_VERSION,
        lifespan=lifespan,
    )
    app.state.settings = resolved_settings

    security_headers = security_headers_for_env(resolved_settings.ENV)

    app.add_middleware(GZipMiddleware, minimum_size=500)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.allowed_origins_list,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def security_and_correlation_middleware(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        incoming_id = request.headers.get("X-Request-ID", "").strip()
        req_id = (
            incoming_id
            if incoming_id and re.fullmatch(r"[A-Za-z0-9._-]{1,64}", incoming_id)
            else uuid.uuid4().hex
        )
        token = request_id_var.set(req_id)
        start = time.perf_counter()
        try:
            response = await call_next(request)
        finally:
            request_id_var.reset(token)

        for header_name, header_value in security_headers.items():
            response.headers[header_name] = header_value
        response.headers["X-Request-ID"] = req_id

        path = request.url.path
        if (
            "/verify/" in path
            or "/handover/" in path
            or (request.method == "DELETE" and path.startswith("/api/v1/items/"))
        ):
            response.headers["Cache-Control"] = "no-store"
        elif (
            path == "/styles.css" or (path.startswith("/js/") and path.endswith(".js"))
        ) and response.status_code < 400:
            response.headers["Cache-Control"] = "public, max-age=3600"

        latency_ms = max(0, round((time.perf_counter() - start) * 1000))
        logger.info(
            "HTTP request completed",
            extra={
                "method": request.method,
                "path": path,
                "status_code": response.status_code,
                "latency_ms": latency_ms,
                "request_id": req_id,
            },
        )
        return response

    register_exception_handlers(app)
    app.include_router(health_router)
    app.include_router(api_v1_router)

    @app.api_route(
        "/api",
        methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"],
        include_in_schema=False,
    )
    @app.api_route(
        "/api/{rest:path}",
        methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"],
        include_in_schema=False,
    )
    async def api_not_found(rest: str = "") -> Response:
        _ = rest
        raise NotFoundError("API endpoint not found.")

    if _STATIC_DIR.is_dir():
        app.mount("/", StaticFiles(directory=str(_STATIC_DIR), html=True), name="static")

    return app


app = create_app()
