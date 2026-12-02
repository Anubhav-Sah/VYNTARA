"""AST-based SQL security validator ensuring strictly read-only, tenant-scoped DuckDB SQL."""

from dataclasses import dataclass

import sqlglot
from sqlglot import exp

from app.core.exceptions import AppError


class SQLValidationError(AppError):
    """Raised when generated or proposed SQL violates read-only/tenant security rules."""

    def __init__(self, message: str, code: str = "unsafe_sql") -> None:
        super().__init__(message=message, status_code=400, code=code)


FORBIDDEN_FUNCTIONS: frozenset[str] = frozenset(
    {
        "read_csv",
        "read_csv_auto",
        "read_parquet",
        "parquet_scan",
        "read_json",
        "read_json_auto",
        "read_ndjson",
        "read_text",
        "read_blob",
        "glob",
        "iceberg_scan",
        "delta_scan",
        "sqlite_scan",
        "sqlite_attach",
        "postgres_scan",
        "postgres_attach",
        "mysql_scan",
        "http_get",
        "http_post",
        "getenv",
        "current_setting",
        "duckdb_secrets",
        "duckdb_settings",
        "duckdb_extensions",
        "duckdb_databases",
        "duckdb_tables",
        "duckdb_columns",
        "pragma_table_info",
    }
)

FORBIDDEN_NODE_TYPES = (
    exp.Insert,
    exp.Update,
    exp.Delete,
    exp.Drop,
    exp.Alter,
    exp.Create,
    exp.Command,
    exp.Merge,
    exp.Commit,
    exp.Rollback,
    exp.Transaction,
    exp.Grant,
    exp.Revoke,
    exp.Copy,
    exp.Pragma,
    exp.Set,
    exp.Use,
    exp.Attach,
    exp.Detach,
)


@dataclass(frozen=True)
class ValidatedSQL:
    """Canonicalized safe SELECT SQL and referenced allowed table names."""

    sql: str
    referenced_tables: tuple[str, ...]
    applied_limit: int


def validate_read_only_sql(
    raw_sql: str,
    *,
    allowed_tables: set[str],
    max_rows: int = 200,
) -> ValidatedSQL:
    """Parse SQL with sqlglot, enforce read-only SELECT + table whitelist + LIMIT."""
    candidate = raw_sql.strip().rstrip(";").strip()
    if not candidate:
        raise SQLValidationError("SQL query is empty", code="empty_sql")

    try:
        statements = sqlglot.parse(candidate, read="duckdb")
    except sqlglot.errors.ParseError as exc:
        raise SQLValidationError(f"SQL syntax error: {exc}", code="sql_syntax_error") from exc

    if len(statements) != 1 or statements[0] is None:
        raise SQLValidationError(
            "Exactly one SQL statement is permitted", code="multiple_statements_forbidden"
        )

    tree = statements[0]

    # Reject any non-SELECT root (including CTEs wrapped around DML/DDL)
    if not isinstance(tree, (exp.Select, exp.Union, exp.With)):
        raise SQLValidationError(
            f"Only read-only SELECT queries are allowed (got {type(tree).__name__})",
            code="write_operation_forbidden",
        )

    for node in tree.walk():
        if isinstance(node, FORBIDDEN_NODE_TYPES):
            raise SQLValidationError(
                f"Forbidden SQL operation: {type(node).__name__}",
                code="forbidden_sql_operation",
            )
        if isinstance(node, (exp.Anonymous, exp.Func)):
            func_name = (
                node.name.lower()
                if isinstance(node, exp.Anonymous)
                else node.sql_name().lower()
            )
            if func_name in FORBIDDEN_FUNCTIONS:
                raise SQLValidationError(
                    f"Forbidden DuckDB function '{func_name}'",
                    code="forbidden_sql_function",
                )

    # Collect CTE alias names so WITH cte AS (...) FROM cte is permitted
    cte_names: set[str] = set()
    for cte in tree.find_all(exp.CTE):
        alias = cte.alias_or_name
        if alias:
            cte_names.add(alias.lower())

    normalized_allowed = {t.lower(): t for t in allowed_tables}
    referenced: list[str] = []

    for table in tree.find_all(exp.Table):
        if table.catalog or table.db:
            raise SQLValidationError(
                "Cross-schema or external catalog references are forbidden",
                code="unauthorized_schema",
            )
        tbl_name = table.name
        if not tbl_name:
            continue
        lower_name = tbl_name.lower()
        if lower_name in cte_names:
            continue
        if lower_name not in normalized_allowed:
            raise SQLValidationError(
                f"Table '{tbl_name}' is not in the organization's authorized datasets",
                code="unauthorized_table",
            )
        canonical_name = normalized_allowed[lower_name]
        if canonical_name not in referenced:
            referenced.append(canonical_name)

    if not referenced:
        raise SQLValidationError(
            "Query must reference at least one authorized dataset table",
            code="no_table_referenced",
        )

    # Enforce/clamp LIMIT on the outer query node
    limit_node = tree.args.get("limit")
    applied_limit = max_rows
    if isinstance(limit_node, exp.Limit) and isinstance(limit_node.expression, exp.Literal):
        try:
            requested = int(limit_node.expression.this)
            if 1 <= requested <= max_rows:
                applied_limit = requested
        except ValueError:
            pass
    tree.set("limit", exp.Limit(expression=exp.Literal.number(applied_limit)))

    canonical_sql = tree.sql(dialect="duckdb", comments=False)
    return ValidatedSQL(
        sql=canonical_sql,
        referenced_tables=tuple(referenced),
        applied_limit=applied_limit,
    )
