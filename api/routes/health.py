"""Health and system readiness endpoints."""

from pathlib import Path

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from api.dependencies import require_admin
from api.schemas import HealthResponse
from config.settings import get_settings
from database.models import Application, Job, User
from database.session import check_db_health, get_db
from integrations.ollama_client import OllamaClient

router = APIRouter(prefix="/api", tags=["Health"])


@router.get("/health", response_model=HealthResponse)
def health_check() -> HealthResponse:
    """Return service, database, local Ollama AI, integration, and safety configuration health."""
    settings = get_settings()
    db_health = check_db_health()
    ollama_status = OllamaClient().check_connection(timeout=0.8)

    scheduler_running = False
    try:
        from automation.scheduler import get_scheduler_status

        scheduler_running = get_scheduler_status().get("running", False)
    except ImportError:
        scheduler_running = False

    gmail_creds_exist = Path(settings.google_client_secrets_file).exists()
    google_token_exist = Path(settings.google_token_file).exists()

    integrations = {
        "llm_provider": "ollama",
        "ollama_enabled": settings.ollama_enabled,
        "ollama_local_only": ollama_status["local_only"],
        "ollama_configured": settings.ollama_configured,
        "ollama_model": settings.ollama_model,
        "ollama_resolved_model": ollama_status["resolved_model"],
        "ollama_fallback_model": settings.ollama_fallback_model,
        "ollama_reachable": ollama_status["available"],
        "ollama_primary_model_ready": ollama_status["primary_model_ready"],
        "ollama_cloud_enabled": ollama_status["cloud_enabled"],
        "ollama_cloud_configured": ollama_status["cloud_configured"],
        "ollama_cloud_model": ollama_status["cloud_model"],
        "gmail_enabled": settings.gmail_enabled,
        "google_calendar_enabled": settings.google_calendar_enabled,
        "scheduler_enabled": settings.scheduler_enabled,
        "scheduler_running": scheduler_running,
    }
    if not settings.is_production:
        integrations.update(
            {
                "ollama_base_url": settings.ollama_base_url,
                "ollama_installed_models": ollama_status["installed_models"],
                "ollama_models_dir": settings.ollama_models_dir,
                "ollama_error": ollama_status["error"],
                "google_credentials_present": gmail_creds_exist,
                "google_token_present": google_token_exist,
            }
        )

    return HealthResponse(
        status="ok" if db_health.get("status") == "healthy" else "degraded",
        app_name=settings.app_name,
        environment=settings.app_env,
        database=db_health,
        integrations=integrations,
        safety={
            "require_application_approval": settings.require_application_approval,
            "require_message_approval": settings.require_message_approval,
            "auto_apply_max_per_day": settings.auto_apply_max_per_day,
            "strict_no_fabrication": settings.strict_no_fabrication,
            "playwright_respect_robots": settings.playwright_respect_robots,
        },
    )


@router.get("/admin/overview")
def admin_overview(
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    """Return aggregate non-PII platform counts restricted strictly to admin users."""
    return {
        "total_users": db.query(User).count(),
        "active_users": db.query(User).filter(User.is_active.is_(True)).count(),
        "total_jobs": db.query(Job).count(),
        "total_applications": db.query(Application).count(),
    }
