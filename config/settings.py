"""Application settings and environment configuration using Pydantic."""

from functools import lru_cache
import os
from pathlib import Path
from typing import List

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """Centralized CareerPilot AI configuration loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Application
    app_name: str = "CareerPilot AI"
    app_env: str = "development"
    debug: bool = True
    host: str = "127.0.0.1"
    port: int = 8000
    frontend_url: str = "http://localhost:3000"
    cors_origins: str = ""
    cors_origin_regex: str = r"^https://career-pilot[a-z0-9-]*\.vercel\.app$"
    log_level: str = "INFO"
    log_file: str = "logs/careerpilot.log"

    # Authentication & Token Encryption
    auth_secret_key: str = "dev-only-change-in-production-careerpilot-secret"
    auth_token_expire_minutes: int = 1440
    supabase_jwt_secret: str = ""
    admin_emails: str = ""
    enforce_production_secret: bool = True

    # Rate Limiting (in-memory single-instance; use Redis store when scaling horizontally)
    rate_limit_enabled: bool = True
    auth_rate_limit_per_minute: int = 20
    ai_rate_limit_per_minute: int = 30

    # Database
    database_url: str = Field(
        default="sqlite:///./careerpilot.db",
        description="SQLAlchemy database URI (PostgreSQL recommended for production).",
    )
    db_pool_size: int = 5
    db_max_overflow: int = 10
    db_pool_recycle: int = 1800

    # Local & Cloud AI (Ollama via HTTPX)
    ollama_enabled: bool = True
    ollama_local_only: bool = True
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5"
    ollama_fallback_model: str = "llama3.2"
    ollama_temperature: float = 0.3
    ollama_num_predict: int = 512
    ollama_timeout_seconds: float = 60.0
    ollama_cloud_enabled: bool = False
    ollama_cloud_url: str = "https://ollama.com/api"
    ollama_cloud_model: str = "deepseek-v4.1-flash"
    ollama_api_key: str = ""
    ollama_prefer_cloud: bool = False

    # CV Management & Portfolio Intelligence
    cv_storage_dir: str = str(BASE_DIR / "uploads" / "cvs")
    cv_max_upload_bytes: int = 10 * 1024 * 1024
    github_username: str = "kinzaw133-cmyk"
    github_token: str = ""
    portfolio_url: str = "https://kinzanoor-portfoli.vercel.app/"

    # Google Workspace (Gmail & Google Calendar)
    user_email: str = "kinzaw133@gmail.com"
    google_client_secrets_file: str = "credentials/google_credentials.json"
    google_token_file: str = "credentials/google_token.json"
    google_oauth_redirect_uri: str = "http://127.0.0.1:8000/api/oauth/google/callback"
    gmail_enabled: bool = False
    google_calendar_enabled: bool = False
    google_calendar_id: str = "primary"
    user_timezone: str = "Asia/Karachi"

    # Email Intelligence & Controlled Automation
    email_ignore_promotions: bool = True
    email_auto_send_routine: bool = False
    email_max_fetch_results: int = 20

    # Job Discovery & Playwright
    playwright_headless: bool = True
    playwright_respect_robots: bool = True
    job_scraper_user_agent: str = (
        "CareerPilotAI/1.0 (+https://localhost; personal-job-assistant)"
    )
    default_discovery_sources: str = "sample,remotive,arbeitnow"

    # Automation & Scheduler
    scheduler_enabled: bool = False
    job_discovery_interval_minutes: int = 360
    email_check_interval_minutes: int = 30
    followup_check_interval_minutes: int = 720
    followup_after_days: int = 5

    # Safety & Governance
    require_application_approval: bool = True
    require_message_approval: bool = True
    auto_apply_max_per_day: int = 0
    strict_no_fabrication: bool = True

    # Profile Defaults
    default_profile_path: str = str(BASE_DIR / "config" / "sample_profile.json")
    sample_jobs_path: str = str(BASE_DIR / "config" / "sample_jobs.json")

    @field_validator("database_url")
    @classmethod
    def normalize_database_url(cls, v: str) -> str:
        url = (v or "").strip()
        if url.startswith("postgres://"):
            return "postgresql+psycopg://" + url[len("postgres://") :]
        if url.startswith("postgresql://"):
            return "postgresql+psycopg://" + url[len("postgresql://") :]
        return url

    @field_validator("ollama_temperature")
    @classmethod
    def validate_temperature(cls, v: float) -> float:
        if not 0.0 <= v <= 1.0:
            raise ValueError("ollama_temperature must be between 0.0 and 1.0")
        return v

    @property
    def discovery_sources_list(self) -> List[str]:
        return [
            s.strip().lower()
            for s in self.default_discovery_sources.split(",")
            if s.strip()
        ]

    @property
    def cors_allowed_origins(self) -> List[str]:
        base = set()
        if not self.is_production:
            base.update(
                {
                    "http://localhost:8000",
                    "http://127.0.0.1:8000",
                    "http://localhost:3000",
                    "http://127.0.0.1:3000",
                }
            )
        for raw in (self.frontend_url, self.cors_origins):
            for item in str(raw or "").split(","):
                cleaned = item.strip().rstrip("/")
                if cleaned:
                    base.add(cleaned)
        return sorted(base)

    @property
    def is_postgres(self) -> bool:
        return self.database_url.startswith("postgresql")

    @property
    def is_production(self) -> bool:
        return self.app_env.strip().lower() == "production"

    @property
    def admin_email_set(self) -> set[str]:
        return {
            item.strip().lower()
            for item in str(self.admin_emails or "").split(",")
            if item.strip()
        }

    def validate_production_security(self) -> None:
        """Fail closed in production if default/weak JWT secret is still configured."""
        is_default = self.auth_secret_key == "dev-only-change-in-production-careerpilot-secret"
        too_short = len(self.auth_secret_key.strip()) < 32
        if self.is_production and self.enforce_production_secret:
            if is_default or too_short:
                raise RuntimeError(
                    "Insecure AUTH_SECRET_KEY configured for production. "
                    "Set a random AUTH_SECRET_KEY of at least 32 characters."
                )

    @property
    def ollama_models_dir(self) -> str:
        return os.environ.get("OLLAMA_MODELS", "").strip()

    @property
    def ollama_cloud_configured(self) -> bool:
        if self.ollama_local_only:
            return False
        return bool(
            self.ollama_cloud_enabled
            and self.ollama_cloud_url.strip()
            and self.ollama_cloud_model.strip()
            and self.ollama_api_key.strip()
        )

    @property
    def ollama_configured(self) -> bool:
        return bool(
            (
                self.ollama_enabled
                and self.ollama_base_url.strip()
                and self.ollama_model.strip()
            )
            or self.ollama_cloud_configured
        )


@lru_cache
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()
