"""Per-user Google OAuth 2.0 endpoints for connecting Gmail and Google Calendar."""

from typing import Optional
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from api.dependencies import get_current_user
from api.schemas import GoogleOAuthStatusResponse
from config.settings import get_settings
from database.models import User
from database.session import get_db
from services.auth_service import AuthenticationError
from services.oauth_service import (
    complete_google_oauth_callback,
    disconnect_google_oauth,
    get_google_authorize_url,
    get_google_connection_status,
)

router = APIRouter(prefix="/api/oauth/google", tags=["Google OAuth 2.0"])


@router.get("/status", response_model=GoogleOAuthStatusResponse)
def google_oauth_status(
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> GoogleOAuthStatusResponse:
    """Return Google OAuth connection status for the authenticated user."""
    status_info = get_google_connection_status(db, user_id=current_user.id)
    return GoogleOAuthStatusResponse.model_validate(status_info)


@router.get("/authorize-url")
def google_authorize_url(
    redirect_uri: Optional[str] = Query(default=None),
    current_user: User = Depends(get_current_user),
) -> dict:
    """Generate a Google OAuth 2.0 consent URL bound securely to current_user."""
    try:
        return get_google_authorize_url(user_id=current_user.id, redirect_uri=redirect_uri)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/callback")
def google_oauth_callback(
    code: Optional[str] = Query(default=None),
    state: Optional[str] = Query(default=None),
    error: Optional[str] = Query(default=None),
    format: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
):
    """Handle Google OAuth callback, encrypt user token, and redirect back to Next.js settings."""
    settings = get_settings()
    frontend_settings = f"{settings.frontend_url.rstrip('/')}/settings"

    if error:
        if format == "json":
            raise HTTPException(status_code=400, detail=f"Google OAuth denied: {error}")
        return RedirectResponse(
            url=f"{frontend_settings}?google_oauth_error={quote(str(error)[:200], safe='')}"
        )

    if not code or not state:
        raise HTTPException(status_code=400, detail="Missing OAuth code or state parameter.")

    try:
        result = complete_google_oauth_callback(db, code=code, state=state)
    except AuthenticationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Google OAuth exchange failed: {exc}") from exc

    if format == "json":
        return result
    return RedirectResponse(url=f"{frontend_settings}?google_oauth=connected")


@router.delete("/disconnect")
def google_oauth_disconnect(
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> dict:
    """Disconnect Google OAuth and clear the user's encrypted token."""
    removed = disconnect_google_oauth(db, user_id=current_user.id)
    return {"disconnected": removed, "provider": "google"}
