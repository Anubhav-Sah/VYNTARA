"""Pydantic schemas for conversations and messages."""

from datetime import datetime
from typing import Any
import uuid

from pydantic import BaseModel, ConfigDict, Field

from app.modules.chat.models import MessageRole


class ConversationCreate(BaseModel):
    """Create a new conversation inside an organization."""

    title: str = Field(default="New Conversation", min_length=1, max_length=255)
    is_shared: bool = False


class ConversationUpdate(BaseModel):
    """Rename or toggle sharing on an existing conversation."""

    title: str | None = Field(default=None, min_length=1, max_length=255)
    is_shared: bool | None = None


class ConversationResponse(BaseModel):
    """Conversation metadata DTO."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    created_by: uuid.UUID | None
    title: str
    is_shared: bool
    created_at: datetime
    updated_at: datetime


class MessageCreate(BaseModel):
    """Send a user message in a conversation."""

    content: str = Field(min_length=1, max_length=16000)


class MessageResponse(BaseModel):
    """Persisted message DTO."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    conversation_id: uuid.UUID
    user_id: uuid.UUID | None
    role: MessageRole
    content: str
    metadata_json: dict[str, Any]
    created_at: datetime


class SendMessageResponse(BaseModel):
    """Non-streaming chat turn response containing both persisted messages."""

    user_message: MessageResponse
    assistant_message: MessageResponse


class LLMStatusResponse(BaseModel):
    """Configured model server connectivity status."""

    provider: str
    model: str
    healthy: bool
    detail: str
