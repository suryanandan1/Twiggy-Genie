"""Settings parsing and validation that apply in every environment."""

import pytest
from pydantic import ValidationError

from app.core.config import BACKEND_DIR, DEV_JWT_SECRET, Settings, normalize_database_url

SETTINGS_ENV_VARS = [
    "APP_ENV",
    "DATABASE_URL",
    "JWT_SECRET",
    "JWT_ALGORITHM",
    "ACCESS_TOKEN_EXPIRE_MINUTES",
    "GROQ_API_KEY",
    "GROQ_MODEL",
    "FRONTEND_URL",
    "MCP_PUBLIC_URL",
    "MCP_INTERNAL_URL",
    "CONFIRMATION_TTL_SECONDS",
    "CORS_ORIGINS",
    "LOG_LEVEL",
    "LOG_FORMAT",
]


@pytest.fixture
def clean_env(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    """Remove every settings variable so only code defaults apply."""
    for name in SETTINGS_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


def test_development_defaults_load_without_any_configuration(clean_env: pytest.MonkeyPatch) -> None:
    settings = Settings(_env_file=None)  # type: ignore[call-arg]

    assert settings.app_env == "development"
    assert settings.jwt_secret.get_secret_value() == DEV_JWT_SECRET
    assert settings.jwt_algorithm == "HS256"
    assert settings.cors_origins == ["http://localhost:5173"]
    assert settings.mcp_public_url == "http://localhost:8000/mcp"
    assert settings.confirmation_ttl_seconds == 300
    assert settings.effective_log_format == "text"
    # The default SQLite file is resolved inside the backend folder.
    expected = (BACKEND_DIR / "twiggy_dev.db").resolve().as_posix()
    assert settings.database_url.get_secret_value() == f"sqlite:///{expected}"


def test_cors_origins_are_read_from_a_comma_separated_env_var(
    clean_env: pytest.MonkeyPatch,
) -> None:
    clean_env.setenv("CORS_ORIGINS", "http://localhost:5173, https://twiggy.example.com")
    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    assert settings.cors_origins == ["http://localhost:5173", "https://twiggy.example.com"]


@pytest.mark.parametrize(
    "bad_origin",
    ["*", "https://twiggy.example.com/", "https://twiggy.example.com/app", "twiggy.example.com"],
)
def test_invalid_cors_origins_are_rejected(bad_origin: str) -> None:
    with pytest.raises(ValidationError, match="CORS"):
        Settings(_env_file=None, cors_origins=[bad_origin])  # type: ignore[call-arg]


@pytest.mark.parametrize("algorithm", ["none", "RS256", "hs256", ""])
def test_unsupported_jwt_algorithms_are_rejected(algorithm: str) -> None:
    with pytest.raises(ValidationError, match="JWT_ALGORITHM"):
        Settings(_env_file=None, jwt_algorithm=algorithm)  # type: ignore[call-arg]


def test_mcp_url_must_point_at_the_mcp_path() -> None:
    with pytest.raises(ValidationError, match="/mcp"):
        Settings(_env_file=None, mcp_public_url="https://api.example.com/tools")  # type: ignore[call-arg]


def test_mcp_url_trailing_slash_is_normalised() -> None:
    settings = Settings(_env_file=None, mcp_public_url="https://api.example.com/mcp/")  # type: ignore[call-arg]
    assert settings.mcp_public_url == "https://api.example.com/mcp"


def test_confirmation_ttl_has_safe_bounds() -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, confirmation_ttl_seconds=5)  # type: ignore[call-arg]
    with pytest.raises(ValidationError):
        Settings(_env_file=None, confirmation_ttl_seconds=86_400)  # type: ignore[call-arg]


def test_safe_database_description_hides_the_password() -> None:
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        database_url="postgresql://app:VerySecretPw@db.example.com:5432/twiggy",
    )
    description = settings.safe_database_description
    assert "VerySecretPw" not in description
    assert "db.example.com" in description


class TestNormalizeDatabaseUrl:
    def test_postgres_scheme_from_hosting_providers_uses_psycopg(self) -> None:
        assert (
            normalize_database_url("postgres://u:p@host:5432/db")
            == "postgresql+psycopg://u:p@host:5432/db"
        )

    def test_plain_postgresql_scheme_uses_psycopg(self) -> None:
        assert (
            normalize_database_url("postgresql://u:p@host/db") == "postgresql+psycopg://u:p@host/db"
        )

    def test_relative_sqlite_path_is_resolved_inside_backend_folder(self) -> None:
        expected = (BACKEND_DIR / "local.db").resolve().as_posix()
        assert normalize_database_url("sqlite:///./local.db") == f"sqlite:///{expected}"

    def test_unsupported_driver_is_rejected(self) -> None:
        with pytest.raises(ValueError, match="driver"):
            normalize_database_url("mysql://u:p@host/db")

    def test_garbage_is_rejected(self) -> None:
        with pytest.raises(ValueError, match="not a valid database URL"):
            normalize_database_url("not a url")


# --- .env.example stays in step with Settings (Phase 6A) --------------------------

ENV_EXAMPLE = BACKEND_DIR.parent / ".env.example"
# Variables in .env.example that are for docker-compose's PostgreSQL, not the app.
COMPOSE_ONLY_VARS = {"POSTGRES_USER", "POSTGRES_PASSWORD", "POSTGRES_DB"}


def _documented_vars() -> set[str]:
    import re

    text = ENV_EXAMPLE.read_text(encoding="utf-8")
    return set(re.findall(r"^#?\s*([A-Z][A-Z0-9_]+)=", text, flags=re.MULTILINE))


def test_env_example_documents_every_setting() -> None:
    """Regression: the five cart settings (tax, delivery fee, idempotency TTL)
    were missing. A new setting must be documented where people look."""
    settings_vars = {name.upper() for name in Settings.model_fields}
    assert settings_vars - _documented_vars() == set()
    assert _documented_vars() - settings_vars == COMPOSE_ONLY_VARS


def test_env_example_loads_and_matches_the_code_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    """Regression: "LOG_FORMAT=" in .env.example made the backend refuse to
    start after "Copy-Item .env.example .env" (README step 1)."""
    for name in Settings.model_fields:
        monkeypatch.delenv(name.upper(), raising=False)
    from_example = Settings(_env_file=ENV_EXAMPLE)  # type: ignore[call-arg]
    defaults = Settings(_env_file=None)  # type: ignore[call-arg]
    assert from_example.log_format is None
    assert from_example.effective_log_format == "text"
    differing = {
        name
        for name in Settings.model_fields
        if getattr(from_example, name) != getattr(defaults, name)
    }
    assert differing == {"cors_origins"}  # the example adds the Docker frontend (port 8080)


@pytest.mark.parametrize(("raw", "expected"), [("", None), ("  ", None), ("json", "json")])
def test_empty_log_format_means_automatic(raw: str, expected: str | None) -> None:
    assert Settings(_env_file=None, log_format=raw).log_format == expected  # type: ignore[call-arg]


def test_invalid_log_format_is_still_refused() -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, log_format="xml")  # type: ignore[call-arg]
