"""FastAPI application entrypoint and lifecycle management."""

from contextlib import asynccontextmanager
import logging
from pathlib import Path
import re
import uuid

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.datastructures import MutableHeaders

from api.routes import (
    agents,
    applications,
    auth,
    dashboard,
    documents,
    followups,
    health,
    interviews,
    jobs,
    messages,
    notifications,
    oauth,
    profile,
)
from config.logging_config import setup_logging
from config.settings import get_settings
from database.session import check_db_health, init_db

setup_logging()
logger = logging.getLogger("careerpilot.api")


_REQ_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{4,64}$")


class SecurityHeadersMiddleware:
    """Pure ASGI middleware adding security headers and X-Request-ID without buffering bodies."""

    def __init__(self, app, is_production: bool = False):
        self.app = app
        self.is_production = is_production

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        req_headers = dict(scope.get("headers") or [])
        raw_id = req_headers.get(b"x-request-id", b"").decode("latin-1", errors="ignore").strip()
        request_id = raw_id if _REQ_ID_RE.match(raw_id) else uuid.uuid4().hex[:16]
        scope.setdefault("state", {})["request_id"] = request_id

        async def send_with_headers(message):
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["X-Request-ID"] = request_id
                headers.setdefault("X-Content-Type-Options", "nosniff")
                headers.setdefault("X-Frame-Options", "DENY")
                headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
                headers.setdefault(
                    "Permissions-Policy", "camera=(), microphone=(), geolocation=()"
                )
                if self.is_production:
                    headers.setdefault(
                        "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
                    )
            await send(message)

        await self.app(scope, receive, send_with_headers)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize database, seed default profile/CVs/repos/rules, and start scheduler if enabled."""
    settings = get_settings()
    settings.validate_production_security()
    logger.info("Starting %s (%s)...", settings.app_name, settings.app_env)
    if settings.is_production:
        db_health = check_db_health()
        logger.info(
            "Production startup: skipping init_db() and demo seeding (schema managed by Alembic). DB status=%s dialect=%s",
            db_health.get("status"),
            db_health.get("dialect", "unknown"),
        )
        if db_health.get("status") != "healthy":
            logger.warning("Database health check warning on startup: %s", db_health.get("error"))
    else:
        init_db()

    scheduler_started = False
    if settings.scheduler_enabled:
        try:
            from automation.scheduler import start_scheduler

            start_scheduler()
            scheduler_started = True
        except ImportError:
            logger.warning("Scheduler module not available; skipping scheduler startup.")

    yield

    if scheduler_started:
        try:
            from automation.scheduler import shutdown_scheduler

            shutdown_scheduler()
        except ImportError:
            pass
    logger.info("Shutting down %s.", settings.app_name)


def create_app() -> FastAPI:
    """Create and configure the FastAPI application instance."""
    settings = get_settings()

    app = FastAPI(
        title=settings.app_name,
        description=(
            "Personal autonomous job-search assistant powered by FastAPI, "
            "LangGraph, local Ollama (Qwen2.5 / Llama), PyMuPDF, python-docx, SQLAlchemy/PostgreSQL, "
            "GitHub API, Gmail, Google Calendar, Playwright, and BeautifulSoup4."
        ),
        version="1.1.0",
        lifespan=lifespan,
    )

    allowed_origins = settings.cors_allowed_origins
    allow_origin_regex = settings.cors_origin_regex.strip() or None
    app.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins,
        allow_origin_regex=allow_origin_regex,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        allow_private_network=True,
    )
    app.add_middleware(
        SecurityHeadersMiddleware,
        is_production=settings.is_production,
    )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception):
        request_id = getattr(request.state, "request_id", uuid.uuid4().hex[:16])
        logger.exception("Unhandled error (request_id=%s): %s", request_id, exc)
        return JSONResponse(
            status_code=500,
            content={
                "detail": "An internal server error occurred.",
                "request_id": request_id,
            },
            headers={"X-Request-ID": request_id},
        )

    static_dir = Path(__file__).resolve().parent.parent / "dashboard" / "static"
    static_dir.mkdir(parents=True, exist_ok=True)
    app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(oauth.router)
    app.include_router(profile.router)
    app.include_router(documents.router)
    app.include_router(jobs.router)
    app.include_router(applications.router)
    app.include_router(messages.router)
    app.include_router(notifications.router)
    app.include_router(interviews.router)
    app.include_router(followups.router)
    app.include_router(agents.router)
    app.include_router(dashboard.router)

    return app


app = create_app()
