"""Celery tasks and scheduler helpers for periodic external connector sync."""

from datetime import datetime, timedelta, timezone
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import SessionLocal, set_rls_context
from app.infrastructure.queue.celery_app import celery_app
from app.modules.data_sources.models import DataSource, DataSourceStatus, DataSourceType
from app.modules.data_sources.service import run_external_sync
from app.modules.organizations.models import Organization


def is_source_due(source: DataSource, now: datetime) -> bool:
    """Return True when an external data source is scheduled and due for synchronization."""
    if source.sync_interval_minutes is None:
        return False
    if source.source_type == DataSourceType.FILE_UPLOAD.value:
        return False
    if source.status in {DataSourceStatus.SYNCING.value, DataSourceStatus.ARCHIVED.value}:
        return False
    if source.last_synced_at is None:
        return True

    last_synced = source.last_synced_at
    if last_synced.tzinfo is None:
        last_synced = last_synced.replace(tzinfo=timezone.utc)
    return (now - last_synced) >= timedelta(minutes=source.sync_interval_minutes)


def run_scheduled_sync_cycle(
    db: Session,
    *,
    inline: bool = True,
    now: datetime | None = None,
) -> list[dict[str, str]]:
    """Scan every organization under RLS and sync or dispatch due external sources."""
    current_time = now or datetime.now(timezone.utc)
    org_ids = list(db.scalars(select(Organization.id)).all())

    due_targets: list[tuple[uuid.UUID, uuid.UUID]] = []
    for org_id in org_ids:
        set_rls_context(db, org_id=org_id)
        sources = list(
            db.scalars(
                select(DataSource).where(
                    DataSource.organization_id == org_id,
                    DataSource.source_type != DataSourceType.FILE_UPLOAD.value,
                    DataSource.sync_interval_minutes.is_not(None),
                )
            ).all()
        )
        for src in sources:
            if is_source_due(src, current_time):
                due_targets.append((org_id, src.id))

    results: list[dict[str, str]] = []
    for org_id, source_id in due_targets:
        if inline:
            outcome = run_external_sync(
                db,
                source_id=source_id,
                organization_id=org_id,
                triggered_by=None,
                raise_on_error=False,
            )
            results.append(
                {
                    "organization_id": str(org_id),
                    "data_source_id": str(source_id),
                    "status": outcome.job.status if outcome else "failed",
                }
            )
        else:
            task = sync_external_source_task.delay(str(source_id), str(org_id))
            results.append(
                {
                    "organization_id": str(org_id),
                    "data_source_id": str(source_id),
                    "status": "queued",
                    "task_id": str(task.id),
                }
            )
    return results


@celery_app.task(name="vyntara.sync_external_source", bind=True, max_retries=2)
def sync_external_source_task(
    self, data_source_id: str, organization_id: str
) -> dict[str, str]:
    """Synchronize a single external data source inside an isolated database session."""
    with SessionLocal() as db:
        outcome = run_external_sync(
            db,
            source_id=uuid.UUID(data_source_id),
            organization_id=uuid.UUID(organization_id),
            triggered_by=None,
            raise_on_error=False,
        )
        return {
            "data_source_id": data_source_id,
            "status": outcome.job.status if outcome else "failed",
        }


@celery_app.task(name="vyntara.sync_due_external_sources")
def sync_due_external_sources() -> list[dict[str, str]]:
    """Periodic Celery Beat task that checks and dispatches due external data sources."""
    settings = get_settings()
    inline = settings.ingestion_dispatch_mode == "inline"
    with SessionLocal() as db:
        return run_scheduled_sync_cycle(db, inline=inline)
