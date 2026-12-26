"""Per-user Google OAuth 2.0 web flow and encrypted credential storage."""

import logging
from pathlib import Path
from typing import Any, Callable, Dict, Optional

from sqlalchemy.orm import Session

from config.settings import get_settings
from database.models import UserOAuthToken
from services.audit_service import log_activity
from services.auth_service import (
    AuthenticationError,
    create_signed_state,
    decrypt_secret,
    encrypt_secret,
    verify_signed_state,
)

logger = logging.getLogger("careerpilot.services.oauth")

GOOGLE_OAUTH_SCOPES = [
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.compose",
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/calendar.readonly",
    "https://www.googleapis.com/auth/calendar.events",
]


def _build_flow(redirect_uri: str):
    from google_auth_oauthlib.flow import Flow

    settings = get_settings()
    secrets_path = Path(settings.google_client_secrets_file)
    if not secrets_path.exists():
        raise RuntimeError(
            f"Google OAuth client secrets file not found at '{secrets_path}'. "
            "Place credentials/google_credentials.json to enable Google OAuth."
        )
    return Flow.from_client_secrets_file(
        str(secrets_path),
        scopes=GOOGLE_OAUTH_SCOPES,
        redirect_uri=redirect_uri,
    )


def get_google_authorize_url(
    user_id: int, redirect_uri: Optional[str] = None
) -> Dict[str, str]:
    """Generate a Google OAuth 2.0 consent URL bound cleanly to user_id via signed state."""
    settings = get_settings()
    configured_redirect = settings.google_oauth_redirect_uri.strip()
    if redirect_uri and redirect_uri.strip() != configured_redirect:
        raise ValueError("Invalid OAuth redirect_uri: must match configured callback URL.")
    target_redirect = configured_redirect
    state = create_signed_state({"user_id": user_id, "provider": "google"}, expires_minutes=15)
    flow = _build_flow(target_redirect)
    auth_url, _ = flow.authorization_url(
        access_type="offline",
        include_granted_scopes="true",
        prompt="consent",
        state=state,
    )
    return {
        "authorization_url": auth_url,
        "state": state,
        "redirect_uri": target_redirect,
    }


def save_user_google_token(
    db: Session,
    user_id: int,
    token_json: str,
    account_email: str = "",
    scopes: Optional[list] = None,
) -> UserOAuthToken:
    """Encrypt and store (or update) a user's Google OAuth token JSON in the database."""
    encrypted = encrypt_secret(token_json)
    record = (
        db.query(UserOAuthToken)
        .filter(
            UserOAuthToken.user_id == user_id,
            UserOAuthToken.provider == "google",
        )
        .first()
    )
    if record is None:
        record = UserOAuthToken(
            user_id=user_id,
            provider="google",
            google_email=account_email,
            encrypted_token_json=encrypted,
            scopes=scopes or GOOGLE_OAUTH_SCOPES,
            gmail_enabled=True,
            calendar_enabled=True,
        )
        db.add(record)
    else:
        record.encrypted_token_json = encrypted
        if account_email:
            record.google_email = account_email
        if scopes is not None:
            record.scopes = scopes
        record.gmail_enabled = True
        record.calendar_enabled = True

    db.flush()
    log_activity(
        db,
        agent_name="OAuthService",
        action="connect_google_oauth",
        summary=f"Connected encrypted Google OAuth for user #{user_id} ({account_email or 'account linked'}).",
        entity_type="user_oauth_token",
        entity_id=record.id,
        user_id=user_id,
    )
    db.commit()
    db.refresh(record)
    return record


def complete_google_oauth_callback(
    db: Session, code: str, state: str, redirect_uri: Optional[str] = None
) -> Dict[str, Any]:
    """Verify signed state, exchange OAuth code for tokens, and persist per-user encrypted token."""
    payload = verify_signed_state(state)
    user_id = payload.get("user_id")
    if not isinstance(user_id, int):
        raise AuthenticationError("Invalid OAuth state user identifier.")

    settings = get_settings()
    target_redirect = (redirect_uri or settings.google_oauth_redirect_uri).strip()
    flow = _build_flow(target_redirect)
    flow.fetch_token(code=code)
    creds = flow.credentials
    token_json = creds.to_json()

    account_email = ""
    try:
        from googleapiclient.discovery import build

        gmail_service = build("gmail", "v1", credentials=creds, cache_discovery=False)
        profile_info = gmail_service.users().getProfile(userId="me").execute()
        account_email = profile_info.get("emailAddress", "")
    except Exception as exc:
        logger.debug("Could not fetch Gmail profile email during OAuth callback: %s", exc)

    record = save_user_google_token(
        db=db,
        user_id=user_id,
        token_json=token_json,
        account_email=account_email,
        scopes=list(getattr(creds, "scopes", None) or GOOGLE_OAUTH_SCOPES),
    )
    return {
        "connected": True,
        "provider": "google",
        "user_id": user_id,
        "account_email": record.google_email,
        "scopes": record.scopes,
    }


def get_user_google_token_json(
    db: Session, user_id: int, service: str = "gmail"
) -> Optional[str]:
    """Return decrypted Google OAuth JSON for the given user if connected and enabled."""
    q = db.query(UserOAuthToken).filter(
        UserOAuthToken.user_id == user_id,
        UserOAuthToken.provider == "google",
        UserOAuthToken.encrypted_token_json != "",
    )
    if service == "gmail":
        q = q.filter(UserOAuthToken.gmail_enabled.is_(True))
    elif service == "calendar":
        q = q.filter(UserOAuthToken.calendar_enabled.is_(True))

    record = q.first()
    if record is None or not record.encrypted_token_json:
        return None
    try:
        return decrypt_secret(record.encrypted_token_json)
    except Exception as exc:
        logger.warning("Failed to decrypt OAuth token for user #%s: %s", user_id, exc)
        return None


def make_token_refresh_callback(db: Session, user_id: int) -> Callable[[str], None]:
    """Return callback persisting refreshed Google OAuth token JSON back to DB encrypted."""

    def _on_refresh(new_token_json: str) -> None:
        try:
            save_user_google_token(db=db, user_id=user_id, token_json=new_token_json)
        except Exception as exc:
            logger.warning("Could not persist refreshed OAuth token for user #%s: %s", user_id, exc)

    return _on_refresh


def get_google_connection_status(db: Session, user_id: int) -> Dict[str, Any]:
    """Return safe Google OAuth status for a user (never exposes token contents)."""
    settings = get_settings()
    record = (
        db.query(UserOAuthToken)
        .filter(
            UserOAuthToken.user_id == user_id,
            UserOAuthToken.provider == "google",
        )
        .first()
    )
    secrets_ready = Path(settings.google_client_secrets_file).exists()
    connected_via_db = bool(
        record
        and record.encrypted_token_json
        and (record.gmail_enabled or record.calendar_enabled)
    )
    return {
        "provider": "google",
        "connected": connected_via_db,
        "account_email": record.google_email if connected_via_db and record else "",
        "scopes": record.scopes if connected_via_db and record else [],
        "updated_at": record.updated_at if connected_via_db and record else None,
        "oauth_client_configured": secrets_ready,
    }


def disconnect_google_oauth(db: Session, user_id: int) -> bool:
    """Deactivate and wipe stored Google OAuth token for a user."""
    record = (
        db.query(UserOAuthToken)
        .filter(
            UserOAuthToken.user_id == user_id,
            UserOAuthToken.provider == "google",
        )
        .first()
    )
    if record is None:
        return False
    rec_id = record.id
    db.delete(record)
    log_activity(
        db,
        agent_name="OAuthService",
        action="disconnect_google_oauth",
        summary=f"Disconnected and removed Google OAuth token for user #{user_id}.",
        entity_type="user_oauth_token",
        entity_id=rec_id,
        user_id=user_id,
    )
    db.commit()
    return True


def get_user_gmail_client(db: Session, user_id: int):
    """Instantiate a GmailClient strictly scoped to user_id."""
    from integrations.gmail_client import GmailClient

    token_json = get_user_google_token_json(db, user_id, service="gmail")
    return GmailClient(
        token_json=token_json,
        on_token_refresh=make_token_refresh_callback(db, user_id) if token_json else None,
        allow_local_file_fallback=(user_id == 1 and not get_settings().is_production),
    )


def get_user_calendar_client(db: Session, user_id: int):
    """Instantiate a GoogleCalendarClient strictly scoped to user_id."""
    from integrations.calendar_client import GoogleCalendarClient

    token_json = get_user_google_token_json(db, user_id, service="calendar")
    return GoogleCalendarClient(
        token_json=token_json,
        on_token_refresh=make_token_refresh_callback(db, user_id) if token_json else None,
        allow_local_file_fallback=(user_id == 1 and not get_settings().is_production),
    )
