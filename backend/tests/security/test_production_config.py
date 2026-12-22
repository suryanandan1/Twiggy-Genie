"""Production must refuse to start with insecure configuration."""

import secrets
from typing import Any

import pytest
from pydantic import ValidationError

from app.core.config import DEV_JWT_SECRET, Settings

STRONG_DB_PASSWORD = "Xq7-" + secrets.token_urlsafe(18)


def secure_production_values(**overrides: Any) -> dict[str, Any]:
    values: dict[str, Any] = {
        "app_env": "production",
        "database_url": f"postgresql://twiggy_app:{STRONG_DB_PASSWORD}@db.example.com:5432/twiggy",
        "jwt_secret": secrets.token_urlsafe(48),
        "jwt_algorithm": "HS256",
        "gemini_api_key": "test-key-not-real",
        "gemini_model": "gemini-test-model",
        "frontend_url": "https://twiggy.example.com",
        "mcp_public_url": "https://api.twiggy.example.com/mcp",
        "mcp_internal_url": "http://backend:8000/mcp",
        "cors_origins": ["https://twiggy.example.com"],
    }
    values.update(overrides)
    return values


def build(**overrides: Any) -> Settings:
    return Settings(_env_file=None, **secure_production_values(**overrides))  # type: ignore[call-arg]


def test_secure_production_configuration_is_accepted() -> None:
    settings = build()
    assert settings.is_production
    assert settings.effective_log_format == "json"


def test_development_jwt_secret_is_rejected() -> None:
    with pytest.raises(ValidationError, match="JWT_SECRET is still the development default"):
        build(jwt_secret=DEV_JWT_SECRET)


def test_short_jwt_secret_is_rejected() -> None:
    with pytest.raises(ValidationError, match="at least 32 characters"):
        build(jwt_secret="too-short-secret")


def test_sqlite_is_rejected_in_production() -> None:
    with pytest.raises(ValidationError, match="must be PostgreSQL in production"):
        build(database_url="sqlite:///./prod.db")


@pytest.mark.parametrize("password", ["twiggy", "postgres", "password"])
def test_default_database_passwords_are_rejected(password: str) -> None:
    with pytest.raises(ValidationError, match="default database password"):
        build(database_url=f"postgresql://twiggy:{password}@db.example.com/twiggy")


def test_missing_gemini_credentials_are_rejected() -> None:
    with pytest.raises(ValidationError, match="GEMINI_API_KEY is required"):
        build(gemini_api_key="")
    with pytest.raises(ValidationError, match="GEMINI_MODEL is required"):
        build(gemini_model="")


def test_plain_http_public_urls_are_rejected() -> None:
    with pytest.raises(ValidationError, match="MCP_PUBLIC_URL must use https"):
        build(mcp_public_url="http://api.twiggy.example.com/mcp")
    with pytest.raises(ValidationError, match="CORS_ORIGINS must use https"):
        build(cors_origins=["http://twiggy.example.com", "https://twiggy.example.com"])


def test_frontend_origin_must_be_allowed_by_cors() -> None:
    with pytest.raises(ValidationError, match="must include the FRONTEND_URL origin"):
        build(cors_origins=["https://other.example.com"])


def test_wildcard_cors_is_rejected() -> None:
    with pytest.raises(ValidationError, match="'\\*' is not allowed"):
        build(cors_origins=["*"])


def test_validation_errors_never_print_secret_values() -> None:
    leaked_secret = "short-but-very-recognisable-secret"
    with pytest.raises(ValidationError) as error:
        build(
            jwt_secret=leaked_secret[:20],
            database_url="postgresql://twiggy:twiggy@db.example.com/twiggy",
        )
    message = str(error.value)
    assert leaked_secret[:20] not in message
    assert "twiggy:twiggy" not in message
    assert STRONG_DB_PASSWORD not in message
