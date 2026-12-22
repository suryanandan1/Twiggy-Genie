"""Application settings, loaded from environment variables.

How it works
------------
``Settings`` is a Pydantic model whose fields are filled from, in priority
order:

1. real environment variables (for example ``$env:APP_ENV = "test"``);
2. the ``.env`` file in the repository root (local development only);
3. the defaults written below.

The defaults are safe for **local development only**. When
``APP_ENV=production`` the ``_reject_insecure_production_config`` check runs and
the app refuses to start if a secret is missing, weak or still set to a
development default. Failing at startup is deliberate: a crash on deploy is
much better than a live site signing tokens with a publicly known secret.
"""

from enum import StrEnum
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

BACKEND_DIR = Path(__file__).resolve().parents[2]
REPO_ROOT = BACKEND_DIR.parent

# Development-only fallback. Production refuses to start with this value.
DEV_JWT_SECRET = "dev-only-insecure-jwt-secret-do-not-use-in-production"  # noqa: S105
MIN_SECRET_LENGTH = 32

# Only HMAC algorithms that use a shared secret. "none" is never accepted,
# because it would let anyone forge a token without knowing the secret.
ALLOWED_JWT_ALGORITHMS = frozenset({"HS256", "HS384", "HS512"})

# Database passwords that are too obvious to allow in production.
WEAK_DATABASE_PASSWORDS = frozenset({"", "twiggy", "postgres", "password", "changeme", "admin"})

SUPPORTED_DATABASE_DRIVERS = frozenset({"sqlite", "sqlite+pysqlite", "postgresql+psycopg"})


class AppEnv(StrEnum):
    DEVELOPMENT = "development"
    TEST = "test"
    PRODUCTION = "production"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=REPO_ROOT / ".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
        # Never print raw input values in validation errors: they may contain
        # secrets such as JWT_SECRET or a database password.
        hide_input_in_errors=True,
    )

    # --- General -----------------------------------------------------------
    app_env: AppEnv = AppEnv.DEVELOPMENT
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    # "text" is easy to read in a terminal; "json" is for log collectors.
    # When unset: json in production, text everywhere else.
    log_format: Literal["text", "json"] | None = None

    # --- Database ----------------------------------------------------------
    # SecretStr hides the value (it may contain a password) when printed.
    database_url: SecretStr = SecretStr("sqlite:///./twiggy_dev.db")

    # --- Authentication ----------------------------------------------------
    jwt_secret: SecretStr = SecretStr(DEV_JWT_SECRET)
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = Field(default=60, ge=5, le=60 * 24 * 7)

    # --- LLM (server-side only; never sent to the browser) -----------------
    gemini_api_key: SecretStr = SecretStr("")
    gemini_model: str = ""

    # --- URLs --------------------------------------------------------------
    frontend_url: str = "http://localhost:5173"
    mcp_public_url: str = "http://localhost:8000/mcp"
    mcp_internal_url: str = "http://localhost:8000/mcp"

    # --- Ordering safety ---------------------------------------------------
    confirmation_ttl_seconds: int = Field(default=300, ge=30, le=3600)

    # --- CORS --------------------------------------------------------------
    # Comma-separated list in the environment, e.g.
    #   CORS_ORIGINS=http://localhost:5173,https://twiggy.example.com
    # NoDecode stops pydantic-settings from expecting JSON here.
    cors_origins: Annotated[list[str], NoDecode] = ["http://localhost:5173"]

    # ------------------------------------------------------------------------
    # Field validators: run for every environment.
    # ------------------------------------------------------------------------

    @field_validator("database_url", mode="before")
    @classmethod
    def _normalize_database_url(cls, value: object) -> str:
        raw = value.get_secret_value() if isinstance(value, SecretStr) else str(value)
        return normalize_database_url(raw)

    @field_validator("jwt_algorithm")
    @classmethod
    def _check_jwt_algorithm(cls, value: str) -> str:
        if value not in ALLOWED_JWT_ALGORITHMS:
            allowed = ", ".join(sorted(ALLOWED_JWT_ALGORITHMS))
            raise ValueError(f"JWT_ALGORITHM must be one of: {allowed}")
        return value

    @field_validator("frontend_url", "mcp_public_url", "mcp_internal_url")
    @classmethod
    def _check_http_url(cls, value: str) -> str:
        parts = urlsplit(value)
        if parts.scheme not in {"http", "https"} or not parts.netloc:
            raise ValueError("must be an absolute http:// or https:// URL")
        return value.rstrip("/")

    @field_validator("mcp_public_url", "mcp_internal_url")
    @classmethod
    def _check_mcp_path(cls, value: str) -> str:
        # The challenge requires the MCP endpoint at exactly /mcp.
        if urlsplit(value).path != "/mcp":
            raise ValueError("must point at the /mcp path, e.g. https://example.com/mcp")
        return value

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_cors_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

    @field_validator("cors_origins")
    @classmethod
    def _check_cors_origins(cls, origins: list[str]) -> list[str]:
        for origin in origins:
            if origin == "*":
                raise ValueError("CORS_ORIGINS must list explicit origins; '*' is not allowed")
            parts = urlsplit(origin)
            if (
                parts.scheme not in {"http", "https"}
                or not parts.netloc
                or parts.path
                or parts.query
                or parts.fragment
            ):
                raise ValueError(
                    f"invalid CORS origin {origin!r}: use scheme://host[:port] "
                    "with no path or trailing slash"
                )
        return origins

    # ------------------------------------------------------------------------
    # Production safety check.
    # ------------------------------------------------------------------------

    @model_validator(mode="after")
    def _reject_insecure_production_config(self) -> "Settings":
        if self.app_env is not AppEnv.PRODUCTION:
            return self

        problems: list[str] = []

        secret = self.jwt_secret.get_secret_value()
        if secret == DEV_JWT_SECRET:
            problems.append("JWT_SECRET is still the development default")
        elif len(secret) < MIN_SECRET_LENGTH:
            problems.append(f"JWT_SECRET must be at least {MIN_SECRET_LENGTH} characters")

        db_url = make_url(self.database_url.get_secret_value())
        if db_url.get_backend_name() != "postgresql":
            problems.append(
                "DATABASE_URL must be PostgreSQL in production "
                "(SQLite is for local development only)"
            )
        elif (db_url.password or "") in WEAK_DATABASE_PASSWORDS:
            problems.append("DATABASE_URL uses a missing or default database password")

        if not self.gemini_api_key.get_secret_value():
            problems.append("GEMINI_API_KEY is required")
        if not self.gemini_model:
            problems.append("GEMINI_MODEL is required")

        if not self.cors_origins:
            problems.append("CORS_ORIGINS must list at least one origin")
        for name, url in (
            ("FRONTEND_URL", self.frontend_url),
            ("MCP_PUBLIC_URL", self.mcp_public_url),
            *(("CORS_ORIGINS", origin) for origin in self.cors_origins),
        ):
            if not url.startswith("https://"):
                problems.append(f"{name} must use https:// in production ({url})")

        frontend_origin = _origin_of(self.frontend_url)
        if frontend_origin not in self.cors_origins:
            problems.append(f"CORS_ORIGINS must include the FRONTEND_URL origin {frontend_origin}")

        if problems:
            raise ValueError("Insecure production configuration: " + "; ".join(problems))
        return self

    # ------------------------------------------------------------------------
    # Convenience properties.
    # ------------------------------------------------------------------------

    @property
    def is_production(self) -> bool:
        return self.app_env is AppEnv.PRODUCTION

    @property
    def effective_log_format(self) -> Literal["text", "json"]:
        if self.log_format is not None:
            return self.log_format
        return "json" if self.is_production else "text"

    @property
    def safe_database_description(self) -> str:
        """Database URL with the password masked, safe to log."""
        raw_url = self.database_url.get_secret_value()
        url = make_url(raw_url)
        if url.get_backend_name() == "sqlite":
            return raw_url  # a file path; there is no password to hide
        return url.render_as_string(hide_password=True)


def normalize_database_url(raw_url: str) -> str:
    """Return a database URL in the exact form SQLAlchemy should use.

    - ``postgres://`` and ``postgresql://`` (as given by most hosting
      providers) become ``postgresql+psycopg://``, because psycopg 3 is the
      PostgreSQL driver this project installs.
    - A relative SQLite path such as ``sqlite:///./twiggy_dev.db`` is resolved
      against the ``backend/`` folder, so the same file is used no matter which
      folder a command is started from.
    """
    url_text = raw_url.strip()
    if url_text.startswith("postgres://"):
        url_text = "postgresql://" + url_text.removeprefix("postgres://")

    try:
        url = make_url(url_text)
    except ArgumentError as exc:
        raise ValueError("DATABASE_URL is not a valid database URL") from exc

    if url.drivername == "postgresql":
        url = url.set(drivername="postgresql+psycopg")

    if url.drivername not in SUPPORTED_DATABASE_DRIVERS:
        supported = ", ".join(sorted(SUPPORTED_DATABASE_DRIVERS))
        raise ValueError(f"DATABASE_URL driver must be one of: {supported}")

    if url.get_backend_name() == "sqlite":
        database = url.database or ""
        if not database or database == ":memory:":
            return url_text
        if not Path(database).is_absolute():
            database = (BACKEND_DIR / database).resolve().as_posix()
        # Built by hand: render_as_string() would percent-encode the ":" of a
        # Windows drive letter (E:/ becomes E%3A/), which is hard to read.
        return f"{url.drivername}:///{database}"

    return url.render_as_string(hide_password=False)


def _origin_of(url: str) -> str:
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}"


@lru_cache
def get_settings() -> Settings:
    """Load settings once and reuse them (call ``get_settings.cache_clear()``
    in tests that change environment variables)."""
    return Settings()
