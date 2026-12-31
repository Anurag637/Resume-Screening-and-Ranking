"""Application settings loaded from environment variables (SaaS v3)."""

from __future__ import annotations

import secrets
import warnings
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent.parent


def normalize_database_url(raw_url: str, fallback_sqlite_path: str) -> str:
    """Normalize provider URLs (Render/Railway postgres://) for SQLAlchemy + psycopg v3."""
    url = (raw_url or "").strip()
    if not url:
        db_file = Path(fallback_sqlite_path).resolve()
        db_file.parent.mkdir(parents=True, exist_ok=True)
        return f"sqlite:///{db_file.as_posix()}"
    if url.startswith("postgres://"):
        return "postgresql+psycopg://" + url[len("postgres://") :]
    if url.startswith("postgresql://") and "+psycopg" not in url:
        return "postgresql+psycopg://" + url[len("postgresql://") :]
    return url


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "TalentRank Pro"
    app_tagline: str = "Explainable, bias-aware SaaS resume screening & ranking"
    app_version: str = "3.0.0"
    app_env: str = "development"
    app_host: str = "127.0.0.1"
    app_port: int = 8000
    app_public_url: str = "http://127.0.0.1:8000"

    # Database (SQLite fallback locally; PostgreSQL in production via DATABASE_URL)
    database_url: str = ""
    database_path: str = str(BASE_DIR / "data" / "rsars.db")
    static_dir: str = str(Path(__file__).resolve().parent.parent / "static")

    # Auth & cookies
    jwt_secret_key: str = ""
    jwt_algorithm: str = "HS256"
    jwt_expire_hours: int = 72
    session_cookie_name: str = "talentrank_session"
    cookie_secure: bool = False

    # Security & Rate limiting
    cors_origins: str = "http://127.0.0.1:8000,http://localhost:8000"
    rate_limit_auth_per_min: int = 20
    rate_limit_screen_per_min: int = 30

    # Upload ceilings (tier quotas apply stricter caps)
    max_upload_mb: int = 10
    max_files_per_run: int = 100
    max_text_chars: int = 250_000
    allowed_extensions: tuple[str, ...] = (".pdf", ".docx", ".txt", ".md")

    # Optional Razorpay billing
    razorpay_key_id: str = ""
    razorpay_key_secret: str = ""
    razorpay_webhook_secret: str = ""
    dev_allow_plan_switch: bool = False

    # Optional Gemini AI briefs
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"

    _ephemeral_secret: str | None = None

    @property
    def is_production(self) -> bool:
        return self.app_env.lower() in ("production", "prod")

    @property
    def effective_database_url(self) -> str:
        return normalize_database_url(self.database_url, self.database_path)

    @property
    def effective_jwt_secret(self) -> str:
        if self.jwt_secret_key and len(self.jwt_secret_key.strip()) >= 16:
            return self.jwt_secret_key.strip()
        if self._ephemeral_secret is None:
            if self.is_production:
                warnings.warn(
                    "JWT_SECRET_KEY is unset or too short in production; generating an ephemeral secret. "
                    "Set JWT_SECRET_KEY in environment variables so sessions survive restarts.",
                    stacklevel=2,
                )
            self._ephemeral_secret = secrets.token_urlsafe(48)
        return self._ephemeral_secret

    @property
    def cors_origin_list(self) -> list[str]:
        origins = [o.strip() for o in self.cors_origins.split(",") if o.strip()]
        return origins or ["http://127.0.0.1:8000", "http://localhost:8000"]

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    @property
    def ai_enabled(self) -> bool:
        return bool(self.gemini_api_key and self.gemini_api_key.strip())

    @property
    def billing_enabled(self) -> bool:
        return bool(self.razorpay_key_id.strip() and self.razorpay_key_secret.strip())


settings = Settings()
