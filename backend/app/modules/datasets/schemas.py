"""Pydantic schemas for structured dataset metadata, schemas, and previews."""

from datetime import datetime
from typing import Any
import uuid

from pydantic import BaseModel, ConfigDict, Field


class DatasetColumnSchema(BaseModel):
    """Schema metadata for a single dataset column."""

    name: str
    data_type: str
    nullable: bool
    null_count: int
    sample_values: list[Any]


class DatasetResponse(BaseModel):
    """Structured dataset metadata DTO."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    data_source_id: uuid.UUID
    data_asset_id: uuid.UUID
    name: str
    table_name: str
    version: int
    row_count: int
    column_count: int
    quality_report: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class DatasetSchemaResponse(DatasetResponse):
    """Dataset metadata including detailed column schema."""

    columns: list[DatasetColumnSchema] = Field(validation_alias="schema_json")


class DatasetPreviewResponse(BaseModel):
    """Paginated tabular preview read safely from private Parquet storage."""

    dataset_id: uuid.UUID
    name: str
    version: int
    columns: list[str]
    rows: list[dict[str, Any]]
    total_rows: int
    returned_rows: int
