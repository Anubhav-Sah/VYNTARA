"""Document Intelligence (RAG) API routes."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.dependencies import TenantContext, get_db, require_permission
from app.infrastructure.embeddings import EmbeddingProvider, get_embedding_provider
from app.modules.documents import service
from app.modules.documents.schemas import (
    DocumentSearchRequest,
    DocumentSearchResponse,
    DocumentSummaryResponse,
)
from app.modules.members.permissions import Permission

documents_router = APIRouter(
    prefix="/organizations/{organization_id}/documents", tags=["documents"]
)


@documents_router.get("", response_model=list[DocumentSummaryResponse])
def list_org_documents(
    tenant: TenantContext = Depends(require_permission(Permission.DATASETS_VIEW)),
    db: Session = Depends(get_db),
) -> list[DocumentSummaryResponse]:
    """List ingested unstructured documents and vector chunk counts for the organization."""
    return service.list_documents(db, tenant)


@documents_router.post("/search", response_model=DocumentSearchResponse)
def search_org_documents(
    payload: DocumentSearchRequest,
    tenant: TenantContext = Depends(require_permission(Permission.DATASETS_VIEW)),
    db: Session = Depends(get_db),
    embedding_provider: EmbeddingProvider = Depends(get_embedding_provider),
) -> DocumentSearchResponse:
    """Run semantic + metadata-filtered retrieval with reranking across org documents."""
    results = service.search_documents(
        db,
        organization_id=tenant.organization.id,
        query=payload.query,
        embedding_provider=embedding_provider,
        top_k=payload.top_k,
        data_source_id=payload.data_source_id,
        data_asset_id=payload.data_asset_id,
        file_types=payload.file_types,
    )
    return DocumentSearchResponse(query=payload.query, results=results)
