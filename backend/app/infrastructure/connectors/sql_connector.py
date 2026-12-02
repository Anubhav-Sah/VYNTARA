"""Read-only SQL database connector using SQLAlchemy and sqlglot AST validation."""

import re
from typing import Any

import pandas as pd
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError
import sqlglot
from sqlglot import exp

from app.core.config import get_settings
from app.infrastructure.connectors.base import (
    ConnectorError,
    ConnectorResult,
    ExternalConnector,
    validate_external_host,
)
from app.modules.analytics.sql_validator import FORBIDDEN_NODE_TYPES

_SAFE_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")


def _validate_connector_select_sql(raw_sql: str, max_rows: int) -> str:
    """Validate an external connector SQL query as a single read-only SELECT with LIMIT."""
    candidate = raw_sql.strip().rstrip(";").strip()
    if not candidate:
        raise ConnectorError("SQL connector query cannot be empty", code="empty_connector_sql")

    try:
        statements = sqlglot.parse(candidate)
    except sqlglot.errors.ParseError as exc:
        raise ConnectorError(f"Invalid SQL connector query: {exc}", code="invalid_connector_sql") from exc

    if len(statements) != 1 or statements[0] is None:
        raise ConnectorError("Exactly one SQL statement is permitted", code="multi_statement_forbidden")

    tree = statements[0]
    if not isinstance(tree, (exp.Select, exp.Union, exp.With)):
        raise ConnectorError(
            f"Only read-only SELECT queries are permitted (got {type(tree).__name__})",
            code="write_operation_forbidden",
        )

    for node in tree.walk():
        if isinstance(node, FORBIDDEN_NODE_TYPES):
            raise ConnectorError(
                f"Forbidden SQL operation in connector query: {type(node).__name__}",
                code="forbidden_connector_sql",
            )

    limit_node = tree.args.get("limit")
    applied_limit = max_rows
    if isinstance(limit_node, exp.Limit) and isinstance(limit_node.expression, exp.Literal):
        try:
            req = int(limit_node.expression.this)
            if 1 <= req <= max_rows:
                applied_limit = req
        except ValueError:
            pass
    tree.set("limit", exp.Limit(expression=exp.Literal.number(applied_limit)))
    return tree.sql(comments=False)


class SQLDatabaseConnector(ExternalConnector):
    """Imports read-only SQL queries or tables into versioned Data Hub Parquet datasets."""

    def validate_config(self, config: dict[str, Any]) -> None:
        conn_url = str(config.get("connection_url") or "").strip()
        if not conn_url:
            raise ConnectorError("SQL connector requires 'connection_url'", code="missing_connection_url")

        try:
            url = make_url(conn_url)
        except Exception as exc:
            raise ConnectorError("Invalid SQL connection_url format", code="invalid_connection_url") from exc

        settings = get_settings()
        if url.get_backend_name() == "sqlite":
            if not settings.allow_private_connector_urls:
                raise ConnectorError(
                    "Local SQLite file URLs are disabled for external connectors",
                    code="sqlite_connector_blocked",
                )
        else:
            validate_external_host(url.host, allow_private=settings.allow_private_connector_urls)

        table_name = str(config.get("table_name") or "").strip()
        query = str(config.get("query") or "").strip()
        if not table_name and not query:
            raise ConnectorError(
                "SQL connector requires either 'table_name' or a read-only 'query'",
                code="missing_sql_target",
            )
        if table_name and not _SAFE_IDENT_RE.match(table_name):
            raise ConnectorError("Invalid table_name identifier", code="invalid_table_name")
        if query:
            _validate_connector_select_sql(query, settings.connector_max_rows)

    def fetch_dataframe(self, config: dict[str, Any]) -> ConnectorResult:
        self.validate_config(config)
        settings = get_settings()
        conn_url = str(config["connection_url"]).strip()
        table_name = str(config.get("table_name") or "").strip()
        query = str(config.get("query") or "").strip()

        if query:
            sql_to_run = _validate_connector_select_sql(query, settings.connector_max_rows)
            label = "sql_query"
        else:
            sql_to_run = f'SELECT * FROM "{table_name}" LIMIT {settings.connector_max_rows}'
            label = table_name

        engine = create_engine(conn_url, pool_pre_ping=True)
        try:
            with engine.connect() as conn:
                result = conn.execute(text(sql_to_run))
                columns = list(result.keys())
                rows = result.fetchmany(settings.connector_max_rows)
        except SQLAlchemyError as exc:
            raise ConnectorError(
                f"External SQL query failed: {exc}",
                status_code=502,
                code="sql_connector_failed",
            ) from exc
        finally:
            engine.dispose()

        if not columns:
            raise ConnectorError("External SQL query returned no columns", code="empty_sql_result")

        df = pd.DataFrame([dict(zip(columns, row, strict=True)) for row in rows], columns=columns)
        return ConnectorResult(
            dataframe=df,
            source_filename=f"{label}.csv",
            metadata={
                "connector": "sql_database",
                "rows_fetched": int(len(df)),
            },
        )
