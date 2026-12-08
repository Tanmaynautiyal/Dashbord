import secrets
from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import EmailStr, Field, SecretStr, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import ArgumentError


class Settings(BaseSettings):
    app_env: Literal["development", "production"] = "development"
    render: bool = False
    render_trust_edge_ip: bool = False
    vercel_env: str = ""
    database_url: SecretStr | None = None
    jwt_secret_key: SecretStr | None = None
    access_token_expire_minutes: int = Field(default=30, ge=5, le=60)
    cors_allowed_origins: str | None = None
    resend_api_key: SecretStr | None = None
    email_from: EmailStr | None = None

    ai_api_key: SecretStr | None = None
    ai_api_base_url: str = "https://api.openai.com/v1"
    ai_model: str = "gpt-3.5-turbo"

    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[2] / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        hide_input_in_errors=True,
        env_ignore_empty=True,
    )

    @property
    def production(self) -> bool:
        return self.app_env == "production" or self.render or self.vercel_env == "production"

    @property
    def allowed_origins(self) -> list[str]:
        if self.cors_allowed_origins is None and not self.production:
            return ["http://localhost:3000", "http://127.0.0.1:3000"]
        origins = [origin.strip() for origin in (self.cors_allowed_origins or "").split(",")]
        for origin in origins:
            try:
                parsed = urlsplit(origin)
                parsed.port  # Validates the port if one was supplied.
                valid = (
                    parsed.scheme in ({"https"} if self.production else {"https", "http"})
                    and bool(parsed.hostname)
                    and parsed.netloc == origin.split("://", 1)[-1]
                    and not parsed.username and parsed.password is None
                    and not any(char in origin for char in "*@?#")
                    and not any(char.isspace() for char in origin)
                )
            except ValueError:
                valid = False
            if not valid:
                raise ValueError("CORS_ALLOWED_ORIGINS must contain explicit origins without paths or wildcards.")
        return list(dict.fromkeys(origins))

    def sqlalchemy_url(self) -> URL:
        raw = self.database_url.get_secret_value() if self.database_url else "sqlite:////tmp/dashboard.db"
        try:
            url = make_url(raw)
        except (ArgumentError, ValueError):
            raise ValueError("DATABASE_URL is invalid.") from None
        if url.drivername in {"postgres", "postgresql", "postgresql+psycopg"}:
            url = url.set(drivername="postgresql+psycopg")
            if self.production:
                if not all((url.host, url.username, url.password, url.database)):
                    raise ValueError("DATABASE_URL must include a PostgreSQL host, user, password and database.")
                if url.query.get("sslmode", "verify-full") != "verify-full":
                    raise ValueError("DATABASE_URL must use sslmode=verify-full in production.")
                url = url.update_query_dict({"sslmode": "verify-full"})
                if "sslrootcert" not in url.query:
                    url = url.update_query_dict({"sslrootcert": "system"})
            return url
        if not self.production and url.drivername in {"sqlite", "sqlite+pysqlite"}:
            return url
        raise ValueError("DATABASE_URL must use PostgreSQL (SQLite is supported in development).")

    def validate_runtime(self) -> None:
        if self.production:
            required = ("database_url", "jwt_secret_key", "cors_allowed_origins", "resend_api_key", "email_from")
            missing = [name.upper() for name in required if not getattr(self, name)]
            if missing:
                raise ValueError("Missing production environment variables: " + ", ".join(missing))
        if self.jwt_secret_key:
            key = self.jwt_secret_key.get_secret_value()
            if len(key.encode()) < 32 or len(set(key)) < 12 or key.startswith("replace-"):
                raise ValueError("JWT_SECRET_KEY must be a randomly generated secret of at least 32 bytes.")
        if self.resend_api_key:
            key = self.resend_api_key.get_secret_value()
            if not key.startswith("re_") or len(key) < 12 or any(char.isspace() for char in key):
                raise ValueError("RESEND_API_KEY must contain a valid Resend sending key.")
        if self.production and self.ai_api_key:
            try:
                ai_url = urlsplit(self.ai_api_base_url)
                secure = ai_url.scheme == "https" and ai_url.hostname and not any(
                    (ai_url.username, ai_url.password, ai_url.query, ai_url.fragment)
                )
            except ValueError:
                secure = False
            if not secure:
                raise ValueError("AI_API_BASE_URL must be an HTTPS endpoint in production.")
        self.sqlalchemy_url()
        _ = self.allowed_origins


@lru_cache
def get_settings() -> Settings:
    try:
        settings = Settings()
    except ValidationError as exc:
        fields = ", ".join(str(error["loc"][0]).upper() for error in exc.errors())
        raise RuntimeError(f"Invalid environment configuration: {fields}") from None
    try:
        settings.validate_runtime()
    except ValueError as exc:
        raise RuntimeError(str(exc)) from None
    if settings.jwt_secret_key is None:
        settings.jwt_secret_key = SecretStr(secrets.token_urlsafe(48))
    return settings
