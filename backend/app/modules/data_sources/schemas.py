"""Pydantic schemas for data sources, uploaded assets, and ingestion jobs."""

from datetime import datetime
from typing import Any
import uuid

from pydantic import BaseModel, ConfigDict, Field

from app.modules.data_sources.models import DataSourceStatus, DataSourceType


class DataSourceCreate(BaseModel):
    """Create a new organization data source."""

    name: str = Field(min_length=2, max_length=255)
    source_type: DataSourceType = DataSourceType.FILE_UPLOAD
    description: str | None = Field(default=None, max_length=1000)
    config_json: dict[str, Any] = Field(default_factory=dict)
    sync_interval_minutes: int | None = Field(default=None, ge=5, le=10080)


class IngestionJobResponse(BaseModel):
    """Ingestion job status and data quality report DTO."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    data_source_id: uuid.UUID
    data_asset_id: uuid.UUID
    celery_task_id: str | None
    status: str
    error_message: str | None
    quality_report: dict[str, Any]
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime
    updated_at: datetime


class DataAssetResponse(BaseModel):
    """Uploaded or synced asset metadata DTO (omits private storage keys)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    data_source_id: uuid.UUID
    original_filename: str
    file_type: str
    asset_kind: str
    mime_type: str | None
    file_size_bytes: int
    checksum_sha256: str
    version: int
    metadata_json: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class DataSourceResponse(BaseModel):
    """Data source summary DTO."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    name: str
    source_type: DataSourceType
    status: DataSourceStatus
    description: str | None
    last_synced_at: datetime | None
    sync_interval_minutes: int | None = None
    last_sync_error: str | None = None
    connector_summary: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime
    asset_count: int = 0


class DataSourceDetailResponse(DataSourceResponse):
    """Detailed data source DTO including assets and recent ingestion jobs."""

    assets: list[DataAssetResponse]
    recent_jobs: list[IngestionJobResponse]


class UploadAssetResponse(BaseModel):
    """Response returned immediately after storing an upload and queueing ingestion."""

    asset: DataAssetResponse
    job: IngestionJobResponse
    deduplicated: bool = False
