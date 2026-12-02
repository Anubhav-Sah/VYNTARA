"""Structured dataset listing, schema inspection, and Parquet preview services."""

import math
from typing import Any
import uuid

import pyarrow.parquet as pq
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import TenantContext, get_tenant_context
from app.core.database import set_rls_context
from app.core.exceptions import ForbiddenError, NotFoundError
from app.infrastructure.storage import get_storage_backend
from app.modules.auth.models import User
from app.modules.datasets.models import Dataset
from app.modules.datasets.schemas import (
    DatasetPreviewResponse,
    DatasetResponse,
    DatasetSchemaResponse,
)
from app.modules.members.permissions import Permission


def _clean_cell(val: Any) -> Any:
    if isinstance(val, float) and (math.isnan(val) or math.isinf(val)):
        return None
    if hasattr(val, "isoformat"):
        return val.isoformat()
    if hasattr(val, "item"):
        return val.item()
    return val


def resolve_dataset_tenant(
    db: Session,
    dataset_id: uuid.UUID,
    current_user: User,
    required_permission: Permission = Permission.DATASETS_VIEW,
) -> tuple[Dataset, TenantContext]:
    """Resolve a dataset safely under RLS, verify membership, and enforce RBAC."""
    set_rls_context(db, org_id=None, user_id=current_user.id)
    dataset = db.scalar(select(Dataset).where(Dataset.id == dataset_id))
    if dataset is None:
        raise NotFoundError("Dataset not found", code="dataset_not_found")

    tenant = get_tenant_context(dataset.organization_id, current_user=current_user, db=db)
    if required_permission not in tenant.permissions:
        raise ForbiddenError(
            f"Role '{tenant.role.value}' lacks required permission '{required_permission.value}'",
            code="insufficient_permissions",
        )
    return dataset, tenant


def list_datasets(
    db: Session, current_user: User, organization_id: uuid.UUID | None = None
) -> list[DatasetResponse]:
    """List datasets for a specific organization or across the user's memberships."""
    if organization_id is not None:
        tenant = get_tenant_context(organization_id, current_user=current_user, db=db)
        if Permission.DATASETS_VIEW not in tenant.permissions:
            raise ForbiddenError("Insufficient permissions to view datasets")
        stmt = (
            select(Dataset)
            .where(Dataset.organization_id == tenant.organization.id)
            .order_by(Dataset.created_at.desc())
        )
    else:
        set_rls_context(db, org_id=None, user_id=current_user.id)
        stmt = select(Dataset).order_by(Dataset.created_at.desc())

    datasets = db.scalars(stmt).all()
    return [DatasetResponse.model_validate(ds) for ds in datasets]


def get_dataset_schema(dataset: Dataset) -> DatasetSchemaResponse:
    """Return full schema and quality report for a dataset."""
    return DatasetSchemaResponse.model_validate(dataset)


def get_dataset_preview(dataset: Dataset, limit: int = 25) -> DatasetPreviewResponse:
    """Read up to `limit` rows from the private Parquet artifact without loading entire files."""
    storage = get_storage_backend()
    parquet_path = storage.resolve_local_path(dataset.parquet_key)
    parquet_file = pq.ParquetFile(parquet_path)

    total_rows = int(parquet_file.metadata.num_rows)
    columns = parquet_file.schema_arrow.names

    rows: list[dict[str, Any]] = []
    if total_rows > 0 and limit > 0:
        for batch in parquet_file.iter_batches(batch_size=limit):
            batch_dict = batch.to_pylist()
            for row in batch_dict:
                rows.append({col: _clean_cell(row.get(col)) for col in columns})
                if len(rows) >= limit:
                    break
            if len(rows) >= limit:
                break

    return DatasetPreviewResponse(
        dataset_id=dataset.id,
        name=dataset.name,
        version=dataset.version,
        columns=columns,
        rows=rows,
        total_rows=total_rows,
        returned_rows=len(rows),
    )
