"""Builds bounded, organization-aware LLM message context from conversation history."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.infrastructure.llm.base import LLMMessage
from app.modules.chat.models import Message, MessageRole
from app.modules.data_sources.models import DataAsset
from app.modules.datasets.models import Dataset
from app.modules.organizations.models import Organization

MAX_HISTORY_MESSAGES = 20


def build_conversation_context(
    db: Session,
    *,
    organization: Organization,
    conversation_id,
    latest_user_prompt: str | None = None,
) -> list[LLMMessage]:
    """Assemble system instructions, org data inventory summary, and recent chat turns."""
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

    system_prompt = (
        f"You are Vyntara, the Enterprise Intelligence Assistant for '{organization.name}'.\n"
        "Core operating rules:\n"
        "1. Never fabricate company numbers, SQL outputs, or document citations.\n"
        "2. Distinguish verified observations from hypotheses and clearly state limitations "
        "when direct dataset or document retrieval is not attached.\n"
        "3. Automated document RAG and DuckDB SQL execution tools are scheduled for upcoming "
        "milestones; in this foundation chat stage, only answer from verified conversation context "
        "or general reasoning while transparently stating what company data is needed.\n\n"
        "Organization Data Hub inventory:\n"
        + "\n".join(inventory_lines)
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
