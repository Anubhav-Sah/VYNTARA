"""Pydantic schemas for Document Intelligence (RAG) search and citations."""

from datetime import datetime
from typing import Any
import uuid

from pydantic import BaseModel, ConfigDict, Field


class DocumentSummaryResponse(BaseModel):
    """Uploaded document asset enriched with vector chunk indexing stats."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    data_source_id: uuid.UUID
    original_filename: str
    file_type: str
    file_size_bytes: int
    version: int
    chunk_count: int
    metadata_json: dict[str, Any]
    created_at: datetime


class DocumentSearchRequest(BaseModel):
    """Semantic + metadata-filtered document retrieval query."""

    query: str = Field(min_length=2, max_length=2000)
    top_k: int = Field(default=5, ge=1, le=20)
    data_source_id: uuid.UUID | None = None
    data_asset_id: uuid.UUID | None = None
    file_types: list[str] | None = None


class RetrievedChunkResponse(BaseModel):
    """Ranked retrieved document passage with similarity and citation metadata."""

    chunk_id: uuid.UUID
    data_asset_id: uuid.UUID
    data_source_id: uuid.UUID
    filename: str
    file_type: str
    chunk_index: int
    page_number: int | None
    content: str
    semantic_score: float
    rerank_score: float


class DocumentSearchResponse(BaseModel):
    """Semantic search results payload."""

    query: str
    results: list[RetrievedChunkResponse]


class CitationReference(BaseModel):
    """Structured citation attached to an assistant chat message."""

    index: int
    data_asset_id: str
    filename: str
    page_number: int | None = None
    chunk_index: int
    score: float
    excerpt: str
