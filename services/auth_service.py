"""Authentication, scrypt password hashing, signed JWT tokens, and Fernet OAuth token encryption."""

import base64
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import secrets
from typing import Any, Dict, Optional

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy.orm import Session

from config.settings import get_settings
from database.models import AutomationRule, Profile, User


class AuthenticationError(Exception):
    """Raised when registration, login, or token verification fails."""


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode((data + padding).encode("ascii"))


def _get_fernet() -> Fernet:
    """Derive a deterministic 32-byte Fernet key from AUTH_SECRET_KEY."""
    secret = get_settings().auth_secret_key.encode("utf-8")
    key_bytes = hashlib.sha256(secret).digest()
    return Fernet(base64.urlsafe_b64encode(key_bytes))


def encrypt_secret(plaintext: str) -> str:
    """Encrypt sensitive OAuth tokens at rest using Fernet."""
    return _get_fernet().encrypt(plaintext.encode("utf-8")).decode("ascii")


def decrypt_secret(ciphertext: str) -> str:
    """Decrypt stored OAuth tokens safely."""
    try:
        return _get_fernet().decrypt(ciphertext.encode("ascii")).decode("utf-8")
    except InvalidToken as exc:
        raise AuthenticationError("Stored OAuth token could not be decrypted.") from exc


def hash_password(password: str) -> str:
    """Hash password using salted scrypt (Python stdlib, no extra dependency)."""
    if len(password) < 8:
        raise AuthenticationError("Password must be at least 8 characters long.")
    salt = secrets.token_bytes(16)
    derived = hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=16384, r=8, p=1, dklen=32
    )
    return f"scrypt${_b64url_encode(salt)}${_b64url_encode(derived)}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Constant-time verification against a stored scrypt password hash."""
    try:
        algo, salt_b64, hash_b64 = stored_hash.split("$", 2)
        if algo != "scrypt":
            return False
        salt = _b64url_decode(salt_b64)
        expected = _b64url_decode(hash_b64)
        derived = hashlib.scrypt(
            password.encode("utf-8"), salt=salt, n=16384, r=8, p=1, dklen=32
        )
        return hmac.compare_digest(derived, expected)
    except Exception:
        return False


def create_access_token(
    user_id: int,
    email: str,
    expires_minutes: Optional[int] = None,
    role: str = "user",
) -> str:
    """Create an HS256-signed JWT access token."""
    settings = get_settings()
    exp_mins = expires_minutes or settings.auth_token_expire_minutes
    now = datetime.now(timezone.utc)
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": str(user_id),
        "email": email,
        "role": role,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=exp_mins)).timestamp()),
    }
    signing_input = (
        f"{_b64url_encode(json.dumps(header, separators=(',', ':')).encode('utf-8'))}."
        f"{_b64url_encode(json.dumps(payload, separators=(',', ':')).encode('utf-8'))}"
    )
    sig = hmac.new(
        settings.auth_secret_key.encode("utf-8"),
        signing_input.encode("ascii"),
        hashlib.sha256,
    ).digest()
    return f"{signing_input}.{_b64url_encode(sig)}"


def decode_access_token(token: str) -> Dict[str, Any]:
    """Verify HS256 signature and expiration against local secret or optional Supabase JWT secret."""
    settings = get_settings()
    parts = (token or "").strip().split(".")
    if len(parts) != 3:
        raise AuthenticationError("Invalid authentication token format.")

    signing_input = f"{parts[0]}.{parts[1]}"
    try:
        actual_sig = _b64url_decode(parts[2])
        payload = json.loads(_b64url_decode(parts[1]).decode("utf-8"))
    except Exception as exc:
        raise AuthenticationError("Malformed authentication token.") from exc

    secrets_to_check = [settings.auth_secret_key]
    if settings.supabase_jwt_secret.strip():
        secrets_to_check.append(settings.supabase_jwt_secret.strip())

    verified = False
    for sec in secrets_to_check:
        expected_sig = hmac.new(
            sec.encode("utf-8"), signing_input.encode("ascii"), hashlib.sha256
        ).digest()
        if hmac.compare_digest(actual_sig, expected_sig):
            verified = True
            break

    if not verified:
        raise AuthenticationError("Invalid authentication token signature.")

    exp = payload.get("exp")
    if exp is None or datetime.now(timezone.utc).timestamp() > float(exp):
        raise AuthenticationError("Authentication token has expired.")

    return payload


def create_signed_state(data: Dict[str, Any], expires_minutes: int = 15) -> str:
    """Create short-lived HMAC-signed state token for OAuth 2.0 CSRF protection."""
    settings = get_settings()
    payload = dict(data)
    payload["exp"] = int(
        (datetime.now(timezone.utc) + timedelta(minutes=expires_minutes)).timestamp()
    )
    raw = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    sig = hmac.new(
        settings.auth_secret_key.encode("utf-8"), raw.encode("ascii"), hashlib.sha256
    ).digest()
    return f"{raw}.{_b64url_encode(sig)}"


def verify_signed_state(state: str) -> Dict[str, Any]:
    """Verify signed OAuth state token and return payload."""
    settings = get_settings()
    parts = (state or "").split(".")
    if len(parts) != 2:
        raise AuthenticationError("Invalid OAuth state parameter.")
    raw, sig_b64 = parts
    expected = hmac.new(
        settings.auth_secret_key.encode("utf-8"), raw.encode("ascii"), hashlib.sha256
    ).digest()
    try:
        actual = _b64url_decode(sig_b64)
        payload = json.loads(_b64url_decode(raw).decode("utf-8"))
    except Exception as exc:
        raise AuthenticationError("Malformed OAuth state.") from exc

    if not hmac.compare_digest(actual, expected):
        raise AuthenticationError("OAuth state signature mismatch.")
    if datetime.now(timezone.utc).timestamp() > float(payload.get("exp", 0)):
        raise AuthenticationError("OAuth state expired. Please retry connecting.")
    return payload


def seed_user_automation_rules(db: Session, user_id: int) -> None:
    """Create isolated default safety & automation rules for a user."""
    default_rules = [
        {
            "rule_name": "auto_job_discovery",
            "description": "Automatically discover and analyze remote/entry-level jobs from permitted sources.",
            "enabled": True,
            "require_approval": False,
            "min_compatibility_score": 60.0,
            "max_daily_actions": 50,
            "allowed_sources": ["sample", "remotive", "arbeitnow"],
            "config": {
                "respect_robots": True,
                "remote_only": True,
                "filter_entry_levels": True,
                "preferred_roles": [
                    "Junior Full-Stack Developer",
                    "Full-Stack Developer",
                    "Frontend Developer",
                    "Python Developer",
                    "Django Developer",
                    "Software Engineer Intern",
                    "AI Application Developer",
                ],
            },
        },
        {
            "rule_name": "auto_prepare_applications",
            "description": "Prepare tailored cover letters, answers & select best CV for high-match jobs (requires approval before submit).",
            "enabled": False,
            "require_approval": True,
            "min_compatibility_score": 78.0,
            "max_daily_actions": 5,
            "allowed_sources": ["sample", "remotive", "arbeitnow"],
            "config": {"strict_no_fabrication": True},
        },
        {
            "rule_name": "auto_submit_applications",
            "description": "Submit applications automatically ONLY when explicitly enabled and approved by rule.",
            "enabled": False,
            "require_approval": True,
            "min_compatibility_score": 90.0,
            "max_daily_actions": 0,
            "allowed_sources": [],
            "config": {
                "never_bypass_captcha": True,
                "block_outdated_cv": True,
                "approval_mode": "approval",
            },
        },
        {
            "rule_name": "auto_send_messages",
            "description": "Send recruiter replies or follow-ups automatically (disabled by default for safety).",
            "enabled": False,
            "require_approval": True,
            "min_compatibility_score": 0.0,
            "max_daily_actions": 0,
            "allowed_sources": ["gmail"],
            "config": {"require_user_approval": True},
        },
        {
            "rule_name": "auto_reply_routine_emails",
            "description": "Auto-send pre-approved routine acknowledgments ONLY; never auto-negotiate interviews, salary, or offers.",
            "enabled": False,
            "require_approval": True,
            "min_compatibility_score": 0.0,
            "max_daily_actions": 5,
            "allowed_sources": ["gmail"],
            "config": {
                "allowed_classifications": ["application_confirmation"],
                "never_auto_send_sensitive": True,
                "email_mode": "approve_before_sending",
            },
        },
    ]

    for rule_data in default_rules:
        existing = (
            db.query(AutomationRule)
            .filter(
                AutomationRule.user_id == user_id,
                AutomationRule.rule_name == rule_data["rule_name"],
            )
            .first()
        )
        if existing is None:
            db.add(AutomationRule(user_id=user_id, **rule_data))


def register_user(
    db: Session,
    email: str,
    password: str,
    full_name: str,
    profession: str = "",
) -> User:
    """Register a brand-new isolated user account with an empty onboarding profile and safe default rules."""
    normalized_email = (email or "").strip().lower()
    if not normalized_email or "@" not in normalized_email:
        raise AuthenticationError("A valid email address is required.")

    existing = db.query(User).filter(User.email == normalized_email).first()
    if existing is not None:
        raise AuthenticationError("An account with this email already exists.")

    pw_hash = hash_password(password)
    clean_name = (full_name or normalized_email.split("@")[0]).strip()
    role = "admin" if normalized_email in get_settings().admin_email_set else "user"
    user = User(
        email=normalized_email,
        password_hash=pw_hash,
        full_name=clean_name,
        role=role,
        is_active=True,
        is_verified=True,
    )
    db.add(user)
    db.flush()

    profile = Profile(
        user_id=user.id,
        full_name=clean_name,
        headline=profession.strip() or "Job Seeker",
        profession=profession.strip(),
        email=normalized_email,
        desired_roles=[profession.strip()] if profession.strip() else [],
        preferences={
            "remote_only": True,
            "min_compatibility_score": 60,
            "interview_availability": {
                "timezone": get_settings().user_timezone,
                "working_days": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"],
                "start_hour": 9,
                "end_hour": 17,
                "slot_duration_minutes": 45,
            },
        },
        onboarding_completed=False,
        is_active=True,
    )
    db.add(profile)
    seed_user_automation_rules(db, user.id)
    db.commit()
    db.refresh(user)
    return user


def authenticate_user(db: Session, email: str, password: str) -> User:
    """Authenticate an existing user by email and password."""
    normalized_email = (email or "").strip().lower()
    user = db.query(User).filter(User.email == normalized_email).first()
    if user is None or not verify_password(password, user.password_hash):
        raise AuthenticationError("Invalid email or password.")
    if not user.is_active:
        raise AuthenticationError("User account is inactive.")
    return user
