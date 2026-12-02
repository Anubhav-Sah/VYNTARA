"""Versioned API v1 router with system health and version endpoints."""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel

from app.api.dependencies import Settings, get_settings
from app.core.database import check_database_health
from app.infrastructure.queue.redis_client import check_redis_health
from app.modules.auth.router import auth_router, users_router
from app.modules.chat.router import (
    conversations_router,
    llm_router,
    org_conversations_router,
)
from app.modules.data_sources.router import data_sources_router, org_data_sources_router
from app.modules.datasets.router import datasets_router
from app.modules.documents.router import documents_router
from app.modules.intelligence.router import intelligence_router
from app.modules.investigations.router import analyses_router, org_investigations_router
from app.modules.members.router import members_router
from app.modules.organizations.router import organizations_router
from app.modules.recommendations.router import recommendations_router
from app.modules.reports.router import reports_router

api_router = APIRouter()
api_router.include_router(auth_router)
api_router.include_router(users_router)
api_router.include_router(organizations_router)
api_router.include_router(members_router)
api_router.include_router(org_data_sources_router)
api_router.include_router(data_sources_router)
api_router.include_router(datasets_router)
api_router.include_router(documents_router)
api_router.include_router(intelligence_router)
api_router.include_router(org_investigations_router)
api_router.include_router(analyses_router)
api_router.include_router(recommendations_router)
api_router.include_router(reports_router)
api_router.include_router(org_conversations_router)
api_router.include_router(conversations_router)
api_router.include_router(llm_router)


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

