"""Pydantic schemas for evidence-based recommendations."""

from datetime import datetime
import uuid

from pydantic import BaseModel, ConfigDict, Field

from app.modules.recommendations.models import (
    RecommendationPriority,
    RecommendationStatus,
)


class GenerateRecommendationsRequest(BaseModel):
    """Options for generating recommendations from a verified analysis."""

    regenerate: bool = False


class RecommendationUpdateRequest(BaseModel):
    """Update tracking status of a recommendation."""

    status: RecommendationStatus


class RecommendationResponse(BaseModel):
    """Evidence-backed recommendation DTO."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    analysis_id: uuid.UUID
    problem_identified: str
    recommended_action: str
    rationale: str
    supporting_evidence: list[str]
    expected_benefit: str | None
    priority: RecommendationPriority
    potential_risks: list[str]
    success_measurement: str
    status: RecommendationStatus
    created_at: datetime
    updated_at: datetime
