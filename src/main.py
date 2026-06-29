"""AI-Healer main FastAPI application entry point."""

from __future__ import annotations

import time
from contextlib import asynccontextmanager
from typing import AsyncGenerator, Callable

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from structlog.contextvars import bind_contextvars, clear_contextvars

from src.api.router import api_router
from src.config import get_settings
from src.utils.logging import get_logger, setup_logging

settings = get_settings()

# Ensure directories exist
settings.ensure_directories()

# Setup structured logging
setup_logging(debug=settings.DEBUG, log_dir=str(settings.logs_path))
logger = get_logger()

@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Application lifespan: initialise DB tables and log startup/shutdown."""
    # ── Startup ───────────────────────────────────────────────────────────────
    logger.info("ai_healer_starting", version=settings.APP_VERSION)
    try:
        from src.db.database import engine
        from src.db.models import Base, DB_SCHEMA
        async with engine.begin() as conn:
            await conn.execute(text(f"CREATE SCHEMA IF NOT EXISTS {DB_SCHEMA}"))
            await conn.run_sync(Base.metadata.create_all)
        logger.info("database_tables_ready", db_url=settings.DATABASE_URL)
    except Exception as exc:
        logger.error("database_init_failed", error=str(exc))
        raise

    # ── Production safety validation ──────────────────────────────────────────
    if not settings.DEBUG:
        if settings.API_KEY.get_secret_value() == "dev-key-change-me":
            logger.error("startup_security_error", detail="API_KEY is still the default dev value — set a real key before production")
            raise RuntimeError("API_KEY not changed from default — refusing to start in production mode")
        if "localhost" in settings.DATABASE_URL and "127.0.0.1" not in settings.DATABASE_URL:
            logger.warning("startup_warning", detail="DATABASE_URL points to localhost — verify this is correct for production")
        if settings.CORS_ORIGINS.strip() == "*":
            logger.warning("startup_warning", detail="CORS_ORIGINS=* in production — restrict to specific domains")
        if settings.ALLOWED_HTML_DIRS.strip() == "*":
            logger.warning("startup_warning", detail="ALLOWED_HTML_DIRS=* in production — set specific allowed dirs for file path inputs")

    # ── Model routing ─────────────────────────────────────────────────────────
    _openrouter_key = (
        settings.OPENROUTER_API_KEY.get_secret_value()
        if settings.OPENROUTER_API_KEY
        else ""
    )
    if _openrouter_key and _openrouter_key != "your_api_key_here":
        logger.info(
            "openrouter_mode",
            model=settings.OPENROUTER_MODEL,
            detail="API 1 and API 2 use OpenRouter via call_model()",
        )
    else:
        logger.warning(
            "openrouter_not_configured",
            detail="Set OPENROUTER_API_KEY before calling LLM-backed APIs",
        )

    # PRODUCTION: uncomment this block when switching to the local HuggingFace model.
    # Also re-enable the openrouter_mode log above to log the local model instead.
    # import os
    # _model_server = os.environ.get("MODEL_SERVER_URL", "").rstrip("/")
    # if _model_server:
    #     # Model lives in the model-server container.
    #     # docker-compose already waited for model-server health before starting
    #     # this container, so by the time we reach here the model is loaded.
    #     # Agents call model-server over HTTP — no model in this process at all.
    #     try:
    #         import httpx
    #
    #         response = httpx.get(f"{_model_server}/health", timeout=10.0)
    #         response.raise_for_status()
    #         logger.info(
    #             "model_server_mode",
    #             url=_model_server,
    #             model=response.json().get("model"),
    #             detail="Model loaded in model-server container — API uses HTTP inference",
    #         )
    #     except Exception as exc:
    #         logger.error("model_server_unreachable", url=_model_server, error=str(exc))
    #         raise
    # else:
    #     # Local mode (running outside Docker without a model-server container).
    #     # Load the model in-process — takes 1-3 minutes on first run.
    #     try:
    #         from src.agents.model_manager import ModelManager
    #         mm = ModelManager.get_instance()
    #         await mm.startup_check()
    #         loaded = mm.get_loaded()
    #         if loaded is not None:
    #             logger.info("agent_model_loaded", model=loaded[0])
    #         else:
    #             logger.warning("agent_model_not_ready_yet",
    #                            detail="Model still loading — agents will wait")
    #     except Exception as exc:
    #         logger.warning("agent_model_check_failed", error=str(exc))

    yield  # Application runs here

    # ── Shutdown ──────────────────────────────────────────────────────────────
    logger.info("ai_healer_shutdown")


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    app = FastAPI(
        title=settings.APP_NAME,
        version=settings.APP_VERSION,
        description="AI-powered self-healing UI infrastructure platform.",
        docs_url="/docs",
        redoc_url="/redoc",
        lifespan=lifespan,
    )

    # CORS Middleware — origins from config (set CORS_ORIGINS in .env for prod)
    _cors_origins_raw = settings.CORS_ORIGINS.strip()
    _cors_origins = (
        ["*"] if _cors_origins_raw == "*"
        else [o.strip() for o in _cors_origins_raw.split(",") if o.strip()]
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=_cors_origins,
        allow_credentials=_cors_origins_raw != "*",  # credentials need specific origins
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "Authorization", "X-API-Key", "X-Request-ID"],
    )

    @app.middleware("http")
    async def request_logging_middleware(request: Request, call_next: Callable) -> Response:
        """Middleware for structured request logging and timing."""
        clear_contextvars()
        request_id = request.headers.get("X-Request-ID", "unknown")
        
        # Bind context variables for all loggers in this request scope
        bind_contextvars(
            request_id=request_id,
            method=request.method,
            url=str(request.url),
            client=request.client.host if request.client else None,
        )

        start_time = time.perf_counter()
        
        try:
            response = await call_next(request)
            process_time = time.perf_counter() - start_time
            
            # Log successful response
            logger.info(
                "request_completed",
                status_code=response.status_code,
                duration_ms=round(process_time * 1000, 2)
            )
            return response
            
        except Exception as e:
            process_time = time.perf_counter() - start_time
            logger.exception(
                "request_failed",
                error=str(e),
                duration_ms=round(process_time * 1000, 2)
            )
            raise

    # Include the main router
    app.include_router(api_router, prefix="/api/v1")

    return app

app = create_app()

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("src.main:app", host="0.0.0.0", port=8000, reload=settings.DEBUG)
