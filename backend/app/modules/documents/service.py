"""Document chunk indexing, pgvector semantic retrieval, metadata filtering, and reranking."""

import re
import uuid

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.api.dependencies import TenantContext
from app.core.config import get_settings
from app.infrastructure.embeddings import EmbeddingProvider, get_embedding_provider
from app.modules.data_sources.models import DataAsset
from app.modules.documents.chunker import chunk_document_text
from app.modules.documents.models import DocumentChunk
from app.modules.documents.schemas import DocumentSummaryResponse, RetrievedChunkResponse

_TOKEN_RE = re.compile(r"[a-z0-9]+")


def _lexical_overlap_score(query: str, content: str) -> float:
    query_terms = {t for t in _TOKEN_RE.findall(query.lower()) if len(t) > 2}
    if not query_terms:
        return 0.0
    doc_terms = set(_TOKEN_RE.findall(content.lower()))
    return len(query_terms & doc_terms) / len(query_terms)


def index_document_chunks(
    db: Session,
    *,
    asset: DataAsset,
    extracted_text: str,
    embedding_provider: EmbeddingProvider | None = None,
) -> int:
    """Chunk normalized document text, generate embeddings, and store in pgvector."""
    settings = get_settings()
    provider = embedding_provider or get_embedding_provider()

    # Ensure idempotent re-indexing if an asset is re-processed.
    db.execute(delete(DocumentChunk).where(DocumentChunk.data_asset_id == asset.id))

    chunks = chunk_document_text(
        extracted_text,
        chunk_size=settings.rag_chunk_size,
        chunk_overlap=settings.rag_chunk_overlap,
    )
    if not chunks:
        return 0

    vectors = provider.embed_documents([c.content for c in chunks])
    for chunk, vec in zip(chunks, vectors, strict=True):
        db.add(
            DocumentChunk(
                organization_id=asset.organization_id,
                data_source_id=asset.data_source_id,
                data_asset_id=asset.id,
                chunk_index=chunk.chunk_index,
                page_number=chunk.page_number,
                content=chunk.content,
                token_count=chunk.token_count,
                metadata_json={
                    "filename": asset.original_filename,
                    "file_type": asset.file_type,
                    "version": asset.version,
                    "page_number": chunk.page_number,
                },
                embedding=vec,
            )
        )
    db.flush()
    return len(chunks)


def list_documents(db: Session, tenant: TenantContext) -> list[DocumentSummaryResponse]:
    """List unstructured document assets and their indexed chunk counts for the organization."""
    counts_subq = (
        select(DocumentChunk.data_asset_id, func.count(DocumentChunk.id).label("cnt"))
        .where(DocumentChunk.organization_id == tenant.organization.id)
        .group_by(DocumentChunk.data_asset_id)
        .subquery()
    )
    rows = db.execute(
        select(DataAsset, func.coalesce(counts_subq.c.cnt, 0))
        .outerjoin(counts_subq, counts_subq.c.data_asset_id == DataAsset.id)
        .where(
            DataAsset.organization_id == tenant.organization.id,
            DataAsset.asset_kind == "document",
        )
        .order_by(DataAsset.created_at.desc())
    ).all()
    return [
        DocumentSummaryResponse(
            id=asset.id,
            organization_id=asset.organization_id,
            data_source_id=asset.data_source_id,
            original_filename=asset.original_filename,
            file_type=asset.file_type,
            file_size_bytes=asset.file_size_bytes,
            version=asset.version,
            chunk_count=int(cnt),
            metadata_json=asset.metadata_json,
            created_at=asset.created_at,
        )
        for asset, cnt in rows
    ]


def has_indexed_documents(db: Session, organization_id: uuid.UUID) -> bool:
    """Return True if the organization has at least one indexed document chunk."""
    first_id = db.scalar(
        select(DocumentChunk.id)
        .where(DocumentChunk.organization_id == organization_id)
        .limit(1)
    )
    return first_id is not None


def search_documents(
    db: Session,
    *,
    organization_id: uuid.UUID,
    query: str,
    embedding_provider: EmbeddingProvider | None = None,
    top_k: int | None = None,
    min_similarity: float | None = None,
    data_source_id: uuid.UUID | None = None,
    data_asset_id: uuid.UUID | None = None,
    file_types: list[str] | None = None,
) -> list[RetrievedChunkResponse]:
    """Perform tenant-scoped semantic retrieval with metadata filters and hybrid reranking."""
    if not has_indexed_documents(db, organization_id):
        return []

    settings = get_settings()
    k = top_k or settings.rag_top_k
    threshold = settings.rag_min_similarity if min_similarity is None else min_similarity
    provider = embedding_provider or get_embedding_provider()
    query_vec = provider.embed_query(query)

    distance_expr = DocumentChunk.embedding.cosine_distance(query_vec)
    stmt = (
        select(DocumentChunk, DataAsset, (1.0 - distance_expr).label("similarity"))
        .join(DataAsset, DataAsset.id == DocumentChunk.data_asset_id)
        .where(DocumentChunk.organization_id == organization_id)
    )

    if data_source_id is not None:
        stmt = stmt.where(DocumentChunk.data_source_id == data_source_id)
    if data_asset_id is not None:
        stmt = stmt.where(DocumentChunk.data_asset_id == data_asset_id)
    if file_types:
        normalized_types = [ft.strip().lower().lstrip(".") for ft in file_types if ft.strip()]
        if normalized_types:
            stmt = stmt.where(DataAsset.file_type.in_(normalized_types))

    stmt = stmt.order_by(distance_expr.asc()).limit(k * 3)
    candidates = db.execute(stmt).all()

    scored: list[RetrievedChunkResponse] = []
    for chunk, asset, sim in candidates:
        semantic_score = round(float(sim), 4)
        if semantic_score < threshold:
            continue
        lexical_score = _lexical_overlap_score(query, chunk.content)
        rerank_score = round((0.8 * semantic_score) + (0.2 * lexical_score), 4)
        scored.append(
            RetrievedChunkResponse(
                chunk_id=chunk.id,
                data_asset_id=asset.id,
                data_source_id=asset.data_source_id,
                filename=asset.original_filename,
                file_type=asset.file_type,
                chunk_index=chunk.chunk_index,
                page_number=chunk.page_number,
                content=chunk.content,
                semantic_score=semantic_score,
                rerank_score=rerank_score,
            )
        )

    scored.sort(key=lambda item: item.rerank_score, reverse=True)
    return scored[:k]
