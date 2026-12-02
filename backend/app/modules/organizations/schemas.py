"""Pydantic schemas for organizations."""

from datetime import datetime
import uuid

from pydantic import BaseModel, ConfigDict, Field


class OrganizationCreate(BaseModel):
    """Create organization request payload."""

    name: str = Field(min_length=2, max_length=255)
    slug: str | None = Field(default=None, min_length=2, max_length=100, pattern=r"^[a-z0-9-]+$")


class OrganizationUpdate(BaseModel):
    """Update organization request payload."""

    name: str = Field(min_length=2, max_length=255)


class OrganizationResponse(BaseModel):
    """Organization resource DTO."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    slug: str
    created_at: datetime
    updated_at: datetime


class OrganizationSummaryResponse(OrganizationResponse):
    """Organization DTO enriched with the current user's role and permissions."""

    role: str
    permissions: list[str]
