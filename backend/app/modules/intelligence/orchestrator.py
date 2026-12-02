"""AI Orchestrator coordinating RAG retrieval and read-only DuckDB analytics."""

from dataclasses import asdict, dataclass
import uuid

from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.infrastructure.embeddings import EmbeddingProvider
from app.infrastructure.llm import LLMProvider
from app.modules.analytics.duckdb_executor import QueryExecutionResult
from app.modules.analytics.nl2sql import run_natural_language_sql
from app.modules.analytics.schema_discovery import discover_organization_datasets
from app.modules.chat.context_builder import build_citations
from app.modules.documents.schemas import RetrievedChunkResponse
from app.modules.documents.service import has_indexed_documents, search_documents
from app.modules.intelligence.classifier import QueryIntent, classify_query_intent


@dataclass(frozen=True)
class OrchestratedEvidence:
    """Grounded evidence assembled before generating the final user response."""

    intent: QueryIntent
    retrieved_chunks: list[RetrievedChunkResponse]
    citations: list[dict]
    analytics: dict | None
    analytics_error: str | None
    has_indexed_docs: bool


def serialize_analytics_result(result: QueryExecutionResult) -> dict:
    """Convert QueryExecutionResult into JSON-serializable metadata for API and persistence."""
    return {
        "executed_sql": result.executed_sql,
        "columns": result.columns,
        "rows": result.rows,
        "row_count": result.row_count,
        "datasets_used": result.datasets_used,
        "chart_spec": asdict(result.chart_spec) if result.chart_spec else None,
        "warnings": result.warnings,
    }


async def gather_orchestrated_evidence(
    db: Session,
    *,
    organization_id: uuid.UUID,
    question: str,
    llm_provider: LLMProvider,
    embedding_provider: EmbeddingProvider | None = None,
    dataset_ids: list[uuid.UUID] | None = None,
    include_documents: bool = True,
) -> OrchestratedEvidence:
    """Route a question across Document RAG and/or Structured DuckDB SQL."""
    datasets = discover_organization_datasets(db, organization_id, dataset_ids=dataset_ids)
    has_docs = include_documents and has_indexed_documents(db, organization_id)

    intent = classify_query_intent(
        question,
        has_datasets=bool(datasets),
        has_documents=has_docs,
    )

    retrieved_chunks: list[RetrievedChunkResponse] = []
    citations: list[dict] = []
    if intent in {QueryIntent.DOCUMENT, QueryIntent.MIXED} and has_docs:
        retrieved_chunks = search_documents(
            db,
            organization_id=organization_id,
            query=question,
            embedding_provider=embedding_provider,
        )
        citations = [c.model_dump(mode="json") for c in build_citations(retrieved_chunks)]

    analytics_payload: dict | None = None
    analytics_error: str | None = None
    if intent in {QueryIntent.STRUCTURED, QueryIntent.MIXED} and datasets:
        try:
            exec_res = await run_natural_language_sql(
                question=question,
                datasets=datasets,
                llm_provider=llm_provider,
            )
            analytics_payload = serialize_analytics_result(exec_res)
        except AppError as exc:
            analytics_error = exc.message

    return OrchestratedEvidence(
        intent=intent,
        retrieved_chunks=retrieved_chunks,
        citations=citations,
        analytics=analytics_payload,
        analytics_error=analytics_error,
        has_indexed_docs=has_docs,
    )
