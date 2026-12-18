"""FastAPI application entrypoint and lifecycle management."""

from contextlib import asynccontextmanager
import logging
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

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
from database.session import init_db

setup_logging()
logger = logging.getLogger("careerpilot.api")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize database, seed default profile/CVs/repos/rules, and start scheduler if enabled."""
    settings = get_settings()
    logger.info("Starting %s (%s)...", settings.app_name, settings.app_env)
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

    allowed_origins = list(
        {
            "http://localhost:8000",
            "http://127.0.0.1:8000",
            "http://localhost:3000",
            "http://127.0.0.1:3000",
            settings.frontend_url.rstrip("/"),
        }
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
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
