"""Health (liveness) and readiness checks.

- **Liveness** (``/health``): "is the process running?" It must never touch
  the database, otherwise a short database outage would make the hosting
  platform restart a perfectly healthy app.
- **Readiness** (``/ready``): "can the app serve real requests right now?"
  It checks every dependency the app needs, currently just the database.
"""

from app import __version__
from app.db.session import check_database_connection
from app.schemas.health import CheckStatus, HealthResponse, ReadinessResponse

SERVICE_NAME = "twiggy-genie-backend"


def get_health() -> HealthResponse:
    return HealthResponse(status="ok", service=SERVICE_NAME, version=__version__)


def get_readiness() -> ReadinessResponse:
    checks: dict[str, CheckStatus] = {
        "database": "ok" if check_database_connection() else "unavailable",
    }
    all_ok = all(result == "ok" for result in checks.values())
    return ReadinessResponse(status="ready" if all_ok else "not_ready", checks=checks)
