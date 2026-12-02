"""Data source management, secure upload handling, external sync, and ingestion tracking."""

from datetime import datetime, timezone
import hashlib
import logging
import uuid

from fastapi import UploadFile
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.dependencies import TenantContext, get_tenant_context
from app.core.config import get_settings
from app.core.database import set_rls_context
from app.core.exceptions import AppError, ForbiddenError, NotFoundError
from app.infrastructure.connectors import (
    ConnectorError,
    get_connector,
    redact_connector_config,
)
from app.infrastructure.storage import get_storage_backend
from app.modules.auth.models import User
from app.modules.data_sources.models import (
    DataAsset,
    DataSource,
    DataSourceStatus,
    DataSourceType,
)
from app.modules.data_sources.schemas import (
    DataAssetResponse,
    DataSourceCreate,
    DataSourceDetailResponse,
    DataSourceResponse,
    IngestionJobResponse,
    UploadAssetResponse,
)
from app.modules.datasets.models import Dataset
from app.modules.ingestion.models import IngestionJob, IngestionStatus
from app.modules.ingestion.parsers import (
    analyze_and_export_parquet,
    detect_file_type,
    sanitize_filename,
    sanitize_table_name,
)
from app.modules.members.permissions import Permission
from app.workers.ingestion_tasks import dispatch_ingestion_job

logger = logging.getLogger(__name__)


def _to_source_response(source: DataSource, asset_count: int = 0) -> DataSourceResponse:
    source_type = DataSourceType(source.source_type)
    return DataSourceResponse(
        id=source.id,
        organization_id=source.organization_id,
        name=source.name,
        source_type=source_type,
        status=source.status,
        description=source.description,
        last_synced_at=source.last_synced_at,
        sync_interval_minutes=source.sync_interval_minutes,
        last_sync_error=source.last_sync_error,
        connector_summary=redact_connector_config(source_type, source.config_json or {}),
        created_at=source.created_at,
        updated_at=source.updated_at,
        asset_count=asset_count,
    )


def resolve_data_source_tenant(
    db: Session,
    data_source_id: uuid.UUID,
    current_user: User,
    required_permission: Permission,
) -> tuple[DataSource, TenantContext]:
    """Resolve a data source safely under RLS, verify membership, and enforce RBAC."""
    set_rls_context(db, org_id=None, user_id=current_user.id)
    source = db.scalar(select(DataSource).where(DataSource.id == data_source_id))
    if source is None:
        raise NotFoundError("Data source not found", code="data_source_not_found")

    tenant = get_tenant_context(source.organization_id, current_user=current_user, db=db)
    if required_permission not in tenant.permissions:
        raise ForbiddenError(
            f"Role '{tenant.role.value}' lacks required permission '{required_permission.value}'",
            code="insufficient_permissions",
        )
    return source, tenant


def create_data_source(
    db: Session, tenant: TenantContext, payload: DataSourceCreate
) -> DataSourceResponse:
    """Create a data source after checking type-appropriate permissions."""
    required_perm = (
        Permission.DATA_UPLOAD
        if payload.source_type == DataSourceType.FILE_UPLOAD
        else Permission.SOURCES_CONNECT
    )
    if required_perm not in tenant.permissions:
        raise ForbiddenError(
            f"Role '{tenant.role.value}' lacks required permission '{required_perm.value}'",
            code="insufficient_permissions",
        )

    config_json: dict = {}
    sync_interval: int | None = None
    if payload.source_type != DataSourceType.FILE_UPLOAD:
        connector = get_connector(payload.source_type)
        connector.validate_config(payload.config_json)
        config_json = dict(payload.config_json)
        sync_interval = payload.sync_interval_minutes

    source = DataSource(
        organization_id=tenant.organization.id,
        created_by=tenant.user.id,
        name=payload.name.strip(),
        source_type=payload.source_type.value,
        description=payload.description.strip() if payload.description else None,
        config_json=config_json,
        sync_interval_minutes=sync_interval,
    )
    db.add(source)
    db.flush()
    dto = _to_source_response(source, asset_count=0)
    db.commit()
    return dto


def list_data_sources(db: Session, tenant: TenantContext) -> list[DataSourceResponse]:
    """List data sources and asset counts for the verified tenant."""
    counts_subq = (
        select(DataAsset.data_source_id, func.count(DataAsset.id).label("cnt"))
        .where(DataAsset.organization_id == tenant.organization.id)
        .group_by(DataAsset.data_source_id)
        .subquery()
    )
    rows = db.execute(
        select(DataSource, func.coalesce(counts_subq.c.cnt, 0))
        .outerjoin(counts_subq, counts_subq.c.data_source_id == DataSource.id)
        .where(DataSource.organization_id == tenant.organization.id)
        .order_by(DataSource.created_at.desc())
    ).all()
    return [_to_source_response(source, int(cnt)) for source, cnt in rows]


def get_data_source_detail(db: Session, source: DataSource) -> DataSourceDetailResponse:
    """Return a data source with its assets and recent ingestion jobs."""
    assets = db.scalars(
        select(DataAsset)
        .where(DataAsset.data_source_id == source.id)
        .order_by(DataAsset.created_at.desc())
    ).all()
    jobs = db.scalars(
        select(IngestionJob)
        .where(IngestionJob.data_source_id == source.id)
        .order_by(IngestionJob.created_at.desc())
        .limit(20)
    ).all()
    return DataSourceDetailResponse(
        **_to_source_response(source, asset_count=len(assets)).model_dump(),
        assets=[DataAssetResponse.model_validate(a) for a in assets],
        recent_jobs=[IngestionJobResponse.model_validate(j) for j in jobs],
    )


def delete_data_source(db: Session, source: DataSource) -> None:
    """Delete a data source and clean up its private storage artifacts."""
    storage = get_storage_backend()
    assets = db.scalars(select(DataAsset).where(DataAsset.data_source_id == source.id)).all()
    datasets = db.scalars(select(Dataset).where(Dataset.data_source_id == source.id)).all()

    keys_to_delete: list[str] = []
    for asset in assets:
        if asset.storage_key:
            keys_to_delete.append(asset.storage_key)
        if asset.extracted_text_key:
            keys_to_delete.append(asset.extracted_text_key)
    for ds in datasets:
        if ds.parquet_key:
            keys_to_delete.append(ds.parquet_key)

    db.delete(source)
    db.commit()

    for key in keys_to_delete:
        storage.delete(key)


async def upload_file_to_source(
    db: Session,
    source: DataSource,
    tenant: TenantContext,
    file: UploadFile,
) -> UploadAssetResponse:
    """Validate an uploaded file, store privately, create asset/job, and dispatch ingestion."""
    if not file.filename:
        raise AppError("Uploaded file must include a filename", status_code=400, code="missing_filename")

    safe_name = sanitize_filename(file.filename)
    file_type, asset_kind = detect_file_type(safe_name)

    settings = get_settings()
    max_bytes = settings.max_upload_size_mb * 1024 * 1024
    raw_bytes = await file.read()
    if len(raw_bytes) == 0:
        raise AppError("Uploaded file is empty", status_code=400, code="empty_file")
    if len(raw_bytes) > max_bytes:
        raise AppError(
            f"File exceeds maximum allowed size of {settings.max_upload_size_mb} MB",
            status_code=413,
            code="file_too_large",
        )

    checksum = hashlib.sha256(raw_bytes).hexdigest()

    # Idempotency check: if identical file was already ingested successfully in this source, return it.
    existing_asset = db.scalar(
        select(DataAsset).where(
            DataAsset.organization_id == tenant.organization.id,
            DataAsset.data_source_id == source.id,
            DataAsset.checksum_sha256 == checksum,
        )
    )
    if existing_asset is not None:
        existing_job = db.scalar(
            select(IngestionJob)
            .where(IngestionJob.data_asset_id == existing_asset.id)
            .order_by(IngestionJob.created_at.desc())
        )
        if existing_job is not None and existing_job.status == IngestionStatus.COMPLETED.value:
            return UploadAssetResponse(
                asset=DataAssetResponse.model_validate(existing_asset),
                job=IngestionJobResponse.model_validate(existing_job),
                deduplicated=True,
            )

    max_version = db.scalar(
        select(func.max(DataAsset.version)).where(
            DataAsset.organization_id == tenant.organization.id,
            DataAsset.data_source_id == source.id,
            DataAsset.original_filename == safe_name,
        )
    )
    next_version = int(max_version or 0) + 1

    asset_id = uuid.uuid4()
    storage_key = f"orgs/{tenant.organization.id}/sources/{source.id}/{asset_id}/{safe_name}"
    get_storage_backend().save_bytes(storage_key, raw_bytes)

    asset = DataAsset(
        id=asset_id,
        organization_id=tenant.organization.id,
        data_source_id=source.id,
        uploaded_by=tenant.user.id,
        original_filename=safe_name,
        file_type=file_type,
        asset_kind=asset_kind,
        mime_type=file.content_type,
        file_size_bytes=len(raw_bytes),
        checksum_sha256=checksum,
        storage_key=storage_key,
        version=next_version,
    )
    db.add(asset)
    db.flush()

    job = IngestionJob(
        organization_id=tenant.organization.id,
        data_source_id=source.id,
        data_asset_id=asset.id,
        status=IngestionStatus.QUEUED.value,
    )
    db.add(job)
    db.flush()

    asset_dto = DataAssetResponse.model_validate(asset)
    job_dto = IngestionJobResponse.model_validate(job)
    job_id = job.id
    org_id = tenant.organization.id
    db.commit()

    task_id = dispatch_ingestion_job(job_id, org_id)

    # Expire cached objects in this session so inline/worker commits are visible.
    db.expire_all()
    set_rls_context(db, org_id=org_id, user_id=tenant.user.id)
    updated_job = db.scalar(select(IngestionJob).where(IngestionJob.id == job_id))
    updated_asset = db.scalar(select(DataAsset).where(DataAsset.id == asset_id))
    if updated_job is not None:
        if task_id and not updated_job.celery_task_id:
            updated_job.celery_task_id = task_id
            job_dto = IngestionJobResponse.model_validate(updated_job)
            db.commit()
        else:
            job_dto = IngestionJobResponse.model_validate(updated_job)
    if updated_asset is not None:
        asset_dto = DataAssetResponse.model_validate(updated_asset)

    return UploadAssetResponse(asset=asset_dto, job=job_dto, deduplicated=False)


def list_ingestion_jobs(db: Session, tenant: TenantContext) -> list[IngestionJobResponse]:
    """List recent ingestion jobs for the tenant organization."""
    jobs = db.scalars(
        select(IngestionJob)
        .where(IngestionJob.organization_id == tenant.organization.id)
        .order_by(IngestionJob.created_at.desc())
        .limit(50)
    ).all()
    return [IngestionJobResponse.model_validate(j) for j in jobs]


def _redact_error_secrets(message: str, config: dict) -> str:
    """Scrub secret config values before persisting or returning sync error text."""
    redacted = message
    for secret_key in ("auth_token", "connection_url"):
        secret_val = str(config.get(secret_key) or "").strip()
        if secret_val and secret_val in redacted:
            redacted = redacted.replace(secret_val, "[REDACTED]")
    return redacted[:1000]


def run_external_sync(
    db: Session,
    source_id: uuid.UUID,
    organization_id: uuid.UUID,
    triggered_by: uuid.UUID | None = None,
    *,
    raise_on_error: bool = True,
) -> UploadAssetResponse | None:
    """Synchronize an external SQL or REST data source into a versioned Parquet dataset."""
    set_rls_context(db, org_id=organization_id, user_id=triggered_by)
    source = db.scalar(
        select(DataSource).where(
            DataSource.id == source_id,
            DataSource.organization_id == organization_id,
        )
    )
    if source is None:
        raise NotFoundError("Data source not found", code="data_source_not_found")

    source_type = DataSourceType(source.source_type)
    if source_type == DataSourceType.FILE_UPLOAD:
        raise AppError(
            "File upload sources cannot be synced externally; upload a file instead.",
            status_code=400,
            code="sync_not_supported",
        )

    config_snapshot = dict(source.config_json or {})
    max_asset_ver = db.scalar(
        select(func.max(DataAsset.version)).where(
            DataAsset.organization_id == organization_id,
            DataAsset.data_source_id == source.id,
        )
    )
    next_asset_version = int(max_asset_ver or 0) + 1
    safe_asset_name = f"{sanitize_table_name(source.name)}.parquet"
    now = datetime.now(timezone.utc)

    asset_id = uuid.uuid4()
    asset = DataAsset(
        id=asset_id,
        organization_id=organization_id,
        data_source_id=source.id,
        uploaded_by=triggered_by,
        original_filename=safe_asset_name,
        file_type="parquet",
        asset_kind="structured",
        mime_type="application/vnd.apache.parquet",
        file_size_bytes=0,
        checksum_sha256=hashlib.sha256(b"").hexdigest(),
        storage_key="",
        version=next_asset_version,
    )
    db.add(asset)
    db.flush()

    job_id = uuid.uuid4()
    job = IngestionJob(
        id=job_id,
        organization_id=organization_id,
        data_source_id=source.id,
        data_asset_id=asset.id,
        status=IngestionStatus.PROCESSING.value,
        started_at=now,
    )
    db.add(job)
    source.status = DataSourceStatus.SYNCING.value
    db.commit()

    storage = get_storage_backend()
    try:
        set_rls_context(db, org_id=organization_id, user_id=triggered_by)
        source = db.scalar(select(DataSource).where(DataSource.id == source_id))
        asset = db.scalar(select(DataAsset).where(DataAsset.id == asset_id))
        job = db.scalar(select(IngestionJob).where(IngestionJob.id == job_id))
        assert source is not None and asset is not None and job is not None

        connector = get_connector(source_type)
        result = connector.fetch_dataframe(source.config_json or {})

        job.status = IngestionStatus.VALIDATING.value
        db.flush()

        parquet_bytes, schema_json, quality_report = analyze_and_export_parquet(result.dataframe)
        checksum = hashlib.sha256(parquet_bytes).hexdigest()

        table_name = sanitize_table_name(source.name)
        max_ds_ver = db.scalar(
            select(func.max(Dataset.version)).where(
                Dataset.organization_id == organization_id,
                Dataset.table_name == table_name,
            )
        )
        next_ds_version = int(max_ds_ver or 0) + 1
        dataset_id = uuid.uuid4()
        parquet_key = f"orgs/{organization_id}/datasets/{dataset_id}/v{next_ds_version}.parquet"
        storage.save_bytes(parquet_key, parquet_bytes)

        asset.file_size_bytes = len(parquet_bytes)
        asset.checksum_sha256 = checksum
        asset.storage_key = parquet_key
        asset.metadata_json = result.metadata

        dataset = Dataset(
            id=dataset_id,
            organization_id=organization_id,
            data_source_id=source.id,
            data_asset_id=asset.id,
            name=source.name,
            table_name=table_name,
            version=next_ds_version,
            parquet_key=parquet_key,
            row_count=quality_report["row_count"],
            column_count=quality_report["column_count"],
            schema_json=schema_json,
            quality_report=quality_report,
        )
        db.add(dataset)

        completed_at = datetime.now(timezone.utc)
        job.status = IngestionStatus.COMPLETED.value
        job.quality_report = quality_report
        job.completed_at = completed_at
        job.error_message = None

        source.status = DataSourceStatus.ACTIVE.value
        source.last_synced_at = completed_at
        source.last_sync_error = None
        db.flush()

        response = UploadAssetResponse(
            asset=DataAssetResponse.model_validate(asset),
            job=IngestionJobResponse.model_validate(job),
            deduplicated=False,
        )
        db.commit()
        return response
    except Exception as exc:
        logger.exception("External sync failed for data source %s", source_id)
        db.rollback()
        set_rls_context(db, org_id=organization_id, user_id=triggered_by)
        failed_source = db.scalar(select(DataSource).where(DataSource.id == source_id))
        failed_job = db.scalar(select(IngestionJob).where(IngestionJob.id == job_id))
        safe_message = _redact_error_secrets(str(exc), config_snapshot)
        failed_at = datetime.now(timezone.utc)

        if failed_job is not None:
            failed_job.status = IngestionStatus.FAILED.value
            failed_job.error_message = safe_message
            failed_job.completed_at = failed_at
        if failed_source is not None:
            failed_source.status = DataSourceStatus.ERROR.value
            failed_source.last_sync_error = safe_message
        db.commit()

        if raise_on_error:
            if isinstance(exc, AppError):
                raise
            raise ConnectorError(f"External sync failed: {safe_message}", code="external_sync_failed") from exc
        return None


def sync_data_source(
    db: Session,
    source: DataSource,
    tenant: TenantContext,
) -> UploadAssetResponse:
    """Trigger immediate synchronization for an organization's external data source."""
    result = run_external_sync(
        db,
        source.id,
        tenant.organization.id,
        triggered_by=tenant.user.id,
        raise_on_error=True,
    )
    assert result is not None
    return result
