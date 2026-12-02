"""Conversation lifecycle, message persistence, and streaming orchestration services."""

from collections.abc import AsyncIterator
from datetime import datetime, timezone
import json
import uuid

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.api.dependencies import TenantContext, get_tenant_context
from app.core.database import SessionLocal, set_rls_context
from app.core.exceptions import ForbiddenError, NotFoundError
from app.infrastructure.embeddings import EmbeddingProvider
from app.infrastructure.llm import LLMMessage, LLMProvider, LLMProviderError
from app.modules.auth.models import User
from app.modules.chat.context_builder import build_conversation_context
from app.modules.chat.models import Conversation, Message, MessageRole
from app.modules.chat.schemas import (
    ConversationCreate,
    ConversationResponse,
    ConversationUpdate,
    MessageResponse,
    SendMessageResponse,
)
from app.modules.intelligence.orchestrator import gather_orchestrated_evidence
from app.modules.members.permissions import Permission


def _format_sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


def _derive_title(prompt: str) -> str:
    first_line = " ".join(prompt.strip().split())
    if len(first_line) <= 60:
        return first_line or "New Conversation"
    return f"{first_line[:57]}..."


def resolve_conversation_tenant(
    db: Session,
    conversation_id: uuid.UUID,
    current_user: User,
    *,
    require_manage: bool = False,
) -> tuple[Conversation, TenantContext]:
    """Load a conversation safely under RLS, verify org permission, and enforce sharing."""
    set_rls_context(db, org_id=None, user_id=current_user.id)
    conversation = db.scalar(select(Conversation).where(Conversation.id == conversation_id))
    if conversation is None:
        raise NotFoundError("Conversation not found", code="conversation_not_found")

    tenant = get_tenant_context(conversation.organization_id, current_user=current_user, db=db)
    if Permission.CONVERSATIONS_ACCESS not in tenant.permissions:
        raise ForbiddenError("Role lacks conversation access permission", code="insufficient_permissions")

    is_creator = conversation.created_by == current_user.id
    if require_manage:
        if not is_creator and Permission.ORG_MANAGE not in tenant.permissions:
            raise ForbiddenError(
                "Only the conversation creator or an organization admin can modify this conversation",
                code="conversation_modify_denied",
            )
    else:
        if not is_creator and not conversation.is_shared:
            raise NotFoundError("Conversation not found", code="conversation_not_found")

    return conversation, tenant


def create_conversation(
    db: Session, tenant: TenantContext, payload: ConversationCreate
) -> ConversationResponse:
    """Create a new conversation inside the verified organization."""
    conversation = Conversation(
        organization_id=tenant.organization.id,
        created_by=tenant.user.id,
        title=payload.title.strip(),
        is_shared=payload.is_shared,
    )
    db.add(conversation)
    db.flush()
    dto = ConversationResponse.model_validate(conversation)
    db.commit()
    return dto


def list_conversations(db: Session, tenant: TenantContext) -> list[ConversationResponse]:
    """List conversations visible to the current user (own + organization-shared)."""
    conversations = db.scalars(
        select(Conversation)
        .where(
            Conversation.organization_id == tenant.organization.id,
            or_(
                Conversation.created_by == tenant.user.id,
                Conversation.is_shared.is_(True),
            ),
        )
        .order_by(Conversation.updated_at.desc())
    ).all()
    return [ConversationResponse.model_validate(c) for c in conversations]


def update_conversation(
    db: Session, conversation: Conversation, payload: ConversationUpdate
) -> ConversationResponse:
    """Rename or update sharing settings on a conversation."""
    if payload.title is not None:
        conversation.title = payload.title.strip()
    if payload.is_shared is not None:
        conversation.is_shared = payload.is_shared
    conversation.updated_at = datetime.now(timezone.utc)
    db.flush()
    dto = ConversationResponse.model_validate(conversation)
    db.commit()
    return dto


def delete_conversation(db: Session, conversation: Conversation) -> None:
    """Delete a conversation and its messages."""
    db.delete(conversation)
    db.commit()


def list_messages(db: Session, conversation: Conversation) -> list[MessageResponse]:
    """Return ordered messages for a verified conversation."""
    msgs = db.scalars(
        select(Message)
        .where(Message.conversation_id == conversation.id)
        .order_by(Message.created_at.asc())
    ).all()
    return [MessageResponse.model_validate(m) for m in msgs]


async def _persist_user_turn(
    db: Session,
    *,
    conversation: Conversation,
    tenant: TenantContext,
    content: str,
    llm_provider: LLMProvider,
    embedding_provider: EmbeddingProvider | None = None,
) -> tuple[MessageResponse, list[LLMMessage], dict]:
    """Run orchestrated RAG/SQL retrieval, build context, persist user message, and commit."""
    evidence = await gather_orchestrated_evidence(
        db,
        organization_id=tenant.organization.id,
        question=content,
        llm_provider=llm_provider,
        embedding_provider=embedding_provider,
        tenant=tenant,
        conversation_id=conversation.id,
    )

    llm_messages = build_conversation_context(
        db,
        organization=tenant.organization,
        conversation_id=conversation.id,
        latest_user_prompt=content,
        retrieved_chunks=evidence.retrieved_chunks,
        has_indexed_docs=evidence.has_indexed_docs,
        analytics=evidence.analytics,
        analytics_error=evidence.analytics_error,
        investigation=evidence.investigation,
    )

    user_msg = Message(
        organization_id=tenant.organization.id,
        conversation_id=conversation.id,
        user_id=tenant.user.id,
        role=MessageRole.USER.value,
        content=content,
        metadata_json={},
    )
    db.add(user_msg)
    if conversation.title == "New Conversation":
        conversation.title = _derive_title(content)
    conversation.updated_at = datetime.now(timezone.utc)
    db.flush()

    user_dto = MessageResponse.model_validate(user_msg)
    db.commit()

    assistant_extra_meta = {
        "intent": evidence.intent.value,
        "citations": evidence.citations,
        "analytics": evidence.analytics,
        "investigation": evidence.investigation,
    }
    if evidence.analytics_error:
        assistant_extra_meta["analytics_error"] = evidence.analytics_error

    return user_dto, llm_messages, assistant_extra_meta


async def send_message(
    db: Session,
    *,
    conversation: Conversation,
    tenant: TenantContext,
    content: str,
    llm_provider: LLMProvider,
    embedding_provider: EmbeddingProvider | None = None,
) -> SendMessageResponse:
    """Persist user message, invoke LLM adapter with RAG/SQL evidence, and persist reply."""
    clean_content = content.strip()
    org_id = tenant.organization.id
    conv_id = conversation.id
    user_id = tenant.user.id

    user_dto, llm_messages, extra_meta = await _persist_user_turn(
        db,
        conversation=conversation,
        tenant=tenant,
        content=clean_content,
        llm_provider=llm_provider,
        embedding_provider=embedding_provider,
    )

    response = await llm_provider.generate(llm_messages)

    set_rls_context(db, org_id=org_id, user_id=user_id)
    conv = db.scalar(select(Conversation).where(Conversation.id == conv_id))
    assistant_msg = Message(
        organization_id=org_id,
        conversation_id=conv_id,
        user_id=None,
        role=MessageRole.ASSISTANT.value,
        content=response.content,
        metadata_json={
            "provider": response.provider,
            "model": response.model,
            "usage": response.usage,
            **extra_meta,
        },
    )
    db.add(assistant_msg)
    if conv is not None:
        conv.updated_at = datetime.now(timezone.utc)
    db.flush()
    assistant_dto = MessageResponse.model_validate(assistant_msg)
    db.commit()

    return SendMessageResponse(user_message=user_dto, assistant_message=assistant_dto)


async def prepare_stream_turn(
    db: Session,
    *,
    conversation: Conversation,
    tenant: TenantContext,
    content: str,
    llm_provider: LLMProvider,
    embedding_provider: EmbeddingProvider | None = None,
) -> tuple[MessageResponse, list[LLMMessage], dict, uuid.UUID, uuid.UUID, uuid.UUID]:
    """Persist the user turn and retrieve RAG/SQL evidence before opening an SSE stream."""
    clean_content = content.strip()
    user_dto, llm_messages, extra_meta = await _persist_user_turn(
        db,
        conversation=conversation,
        tenant=tenant,
        content=clean_content,
        llm_provider=llm_provider,
        embedding_provider=embedding_provider,
    )
    return (
        user_dto,
        llm_messages,
        extra_meta,
        tenant.organization.id,
        conversation.id,
        tenant.user.id,
    )


async def stream_assistant_sse(
    *,
    user_dto: MessageResponse,
    llm_messages: list[LLMMessage],
    extra_meta: dict,
    organization_id: uuid.UUID,
    conversation_id: uuid.UUID,
    user_id: uuid.UUID,
    llm_provider: LLMProvider,
) -> AsyncIterator[str]:
    """Stream SSE events from the LLM adapter and persist the final assistant message."""
    yield _format_sse("user_message", user_dto.model_dump(mode="json"))

    chunks: list[str] = []
    try:
        async for delta in llm_provider.stream(llm_messages):
            chunks.append(delta)
            yield _format_sse("token", {"delta": delta})
    except LLMProviderError as exc:
        yield _format_sse("error", {"code": exc.code, "message": exc.message})
        return
    except Exception as exc:
        yield _format_sse("error", {"code": "stream_error", "message": str(exc)})
        return

    full_text = "".join(chunks)
    with SessionLocal() as db:
        set_rls_context(db, org_id=organization_id, user_id=user_id)
        conv = db.scalar(select(Conversation).where(Conversation.id == conversation_id))
        assistant_msg = Message(
            organization_id=organization_id,
            conversation_id=conversation_id,
            user_id=None,
            role=MessageRole.ASSISTANT.value,
            content=full_text,
            metadata_json={
                "provider": llm_provider.provider_name,
                "model": llm_provider.model_name,
                **extra_meta,
            },
        )
        db.add(assistant_msg)
        if conv is not None:
            conv.updated_at = datetime.now(timezone.utc)
        db.flush()
        assistant_dto = MessageResponse.model_validate(assistant_msg)
        db.commit()

    yield _format_sse("done", {"assistant_message": assistant_dto.model_dump(mode="json")})
