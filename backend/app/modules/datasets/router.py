"""Structured datasets API routes."""

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user, get_db
from app.modules.auth.models import User
from app.modules.datasets import service
from app.modules.datasets.schemas import (
    DatasetPreviewResponse,
    DatasetResponse,
    DatasetSchemaResponse,
)

datasets_router = APIRouter(prefix="/datasets", tags=["datasets"])


@datasets_router.get("", response_model=list[DatasetResponse])
def list_datasets(
    organization_id: uuid.UUID | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[DatasetResponse]:
    """List structured datasets for an organization (or all organizations the user belongs to)."""
    return service.list_datasets(db, current_user, organization_id=organization_id)


@datasets_router.get("/{dataset_id}/schema", response_model=DatasetSchemaResponse)
def get_dataset_schema(
    dataset_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DatasetSchemaResponse:
    """Inspect inferred column schema and data quality metrics for a dataset."""
    dataset, _ = service.resolve_dataset_tenant(db, dataset_id, current_user)
    return service.get_dataset_schema(dataset)


@datasets_router.get("/{dataset_id}/preview", response_model=DatasetPreviewResponse)
def get_dataset_preview(
    dataset_id: uuid.UUID,
    limit: int = Query(default=25, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DatasetPreviewResponse:
    """Preview the first N rows of a processed Parquet dataset."""
    dataset, _ = service.resolve_dataset_tenant(db, dataset_id, current_user)
    return service.get_dataset_preview(dataset, limit=limit)
