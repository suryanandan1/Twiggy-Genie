"""Application settings, loaded from environment variables.

How it works
------------
``Settings`` is a Pydantic model whose fields are filled from, in priority
order:

1. real environment variables (for example ``$env:APP_ENV = "test"``);
2. the ``.env.local`` or ``.env`` file in the repository root (local development only);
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
# An HMAC key should be at least as long as the hash it feeds (RFC 7518,
# section 3.2). PyJWT is told to enforce the same rule when it signs/verifies.
JWT_MIN_KEY_BYTES = {"HS256": 32, "HS384": 48, "HS512": 64}

# Database passwords that are too obvious to allow in production.
WEAK_DATABASE_PASSWORDS = frozenset({"", "twiggy", "postgres", "password", "changeme", "admin"})

SUPPORTED_DATABASE_DRIVERS = frozenset({"sqlite", "sqlite+pysqlite", "postgresql+psycopg"})


class AppEnv(StrEnum):
    DEVELOPMENT = "development"
    TEST = "test"
    PRODUCTION = "production"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        # .env.local wins over .env; both are git-ignored.
        env_file=(REPO_ROOT / ".env", REPO_ROOT / ".env.local"),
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
    # Every token names who issued it and who it is for; both are checked.
    jwt_issuer: str = Field(default="twiggy-genie", min_length=1, max_length=100)
    jwt_audience: str = Field(default="twiggy-genie-api", min_length=1, max_length=100)
    access_token_expire_minutes: int = Field(default=60, ge=5, le=60 * 24 * 7)
    # Tokens from POST /api/eval/token live longer, so an evaluation run that
    # takes a while does not fail half-way (D-033).
    eval_token_expire_minutes: int = Field(default=60 * 24, ge=5, le=60 * 24 * 7)

    # --- Abuse protection (per client IP, per server process; D-032) -------
    login_attempts_per_minute: int = Field(default=20, ge=1, le=10_000)
    # Failed logins for one email from one IP, per 15 minutes.
    login_failures_per_account: int = Field(default=5, ge=1, le=1_000)
    registrations_per_hour: int = Field(default=20, ge=1, le=100_000)
    # Generous on purpose: an official evaluation run needs about 40 tokens.
    eval_tokens_per_minute: int = Field(default=120, ge=1, le=100_000)

    # --- Delivery ETA simulation (D-039) -----------------------------------
    # Average speed of a delivery rider measured along the STRAIGHT line
    # (Haversine) between restaurant and customer. Roads are longer than the
    # straight line, so this is lower than a rider's road speed: 20 km/h
    # straight-line is about 26-28 km/h on roads that are 1.3-1.4x longer.
    delivery_speed_kmh: float = Field(default=20.0, ge=5.0, le=60.0)
    # A kitchen cooks up to this many portions of ONE dish at the same time;
    # more portions need another round of the dish's prep_minutes.
    eta_portions_per_batch: int = Field(default=4, ge=1, le=50)
    # True: a restaurant outside its opening hours (Asia/Kolkata) is closed,
    # like one with is_open=false. False: hours are only reported (D-040).
    enforce_opening_hours: bool = True

    # --- Cart prices: taxes and delivery fee (D-044) -----------------------
    # The dataset has no fees, so this documented policy is used. Integer
    # paise / basis points only: 500 basis points = 5% GST on the food.
    tax_rate_basis_points: int = Field(default=500, ge=0, le=10_000)
    delivery_fee_base_paise: int = Field(default=2_500, ge=0, le=100_000)  # Rs 25
    delivery_fee_included_km: float = Field(default=3.0, ge=0, le=50)
    delivery_fee_per_km_paise: int = Field(default=700, ge=0, le=100_000)  # Rs 7 per started km

    # --- Cart writes (D-046) -------------------------------------------------
    # How long a replayed Idempotency-Key returns the stored response.
    idempotency_ttl_hours: int = Field(default=24, ge=1, le=168)

    # --- LLM (server-side only; never sent to the browser) -----------------
    # The agent uses Groq (D-062). The model must support tool calling.
    groq_api_key: SecretStr = SecretStr("")
    groq_model: str = "qwen/qwen3.8-27b"

    # --- The ordering agent (Phase 8, D-059) --------------------------------
    # Model calls per user message; the last one may not call tools.
    agent_max_steps: int = Field(default=8, ge=2, le=20)
    agent_llm_timeout_seconds: int = Field(default=45, ge=5, le=300)
    agent_tool_timeout_seconds: int = Field(default=15, ge=1, le=60)
    # Everything the model may do for one user message, together.
    agent_turn_timeout_seconds: int = Field(default=120, ge=10, le=600)
    # Per user, because every message costs tokens.
    agent_messages_per_minute: int = Field(default=20, ge=1, le=10_000)

    # --- URLs --------------------------------------------------------------
    frontend_url: str = "http://localhost:5173"
    mcp_public_url: str = "http://localhost:8000/mcp"
    mcp_internal_url: str = "http://localhost:8000/mcp"

    # --- Ordering safety ---------------------------------------------------
    confirmation_ttl_seconds: int = Field(default=300, ge=30, le=3600)
    # How long an explicit "spend up to X on this order" authorization lasts
    # (PUT /api/cart/budget-authorization, D-053).
    budget_authorization_ttl_seconds: int = Field(default=1800, ge=60, le=86400)

    # --- CORS --------------------------------------------------------------
    # Comma-separated list in the environment, e.g.
    #   CORS_ORIGINS=http://localhost:5173,https://twiggy.example.com
    # NoDecode stops pydantic-settings from expecting JSON here.
    cors_origins: Annotated[list[str], NoDecode] = ["http://localhost:5173"]

    # ------------------------------------------------------------------------
    # Field validators: run for every environment.
    # ------------------------------------------------------------------------

    @field_validator("log_format", mode="before")
    @classmethod
    def _empty_log_format_means_unset(cls, value: object) -> object:
        # .env.example ships "LOG_FORMAT=" (documented: leave empty for the
        # automatic choice). Without this, copying it to .env, as the README
        # says, made the backend refuse to start: "" is neither text nor json.
        if isinstance(value, str) and not value.strip():
            return None
        return value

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

    @model_validator(mode="after")
    def _check_jwt_key_length(self) -> "Settings":
        # Production has its own, stricter message (below).
        if self.app_env is AppEnv.PRODUCTION:
            return self
        needed = JWT_MIN_KEY_BYTES[self.jwt_algorithm]
        if len(self.jwt_secret.get_secret_value().encode("utf-8")) < needed:
            raise ValueError(
                f"JWT_SECRET must be at least {needed} bytes long for {self.jwt_algorithm}"
            )
        return self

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
        minimum = max(MIN_SECRET_LENGTH, JWT_MIN_KEY_BYTES[self.jwt_algorithm])
        if secret == DEV_JWT_SECRET:
            problems.append("JWT_SECRET is still the development default")
        elif len(secret.encode("utf-8")) < minimum:
            problems.append(f"JWT_SECRET must be at least {minimum} characters")

        db_url = make_url(self.database_url.get_secret_value())
        if db_url.get_backend_name() != "postgresql":
            problems.append(
                "DATABASE_URL must be PostgreSQL in production "
                "(SQLite is for local development only)"
            )
        elif (db_url.password or "") in WEAK_DATABASE_PASSWORDS:
            problems.append("DATABASE_URL uses a missing or default database password")

        if not self.groq_api_key.get_secret_value():
            problems.append("GROQ_API_KEY is required")
        if not self.groq_model:
            problems.append("GROQ_MODEL is required")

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
