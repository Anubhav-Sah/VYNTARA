"""Evidence-based Recommendation Engine API routes."""

import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user, get_db
from app.core.exceptions import ForbiddenError
from app.infrastructure.llm import LLMProvider, get_llm_provider
from app.modules.auth.models import User
from app.modules.investigations.service import resolve_analysis_tenant
from app.modules.members.permissions import Permission
from app.modules.recommendations import service
from app.modules.recommendations.schemas import (
    GenerateRecommendationsRequest,
    RecommendationResponse,
    RecommendationUpdateRequest,
)

recommendations_router = APIRouter(tags=["recommendations"])


@recommendations_router.post(
    "/analyses/{analysis_id}/recommendations",
    response_model=list[RecommendationResponse],
    status_code=status.HTTP_201_CREATED,
)
async def create_recommendations_from_analysis(
    analysis_id: uuid.UUID,
    payload: GenerateRecommendationsRequest = GenerateRecommendationsRequest(),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    llm_provider: LLMProvider = Depends(get_llm_provider),
) -> list[RecommendationResponse]:
    """Generate and persist evidence-backed recommendations for a completed investigation."""
    analysis, tenant = resolve_analysis_tenant(db, analysis_id, current_user)
    if Permission.ANALYSES_CREATE not in tenant.permissions:
        raise ForbiddenError(
            "Role lacks permission to generate recommendations",
            code="insufficient_permissions",
        )
    return await service.generate_recommendations_for_analysis(
        db,
        analysis=analysis,
        tenant=tenant,
        regenerate=payload.regenerate,
        llm_provider=llm_provider,
    )


@recommendations_router.get("/recommendations", response_model=list[RecommendationResponse])
def list_org_recommendations(
    organization_id: uuid.UUID | None = Query(default=None),
    analysis_id: uuid.UUID | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[RecommendationResponse]:
    """List recommendations for an organization or user memberships."""
    return service.list_recommendations(
        db,
        current_user=current_user,
        organization_id=organization_id,
        analysis_id=analysis_id,
    )


@recommendations_router.get("/recommendations/{recommendation_id}", response_model=RecommendationResponse)
def get_recommendation(
    recommendation_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RecommendationResponse:
    """Retrieve a single recommendation (RLS-verified)."""
    rec, _ = service.resolve_recommendation_tenant(
        db, recommendation_id, current_user, Permission.DATASETS_VIEW
    )
    return RecommendationResponse.model_validate(rec)


@recommendations_router.patch("/recommendations/{recommendation_id}", response_model=RecommendationResponse)
def patch_recommendation_status(
    recommendation_id: uuid.UUID,
    payload: RecommendationUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RecommendationResponse:
    """Update recommendation implementation status."""
    rec, _ = service.resolve_recommendation_tenant(
        db, recommendation_id, current_user, Permission.ANALYSES_CREATE
    )
    return service.update_recommendation_status(db, rec, payload)
