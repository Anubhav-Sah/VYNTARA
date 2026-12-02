"""Discovers latest versioned organization datasets and formats schemas for NL2SQL."""

from dataclasses import dataclass
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.datasets.models import Dataset


@dataclass(frozen=True)
class DiscoveredDataset:
    """Latest version of an organization-owned dataset available for read-only SQL."""

    dataset_id: uuid.UUID
    name: str
    table_name: str
    version: int
    parquet_key: str
    row_count: int
    column_count: int
    schema_columns: list[dict]


def discover_organization_datasets(
    db: Session,
    organization_id: uuid.UUID,
    dataset_ids: list[uuid.UUID] | None = None,
) -> list[DiscoveredDataset]:
    """Return the latest version per table_name for the verified organization."""
    stmt = (
        select(Dataset)
        .where(Dataset.organization_id == organization_id)
        .order_by(Dataset.table_name.asc(), Dataset.version.desc(), Dataset.created_at.desc())
    )
    if dataset_ids:
        stmt = stmt.where(Dataset.id.in_(dataset_ids))

    rows = db.scalars(stmt).all()
    by_table: dict[str, DiscoveredDataset] = {}
    for ds in rows:
        if ds.table_name in by_table:
            continue
        by_table[ds.table_name] = DiscoveredDataset(
            dataset_id=ds.id,
            name=ds.name,
            table_name=ds.table_name,
            version=ds.version,
            parquet_key=ds.parquet_key,
            row_count=ds.row_count,
            column_count=ds.column_count,
            schema_columns=list(ds.schema_json or []),
        )
    return list(by_table.values())


def format_schemas_for_prompt(datasets: list[DiscoveredDataset]) -> str:
    """Render concise schema + sample metadata without exposing bulk raw data."""
    blocks: list[str] = []
    for ds in datasets:
        col_lines: list[str] = []
        for col in ds.schema_columns:
            samples = ", ".join(repr(s) for s in (col.get("sample_values") or [])[:3])
            sample_suffix = f" (samples: {samples})" if samples else ""
            col_lines.append(f"  - {col['name']}: {col['data_type']}{sample_suffix}")
        blocks.append(
            f"Table `{ds.table_name}` (source file: {ds.name}, v{ds.version}, {ds.row_count} rows):\n"
            + "\n".join(col_lines)
        )
    return "\n\n".join(blocks)
