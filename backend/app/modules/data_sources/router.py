"""Data Hub API routes for data sources, uploads, and ingestion jobs."""

import uuid

from fastapi import APIRouter, Depends, File, Response, UploadFile, status
from sqlalchemy.orm import Session

from app.api.dependencies import (
    TenantContext,
    get_current_user,
    get_db,
    require_permission,
)
from app.modules.auth.models import User
from app.modules.data_sources import service
from app.modules.data_sources.schemas import (
    DataSourceCreate,
    DataSourceDetailResponse,
    DataSourceResponse,
    IngestionJobResponse,
    UploadAssetResponse,
)
from app.modules.members.permissions import Permission

org_data_sources_router = APIRouter(
    prefix="/organizations/{organization_id}", tags=["data-sources"]
)
data_sources_router = APIRouter(prefix="/data-sources", tags=["data-sources"])


@org_data_sources_router.post(
    "/data-sources",
    response_model=DataSourceResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_org_data_source(
    payload: DataSourceCreate,
    tenant: TenantContext = Depends(require_permission(Permission.DATASETS_VIEW)),
    db: Session = Depends(get_db),
) -> DataSourceResponse:
    """Create a new data source in the organization (permission checked by source type)."""
    return service.create_data_source(db, tenant, payload)


@org_data_sources_router.get("/data-sources", response_model=list[DataSourceResponse])
def list_org_data_sources(
    tenant: TenantContext = Depends(require_permission(Permission.DATASETS_VIEW)),
    db: Session = Depends(get_db),
) -> list[DataSourceResponse]:
    """List data sources and freshness timestamps for the organization."""
    return service.list_data_sources(db, tenant)


@org_data_sources_router.get("/ingestion-jobs", response_model=list[IngestionJobResponse])
def list_org_ingestion_jobs(
    tenant: TenantContext = Depends(require_permission(Permission.DATASETS_VIEW)),
    db: Session = Depends(get_db),
) -> list[IngestionJobResponse]:
    """List recent ingestion jobs and data quality reports for the organization."""
    return service.list_ingestion_jobs(db, tenant)


@data_sources_router.get("/{data_source_id}", response_model=DataSourceDetailResponse)
def get_data_source(
    data_source_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DataSourceDetailResponse:
    """Get details, uploaded assets, and jobs for a data source."""
    source, _ = service.resolve_data_source_tenant(
        db, data_source_id, current_user, Permission.DATASETS_VIEW
    )
    return service.get_data_source_detail(db, source)


@data_sources_router.delete("/{data_source_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_data_source(
    data_source_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    """Delete a data source and its stored artifacts."""
    source, _ = service.resolve_data_source_tenant(
        db, data_source_id, current_user, Permission.DATA_UPLOAD
    )
    service.delete_data_source(db, source)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@data_sources_router.post(
    "/{data_source_id}/upload",
    response_model=UploadAssetResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_data_source_file(
    data_source_id: uuid.UUID,
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UploadAssetResponse:
    """Upload a CSV, Excel, PDF, DOCX, or TXT file to a data source and queue ingestion."""
    source, tenant = service.resolve_data_source_tenant(
        db, data_source_id, current_user, Permission.DATA_UPLOAD
    )
    return await service.upload_file_to_source(db, source, tenant, file)


@data_sources_router.post(
    "/{data_source_id}/sync",
    response_model=UploadAssetResponse,
    status_code=status.HTTP_200_OK,
)
def sync_data_source_endpoint(
    data_source_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UploadAssetResponse:
    """Synchronize an external SQL or REST API data source into a versioned Parquet dataset."""
    source, tenant = service.resolve_data_source_tenant(
        db, data_source_id, current_user, Permission.SOURCES_CONNECT
    )
    return service.sync_data_source(db, source, tenant)
