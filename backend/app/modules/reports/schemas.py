"""Pydantic schemas for generated enterprise intelligence reports."""

from datetime import datetime
from typing import Any
import uuid

from pydantic import BaseModel, ConfigDict, Field


class ReportCreateRequest(BaseModel):
    """Create a structured intelligence report for an organization."""

    organization_id: uuid.UUID
    analysis_id: uuid.UUID | None = None
    title: str | None = Field(default=None, min_length=3, max_length=255)
    report_type: str = Field(default="investigation_report", pattern=r"^(investigation_report|executive_summary)$")


class ReportResponse(BaseModel):
    """Generated report DTO."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    analysis_id: uuid.UUID | None
    title: str
    report_type: str
    content_markdown: str
    summary_json: dict[str, Any]
    created_at: datetime
    updated_at: datetime
