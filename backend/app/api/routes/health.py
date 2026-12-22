"""GET /health and GET /ready."""

from fastapi import APIRouter, Response, status

from app.schemas.health import HealthResponse, ReadinessResponse
from app.services.health_service import get_health, get_readiness

router = APIRouter(tags=["health"])


@router.get("/health", summary="Liveness check")
def health() -> HealthResponse:
    """Returns 200 while the process is running. Does not touch the database."""
    return get_health()


@router.get(
    "/ready",
    summary="Readiness check",
    responses={status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ReadinessResponse}},
)
def ready(response: Response) -> ReadinessResponse:
    """Returns 200 when the database is reachable, otherwise 503."""
    readiness = get_readiness()
    if readiness.status != "ready":
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return readiness
