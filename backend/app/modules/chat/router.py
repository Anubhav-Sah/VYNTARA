"""Universal Company Chat API routes (conversations, history, and SSE streaming)."""

import uuid

from fastapi import APIRouter, Depends, Response, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.api.dependencies import (
    TenantContext,
    get_current_user,
    get_db,
    require_permission,
)
from app.infrastructure.embeddings import EmbeddingProvider, get_embedding_provider
from app.infrastructure.llm import LLMProvider, get_llm_provider
from app.modules.auth.models import User
from app.modules.chat import service
from app.modules.chat.schemas import (
    ConversationCreate,
    ConversationResponse,
    ConversationUpdate,
    LLMStatusResponse,
    MessageCreate,
    MessageResponse,
    SendMessageResponse,
)
from app.modules.members.permissions import Permission

org_conversations_router = APIRouter(
    prefix="/organizations/{organization_id}/conversations", tags=["chat"]
)
conversations_router = APIRouter(prefix="/conversations", tags=["chat"])
llm_router = APIRouter(prefix="/llm", tags=["chat"])


@llm_router.get("/status", response_model=LLMStatusResponse)
async def get_llm_status(
    _: User = Depends(get_current_user),
    llm_provider: LLMProvider = Depends(get_llm_provider),
) -> LLMStatusResponse:
    """Report connectivity status of the configured self-hosted LLM server."""
    healthy, detail = await llm_provider.health_check()
    return LLMStatusResponse(
        provider=llm_provider.provider_name,
        model=llm_provider.model_name,
        healthy=healthy,
        detail=detail,
    )


@org_conversations_router.post(
    "",
    response_model=ConversationResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_org_conversation(
    payload: ConversationCreate,
    tenant: TenantContext = Depends(require_permission(Permission.CONVERSATIONS_ACCESS)),
    db: Session = Depends(get_db),
) -> ConversationResponse:
    """Create a new conversation within the organization."""
    return service.create_conversation(db, tenant, payload)


@org_conversations_router.get("", response_model=list[ConversationResponse])
def list_org_conversations(
    tenant: TenantContext = Depends(require_permission(Permission.CONVERSATIONS_ACCESS)),
    db: Session = Depends(get_db),
) -> list[ConversationResponse]:
    """List conversations visible to the current user in the organization."""
    return service.list_conversations(db, tenant)


@conversations_router.get("/{conversation_id}", response_model=ConversationResponse)
def get_conversation(
    conversation_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ConversationResponse:
    """Fetch metadata for an accessible conversation."""
    conversation, _ = service.resolve_conversation_tenant(db, conversation_id, current_user)
    return ConversationResponse.model_validate(conversation)


@conversations_router.patch("/{conversation_id}", response_model=ConversationResponse)
def rename_or_share_conversation(
    conversation_id: uuid.UUID,
    payload: ConversationUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ConversationResponse:
    """Rename or update sharing permissions on a conversation."""
    conversation, _ = service.resolve_conversation_tenant(
        db, conversation_id, current_user, require_manage=True
    )
    return service.update_conversation(db, conversation, payload)


@conversations_router.delete("/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_conversation(
    conversation_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    """Delete a conversation and its messages."""
    conversation, _ = service.resolve_conversation_tenant(
        db, conversation_id, current_user, require_manage=True
    )
    service.delete_conversation(db, conversation)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@conversations_router.get("/{conversation_id}/messages", response_model=list[MessageResponse])
def get_conversation_messages(
    conversation_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[MessageResponse]:
    """Retrieve message history for an accessible conversation."""
    conversation, _ = service.resolve_conversation_tenant(db, conversation_id, current_user)
    return service.list_messages(db, conversation)


@conversations_router.post("/{conversation_id}/messages", response_model=SendMessageResponse)
async def post_conversation_message(
    conversation_id: uuid.UUID,
    payload: MessageCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    llm_provider: LLMProvider = Depends(get_llm_provider),
    embedding_provider: EmbeddingProvider = Depends(get_embedding_provider),
) -> SendMessageResponse:
    """Send a message and wait for the complete LLM response."""
    conversation, tenant = service.resolve_conversation_tenant(db, conversation_id, current_user)
    return await service.send_message(
        db,
        conversation=conversation,
        tenant=tenant,
        content=payload.content,
        llm_provider=llm_provider,
        embedding_provider=embedding_provider,
    )


@conversations_router.post("/{conversation_id}/messages/stream")
async def stream_conversation_message(
    conversation_id: uuid.UUID,
    payload: MessageCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    llm_provider: LLMProvider = Depends(get_llm_provider),
    embedding_provider: EmbeddingProvider = Depends(get_embedding_provider),
) -> StreamingResponse:
    """Send a message and stream the assistant response via Server-Sent Events (SSE)."""
    conversation, tenant = service.resolve_conversation_tenant(db, conversation_id, current_user)
    user_dto, llm_messages, extra_meta, org_id, conv_id, user_id = await service.prepare_stream_turn(
        db,
        conversation=conversation,
        tenant=tenant,
        content=payload.content,
        llm_provider=llm_provider,
        embedding_provider=embedding_provider,
    )

    return StreamingResponse(
        service.stream_assistant_sse(
            user_dto=user_dto,
            llm_messages=llm_messages,
            extra_meta=extra_meta,
            organization_id=org_id,
            conversation_id=conv_id,
            user_id=user_id,
            llm_provider=llm_provider,
        ),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )
