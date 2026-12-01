"""Versioned API v1 router with system health and version endpoints."""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel

from app.api.dependencies import Settings, get_settings
from app.core.database import check_database_health
from app.infrastructure.queue.redis_client import check_redis_health

api_router = APIRouter()


class DependencyStatus(BaseModel):
    """Status of an individual backing service."""

    healthy: bool
    detail: str


class HealthResponse(BaseModel):
    """Structured health-check payload."""

    status: str
    app_name: str
    version: str
    release_line: str
    api_version: str
    environment: str
    timestamp: datetime
    checks: dict[str, DependencyStatus]


class VersionResponse(BaseModel):
    """Platform version metadata payload."""

    app_name: str
    version: str
    release_line: str
    api_version: str


@api_router.get("/health", response_model=HealthResponse, tags=["system"])
def health_check(
    response: Response,
    strict: bool = False,
    settings: Settings = Depends(get_settings),
) -> HealthResponse:
    """Return service and dependency health status.

    When `strict=true`, returns HTTP 503 if any backing dependency is unreachable.
    """
    db_ok, db_detail = check_database_health()
    redis_ok, redis_detail = check_redis_health()

    all_ok = db_ok and redis_ok
    overall_status = "ok" if all_ok else "degraded"

    if strict and not all_ok:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return HealthResponse(
        status=overall_status,
        app_name=settings.app_name,
        version=settings.app_version,
        release_line=settings.release_line,
        api_version="v1",
        environment=settings.app_env,
        timestamp=datetime.now(timezone.utc),
        checks={
            "database": DependencyStatus(healthy=db_ok, detail=db_detail),
            "redis": DependencyStatus(healthy=redis_ok, detail=redis_detail),
        },
    )


@api_router.get("/version", response_model=VersionResponse, tags=["system"])
def get_version(settings: Settings = Depends(get_settings)) -> VersionResponse:
    """Return the active platform release line and milestone version."""
    return VersionResponse(
        app_name=settings.app_name,
        version=settings.app_version,
        release_line=settings.release_line,
        api_version="v1",
    )

