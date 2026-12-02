"""Ingestion execution pipeline converting raw uploads into Parquet datasets or clean text."""

from datetime import datetime, timezone
import logging
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.database import set_rls_context
from app.infrastructure.embeddings import EmbeddingProvider
from app.infrastructure.storage import get_storage_backend
from app.modules.data_sources.models import DataAsset, DataSource, DataSourceStatus
from app.modules.datasets.models import Dataset
from app.modules.documents.service import index_document_chunks
from app.modules.ingestion.models import IngestionJob, IngestionStatus
from app.modules.ingestion.parsers import (
    analyze_and_export_parquet,
    extract_document_text,
    parse_structured_bytes,
    sanitize_table_name,
)

logger = logging.getLogger(__name__)


def run_ingestion_job(
    db: Session,
    job_id: uuid.UUID,
    organization_id: uuid.UUID,
    embedding_provider: EmbeddingProvider | None = None,
) -> IngestionJob:
    """Execute an ingestion job idempotently within tenant RLS context."""
    set_rls_context(db, org_id=organization_id)
    job = db.scalar(
        select(IngestionJob).where(
            IngestionJob.id == job_id,
            IngestionJob.organization_id == organization_id,
        )
    )
    if job is None:
        raise ValueError(f"Ingestion job {job_id} not found for organization {organization_id}")

    if job.status in {IngestionStatus.COMPLETED.value, IngestionStatus.CANCELLED.value}:
        return job

    asset = db.scalar(select(DataAsset).where(DataAsset.id == job.data_asset_id))
    source = db.scalar(select(DataSource).where(DataSource.id == job.data_source_id))
    if asset is None or source is None:
        raise ValueError(f"Missing asset or data source for ingestion job {job_id}")

    job.status = IngestionStatus.PROCESSING.value
    job.started_at = datetime.now(timezone.utc)
    job.error_message = None
    db.commit()

    storage = get_storage_backend()

    try:
        set_rls_context(db, org_id=organization_id)
        job = db.scalar(select(IngestionJob).where(IngestionJob.id == job_id))
        asset = db.scalar(select(DataAsset).where(DataAsset.id == job.data_asset_id))
        source = db.scalar(select(DataSource).where(DataSource.id == job.data_source_id))
        assert job is not None and asset is not None and source is not None

        raw_bytes = storage.read_bytes(asset.storage_key)
        job.status = IngestionStatus.VALIDATING.value
        db.flush()

        if asset.asset_kind == "structured":
            df = parse_structured_bytes(raw_bytes, asset.file_type)
            parquet_bytes, schema_json, quality_report = analyze_and_export_parquet(df)

            job.status = IngestionStatus.INDEXING.value
            db.flush()

            table_name = sanitize_table_name(asset.original_filename)
            max_ver = db.scalar(
                select(func.max(Dataset.version)).where(
                    Dataset.organization_id == organization_id,
                    Dataset.table_name == table_name,
                )
            )
            next_version = int(max_ver or 0) + 1
            dataset_id = uuid.uuid4()
            parquet_key = f"orgs/{organization_id}/datasets/{dataset_id}/v{next_version}.parquet"
            storage.save_bytes(parquet_key, parquet_bytes)

            dataset = Dataset(
                id=dataset_id,
                organization_id=organization_id,
                data_source_id=source.id,
                data_asset_id=asset.id,
                name=asset.original_filename,
                table_name=table_name,
                version=next_version,
                parquet_key=parquet_key,
                row_count=quality_report["row_count"],
                column_count=quality_report["column_count"],
                schema_json=schema_json,
                quality_report=quality_report,
            )
            db.add(dataset)
        else:
            extracted_text, quality_report = extract_document_text(raw_bytes, asset.file_type)
            job.status = IngestionStatus.INDEXING.value
            db.flush()

            text_key = f"orgs/{organization_id}/documents/{asset.id}/extracted.txt"
            storage.save_bytes(text_key, extracted_text.encode("utf-8"))
            chunk_count = index_document_chunks(
                db,
                asset=asset,
                extracted_text=extracted_text,
                embedding_provider=embedding_provider,
            )
            quality_report["chunk_count"] = chunk_count
            asset.extracted_text_key = text_key
            asset.metadata_json = {
                **quality_report,
                "text_preview": extracted_text[:400],
            }

        now = datetime.now(timezone.utc)
        job.status = IngestionStatus.COMPLETED.value
        job.quality_report = quality_report
        job.completed_at = now
        source.last_synced_at = now
        source.status = DataSourceStatus.ACTIVE.value
        db.commit()

        set_rls_context(db, org_id=organization_id)
        completed_job = db.scalar(select(IngestionJob).where(IngestionJob.id == job_id))
        assert completed_job is not None
        return completed_job
    except Exception as exc:
        logger.exception("Ingestion job %s failed", job_id)
        db.rollback()
        set_rls_context(db, org_id=organization_id)
        failed_job = db.scalar(select(IngestionJob).where(IngestionJob.id == job_id))
        if failed_job is not None:
            failed_job.status = IngestionStatus.FAILED.value
            failed_job.error_message = str(exc)[:1000]
            failed_job.completed_at = datetime.now(timezone.utc)
            db.commit()
            set_rls_context(db, org_id=organization_id)
            failed_job = db.scalar(select(IngestionJob).where(IngestionJob.id == job_id))
            assert failed_job is not None
            return failed_job
        raise
