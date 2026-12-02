"""Pydantic schemas for direct intelligence queries."""

from typing import Any
import uuid

from pydantic import BaseModel, Field

from app.modules.intelligence.classifier import QueryIntent


class IntelligenceQueryRequest(BaseModel):
    """Natural-language query payload targeting an organization's centralized data."""

    query: str = Field(min_length=2, max_length=4000)
    dataset_ids: list[uuid.UUID] | None = None
    include_documents: bool = True


class IntelligenceQueryResponse(BaseModel):
    """Grounded analytical and/or document-backed intelligence response."""

    intent: QueryIntent
    answer: str
    analytics: dict[str, Any] | None = None
    citations: list[dict[str, Any]] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
