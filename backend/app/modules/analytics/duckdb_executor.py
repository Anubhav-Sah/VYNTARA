"""Isolated, read-only in-memory DuckDB analytical executor over Parquet datasets."""

from dataclasses import dataclass, field
from decimal import Decimal
import math
import threading
from typing import Any

import duckdb
import pyarrow.parquet as pq

from app.core.config import get_settings
from app.core.exceptions import AppError
from app.infrastructure.storage import get_storage_backend
from app.modules.analytics.schema_discovery import DiscoveredDataset
from app.modules.analytics.sql_validator import ValidatedSQL


@dataclass(frozen=True)
class ChartSpec:
    """Visualization hint derived from validated analytical result shape."""

    chart_type: str  # "bar" | "line"
    x_key: str
    y_keys: list[str]
    title: str


@dataclass(frozen=True)
class QueryExecutionResult:
    """Validated numerical output from a read-only DuckDB analytical query."""

    executed_sql: str
    columns: list[str]
    rows: list[dict[str, Any]]
    row_count: int
    datasets_used: list[dict[str, Any]]
    chart_spec: ChartSpec | None = None
    warnings: list[str] = field(default_factory=list)


def _normalize_value(val: Any) -> tuple[Any, bool]:
    """Convert DuckDB/Arrow values to JSON-safe primitives and flag non-finite numbers."""
    if val is None:
        return None, False
    if isinstance(val, Decimal):
        if not val.is_finite():
            return None, True
        return float(val), False
    if isinstance(val, float):
        if math.isnan(val) or math.isinf(val):
            return None, True
        return round(val, 6), False
    if isinstance(val, (int, bool, str)):
        return val, False
    if hasattr(val, "isoformat"):
        return val.isoformat(), False
    return str(val), False


def infer_chart_spec(
    columns: list[str],
    rows: list[dict[str, Any]],
    title: str = "Analytical Result",
) -> ChartSpec | None:
    """Infer a bar or line chart spec when result shape is suitable for plotting."""
    if len(rows) < 2 or len(rows) > 50 or len(columns) < 2:
        return None

    x_candidates: list[str] = []
    y_candidates: list[str] = []
    for col in columns:
        non_null = [r[col] for r in rows if r.get(col) is not None]
        if not non_null:
            continue
        if all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in non_null):
            y_candidates.append(col)
        elif all(isinstance(v, str) for v in non_null):
            x_candidates.append(col)

    if not x_candidates or not y_candidates:
        return None

    x_key = x_candidates[0]
    lower_x = x_key.lower()
    chart_type = (
        "line"
        if any(tok in lower_x for tok in ("date", "month", "quarter", "year", "week", "day"))
        else "bar"
    )
    return ChartSpec(
        chart_type=chart_type,
        x_key=x_key,
        y_keys=y_candidates[:3],
        title=title,
    )


def execute_validated_query(
    validated: ValidatedSQL,
    datasets: list[DiscoveredDataset],
    *,
    chart_title: str = "Query Results",
) -> QueryExecutionResult:
    """Load only referenced tenant Parquet datasets into isolated memory DuckDB and run SQL."""
    settings = get_settings()
    storage = get_storage_backend()
    dataset_map = {ds.table_name: ds for ds in datasets}

    referenced_datasets: list[DiscoveredDataset] = []
    for table_name in validated.referenced_tables:
        ds = dataset_map.get(table_name)
        if ds is None:
            raise AppError(
                f"Referenced dataset '{table_name}' is unavailable",
                status_code=404,
                code="dataset_not_found",
            )
        referenced_datasets.append(ds)

    con = duckdb.connect(database=":memory:")
    timer: threading.Timer | None = None
    try:
        con.execute(f"SET memory_limit = '{settings.analytics_memory_limit}'")
        con.execute("SET threads = 2")

        for ds in referenced_datasets:
            parquet_path = storage.resolve_local_path(ds.parquet_key)
            arrow_table = pq.read_table(parquet_path)
            con.register(ds.table_name, arrow_table)

        # Disable filesystem/network access before executing any generated SQL.
        con.execute("SET enable_external_access = false")
        con.execute("SET lock_configuration = true")

        timer = threading.Timer(settings.analytics_query_timeout_seconds, con.interrupt)
        timer.start()

        cursor = con.execute(validated.sql)
        columns = [desc[0] for desc in (cursor.description or [])]
        raw_rows = cursor.fetchmany(validated.applied_limit)
    except duckdb.InterruptException as exc:
        raise AppError(
            f"Analytical query exceeded {settings.analytics_query_timeout_seconds}s timeout",
            status_code=408,
            code="analytics_query_timeout",
        ) from exc
    except duckdb.Error as exc:
        raise AppError(
            f"Analytical query execution failed: {exc}",
            status_code=400,
            code="analytics_execution_error",
        ) from exc
    finally:
        if timer is not None:
            timer.cancel()
        con.close()

    rows: list[dict[str, Any]] = []
    non_finite_found = False
    for raw in raw_rows:
        row_dict: dict[str, Any] = {}
        for col, val in zip(columns, raw, strict=True):
            clean_val, is_non_finite = _normalize_value(val)
            if is_non_finite:
                non_finite_found = True
            row_dict[col] = clean_val
        rows.append(row_dict)

    warnings: list[str] = []
    if non_finite_found:
        warnings.append("Non-finite numeric values (NaN/Infinity) were converted to null.")
    if len(rows) == 0:
        warnings.append("Query returned 0 rows.")

    datasets_used = [
        {
            "dataset_id": str(ds.dataset_id),
            "name": ds.name,
            "table_name": ds.table_name,
            "version": ds.version,
        }
        for ds in referenced_datasets
    ]
    chart_spec = infer_chart_spec(columns, rows, title=chart_title)

    return QueryExecutionResult(
        executed_sql=validated.sql,
        columns=columns,
        rows=rows,
        row_count=len(rows),
        datasets_used=datasets_used,
        chart_spec=chart_spec,
        warnings=warnings,
    )
