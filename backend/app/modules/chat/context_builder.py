"""Builds bounded, organization-aware LLM message context with RAG and SQL evidence."""

import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.infrastructure.llm.base import LLMMessage
from app.modules.chat.models import Message, MessageRole
from app.modules.data_sources.models import DataAsset
from app.modules.datasets.models import Dataset
from app.modules.documents.schemas import CitationReference, RetrievedChunkResponse
from app.modules.organizations.models import Organization

MAX_HISTORY_MESSAGES = 20


def build_citations(chunks: list[RetrievedChunkResponse]) -> list[CitationReference]:
    """Convert retrieved document passages into structured, numbered citations."""
    citations: list[CitationReference] = []
    for idx, chunk in enumerate(chunks, start=1):
        excerpt = chunk.content.strip()
        if len(excerpt) > 260:
            excerpt = f"{excerpt[:257]}..."
        citations.append(
            CitationReference(
                index=idx,
                data_asset_id=str(chunk.data_asset_id),
                filename=chunk.filename,
                page_number=chunk.page_number,
                chunk_index=chunk.chunk_index,
                score=chunk.rerank_score,
                excerpt=excerpt,
            )
        )
    return citations


def format_rag_evidence(
    retrieved_chunks: list[RetrievedChunkResponse] | None,
    *,
    has_indexed_docs: bool = False,
) -> str:
    """Format retrieved document passages or insufficient-evidence instructions."""
    if retrieved_chunks:
        passages: list[str] = []
        for idx, chunk in enumerate(retrieved_chunks, start=1):
            page_label = f", page {chunk.page_number}" if chunk.page_number else ""
            passages.append(
                f"[{idx}] Source: {chunk.filename}{page_label} (score: {chunk.rerank_score:.2f})\n"
                f"{chunk.content}"
            )
        return (
            "\n\nRetrieved Company Document Evidence:\n"
            + "\n\n".join(passages)
            + "\n\nDocument grounding rules:\n"
            "- Cite supporting passages inline like [1], [2].\n"
            "- If passages lack enough evidence, state clearly what is missing."
        )
    if has_indexed_docs:
        return (
            "\n\nDocument Retrieval Status:\n"
            "- Semantic search across indexed documents found no passages meeting the relevance threshold.\n"
            "- State clearly if document evidence is insufficient rather than fabricating."
        )
    return ""


def format_analytics_evidence(
    analytics: dict | None,
    *,
    analytics_error: str | None = None,
) -> str:
    """Format verified read-only DuckDB query results for explanation by the LLM."""
    if analytics:
        preview_rows = analytics.get("rows", [])[:50]
        rows_json = json.dumps(preview_rows, default=str)
        datasets_used = ", ".join(
            f"{d['name']} (table `{d['table_name']}` v{d['version']})"
            for d in analytics.get("datasets_used", [])
        )
        return (
            "\n\nVerified Structured Data Query Output (Read-Only DuckDB):\n"
            f"- Datasets queried: {datasets_used}\n"
            f"- Executed SQL: {analytics.get('executed_sql')}\n"
            f"- Row count returned: {analytics.get('row_count')}\n"
            f"- Columns: {analytics.get('columns')}\n"
            f"- Verified Rows (JSON): {rows_json}\n\n"
            "Numerical grounding rules:\n"
            "- Report ONLY exact verified figures from the Verified Rows above.\n"
            "- Explain how the calculation works and note any warnings or limitations."
        )
    if analytics_error:
        return (
            "\n\nStructured Analytics Status:\n"
            f"- Automated SQL execution could not be completed: {analytics_error}\n"
            "- Do NOT guess or fabricate numerical figures."
        )
    return ""


def format_investigation_evidence(investigation: dict | None) -> str:
    """Format empirical root-cause findings for grounded chat explanation."""
    if not investigation:
        return ""
    return (
        "\n\nVerified Root-Cause Investigation Findings:\n"
        f"{json.dumps(investigation, default=str)}\n\n"
        "Root-cause communication rules:\n"
        "- Separate verified numerical observations from candidate hypotheses.\n"
        "- Present both supporting and contradicting evidence and evidence strength.\n"
        "- Never state correlation as confirmed causation; highlight limitations honestly."
    )


def build_conversation_context(
    db: Session,
    *,
    organization: Organization,
    conversation_id,
    latest_user_prompt: str | None = None,
    retrieved_chunks: list[RetrievedChunkResponse] | None = None,
    has_indexed_docs: bool = False,
    analytics: dict | None = None,
    analytics_error: str | None = None,
    investigation: dict | None = None,
) -> list[LLMMessage]:
    """Assemble system instructions, org inventory, RAG/SQL evidence, and chat history."""
    datasets = db.scalars(
        select(Dataset)
        .where(Dataset.organization_id == organization.id)
        .order_by(Dataset.created_at.desc())
        .limit(10)
    ).all()
    documents = db.scalars(
        select(DataAsset)
        .where(
            DataAsset.organization_id == organization.id,
            DataAsset.asset_kind == "document",
        )
        .order_by(DataAsset.created_at.desc())
        .limit(10)
    ).all()

    inventory_lines: list[str] = []
    if datasets:
        ds_summary = ", ".join(
            f"{ds.name} ({ds.row_count} rows, {ds.column_count} cols)" for ds in datasets
        )
        inventory_lines.append(f"- Structured datasets registered: {ds_summary}")
    if documents:
        doc_summary = ", ".join(doc.original_filename for doc in documents)
        inventory_lines.append(f"- Unstructured documents registered: {doc_summary}")
    if not inventory_lines:
        inventory_lines.append("- No datasets or documents have been uploaded yet.")

    rag_section = format_rag_evidence(retrieved_chunks, has_indexed_docs=has_indexed_docs)
    sql_section = format_analytics_evidence(analytics, analytics_error=analytics_error)
    inv_section = format_investigation_evidence(investigation)

    system_prompt = (
        f"You are Vyntara, the Enterprise Intelligence Assistant for '{organization.name}'.\n"
        "Core operating rules:\n"
        "1. Never fabricate company numbers, SQL outputs, or document citations.\n"
        "2. Distinguish verified observations from hypotheses and clearly state limitations "
        "when evidence is unavailable.\n"
        "3. Document RAG, read-only DuckDB SQL Analytics, and Root-Cause Investigation are active.\n\n"
        "Organization Data Hub inventory:\n"
        + "\n".join(inventory_lines)
        + inv_section
        + sql_section
        + rag_section
    )

    messages: list[LLMMessage] = [LLMMessage(role="system", content=system_prompt)]

    history = list(
        db.scalars(
            select(Message)
            .where(Message.conversation_id == conversation_id)
            .order_by(Message.created_at.desc())
            .limit(MAX_HISTORY_MESSAGES)
        ).all()
    )
    history.reverse()

    for msg in history:
        if msg.role in {MessageRole.USER.value, MessageRole.ASSISTANT.value}:
            messages.append(LLMMessage(role=msg.role, content=msg.content))  # type: ignore[arg-type]

    if latest_user_prompt is not None:
        messages.append(LLMMessage(role="user", content=latest_user_prompt))

    return messages
