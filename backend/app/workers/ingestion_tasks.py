"""Celery task and dispatch helpers for data ingestion jobs."""

import uuid

from app.core.config import get_settings
from app.core.database import SessionLocal
from app.infrastructure.queue.celery_app import celery_app
from app.modules.ingestion.service import run_ingestion_job


@celery_app.task(name="vyntara.process_ingestion_job", bind=True, max_retries=2)
def process_ingestion_job(self, job_id: str, organization_id: str) -> dict[str, str]:
    """Process a queued ingestion job inside an isolated database session."""
    with SessionLocal() as db:
        job = run_ingestion_job(db, uuid.UUID(job_id), uuid.UUID(organization_id))
        return {"job_id": str(job.id), "status": job.status}


def dispatch_ingestion_job(job_id: uuid.UUID, organization_id: uuid.UUID) -> str | None:
    """Dispatch an ingestion job asynchronously via Celery or inline when configured."""
    settings = get_settings()
    if settings.ingestion_dispatch_mode == "inline":
        with SessionLocal() as db:
            run_ingestion_job(db, job_id, organization_id)
        return "inline"

    async_result = process_ingestion_job.delay(str(job_id), str(organization_id))
    return str(async_result.id)
