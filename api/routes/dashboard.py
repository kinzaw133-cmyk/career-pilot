"""Per-user dashboard summary API and preserved FastAPI HTML UI entrypoint."""

from pathlib import Path

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from api.dependencies import get_current_user
from api.schemas import DashboardSummaryResponse
from database.models import User
from database.session import get_db
from services.dashboard_service import get_dashboard_summary

router = APIRouter(tags=["Dashboard"])

TEMPLATES_DIR = Path(__file__).resolve().parent.parent.parent / "dashboard" / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))


@router.get("/api/dashboard/summary", response_model=DashboardSummaryResponse)
def dashboard_summary(
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> DashboardSummaryResponse:
    """Return aggregated dashboard KPIs, matches, applications, and messages for current_user."""
    summary = get_dashboard_summary(db, user_id=current_user.id)
    return DashboardSummaryResponse.model_validate(summary)


@router.get("/api/analytics")
def career_analytics(
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> dict:
    """Return real SQL-backed career analytics, response rates, source & CV metrics."""
    from services.analytics_service import get_career_analytics

    return get_career_analytics(db, user_id=current_user.id)


@router.get("/", response_class=HTMLResponse)
def dashboard_page(request: Request) -> HTMLResponse:
    """Serve the preserved CareerPilot AI HTML dashboard."""
    index_file = TEMPLATES_DIR / "index.html"
    if not index_file.exists():
        return HTMLResponse(
            "<h1>CareerPilot AI Backend Running</h1><p>Visit <a href='/docs'>/docs</a> for OpenAPI documentation.</p>"
        )
    return templates.TemplateResponse(request, "index.html")
