"""Builds bounded, organization-aware LLM message context with RAG evidence."""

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


def build_conversation_context(
    db: Session,
    *,
    organization: Organization,
    conversation_id,
    latest_user_prompt: str | None = None,
    retrieved_chunks: list[RetrievedChunkResponse] | None = None,
    has_indexed_docs: bool = False,
) -> list[LLMMessage]:
    """Assemble system instructions, org inventory, RAG evidence, and chat history."""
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

    evidence_section = ""
    if retrieved_chunks:
        passages: list[str] = []
        for idx, chunk in enumerate(retrieved_chunks, start=1):
            page_label = f", page {chunk.page_number}" if chunk.page_number else ""
            passages.append(
                f"[{idx}] Source: {chunk.filename}{page_label} (score: {chunk.rerank_score:.2f})\n"
                f"{chunk.content}"
            )
        evidence_section = (
            "\n\nRetrieved Company Document Evidence:\n"
            + "\n\n".join(passages)
            + "\n\nGrounding rules:\n"
            "- Base document answers strictly on the numbered evidence passages above and cite them inline like [1], [2].\n"
            "- If the passages above do not contain enough evidence to answer the question, state clearly what is missing instead of guessing."
        )
    elif has_indexed_docs:
        evidence_section = (
            "\n\nDocument Retrieval Status:\n"
            "- Semantic search across the organization's indexed documents found no passages meeting the relevance threshold for this query.\n"
            "- If the user is asking about company documents, clearly state that insufficient relevant evidence was found in the uploaded documents rather than fabricating information."
        )

    system_prompt = (
        f"You are Vyntara, the Enterprise Intelligence Assistant for '{organization.name}'.\n"
        "Core operating rules:\n"
        "1. Never fabricate company numbers, SQL outputs, or document citations.\n"
        "2. Distinguish verified observations from hypotheses and clearly state limitations "
        "when evidence is unavailable.\n"
        "3. Structured DuckDB SQL analytics are scheduled for Milestone 5; document RAG retrieval "
        "is active when company documents are indexed.\n\n"
        "Organization Data Hub inventory:\n"
        + "\n".join(inventory_lines)
        + evidence_section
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
