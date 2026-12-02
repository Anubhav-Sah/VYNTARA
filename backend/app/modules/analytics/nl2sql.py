"""Natural-language-to-SQL generation with AST validation and single-turn repair."""

import json
import re

from app.core.config import get_settings
from app.core.exceptions import AppError
from app.infrastructure.llm import LLMMessage, LLMProvider
from app.modules.analytics.duckdb_executor import QueryExecutionResult, execute_validated_query
from app.modules.analytics.schema_discovery import DiscoveredDataset, format_schemas_for_prompt
from app.modules.analytics.sql_validator import SQLValidationError, validate_read_only_sql

_SQL_FENCE_RE = re.compile(r"```(?:sql)?\s*(.*?)```", re.IGNORECASE | re.DOTALL)
_JSON_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)```", re.IGNORECASE | re.DOTALL)


def _extract_sql_from_llm(raw_output: str) -> str:
    text = raw_output.strip()
    json_match = _JSON_FENCE_RE.search(text)
    candidate_json = json_match.group(1).strip() if json_match else text
    if candidate_json.startswith("{"):
        try:
            parsed = json.loads(candidate_json)
            if isinstance(parsed, dict) and parsed.get("sql"):
                return str(parsed["sql"]).strip()
        except ValueError:
            pass

    sql_match = _SQL_FENCE_RE.search(text)
    if sql_match:
        return sql_match.group(1).strip()
    return text


async def run_natural_language_sql(
    *,
    question: str,
    datasets: list[DiscoveredDataset],
    llm_provider: LLMProvider,
) -> QueryExecutionResult:
    """Generate DuckDB SQL from natural language, validate via AST, and execute read-only."""
    if not datasets:
        raise AppError(
            "No structured datasets are available for this organization.",
            status_code=404,
            code="no_datasets_available",
        )

    settings = get_settings()
    allowed_tables = {ds.table_name for ds in datasets}
    schema_text = format_schemas_for_prompt(datasets)

    system_prompt = (
        "You are a senior data engineer writing read-only DuckDB SQL.\n"
        "Rules:\n"
        "1. Output ONLY a JSON object with keys `sql` and `chart_title` (no markdown prose).\n"
        "2. Write a single DuckDB SELECT query using ONLY the listed tables and columns.\n"
        "3. Never write INSERT, UPDATE, DELETE, DROP, ALTER, PRAGMA, or file-reading functions.\n"
        f"4. Always bound results with `LIMIT {settings.analytics_max_rows}` or fewer.\n\n"
        f"Available Datasets:\n{schema_text}"
    )

    messages: list[LLMMessage] = [
        LLMMessage(role="system", content=system_prompt),
        LLMMessage(role="user", content=question),
    ]

    last_error: SQLValidationError | None = None
    for attempt in range(2):
        response = await llm_provider.generate(messages, temperature=0.0)
        proposed_sql = _extract_sql_from_llm(response.content)
        chart_title = "Analytical Result"
        try:
            clean_json = _JSON_FENCE_RE.sub(r"\1", response.content).strip()
            if clean_json.startswith("{"):
                parsed = json.loads(clean_json)
                if isinstance(parsed, dict) and parsed.get("chart_title"):
                    chart_title = str(parsed["chart_title"])[:80]
        except ValueError:
            pass

        try:
            validated = validate_read_only_sql(
                proposed_sql,
                allowed_tables=allowed_tables,
                max_rows=settings.analytics_max_rows,
            )
            return execute_validated_query(validated, datasets, chart_title=chart_title)
        except SQLValidationError as exc:
            last_error = exc
            if attempt == 0:
                messages.append(LLMMessage(role="assistant", content=response.content))
                messages.append(
                    LLMMessage(
                        role="user",
                        content=(
                            f"Your SQL failed validation ({exc.message}). "
                            "Return corrected JSON with a valid read-only DuckDB SELECT query "
                            "referencing only the allowed table names."
                        ),
                    )
                )

    assert last_error is not None
    raise last_error
