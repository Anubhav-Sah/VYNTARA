"""Root-cause investigation and evidence inspection API routes."""

import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.dependencies import TenantContext, get_current_user, get_db, require_permission
from app.infrastructure.embeddings import EmbeddingProvider, get_embedding_provider
from app.infrastructure.llm import LLMProvider, get_llm_provider
from app.modules.auth.models import User
from app.modules.investigations import service
from app.modules.investigations.schemas import (
    AnalysisDetailResponse,
    AnalysisSummaryResponse,
    EvidenceRecordResponse,
    InvestigateRequest,
)
from app.modules.members.permissions import Permission

org_investigations_router = APIRouter(
    prefix="/organizations/{organization_id}", tags=["investigations"]
)
analyses_router = APIRouter(prefix="/analyses", tags=["investigations"])


@org_investigations_router.post(
    "/investigate",
    response_model=AnalysisDetailResponse,
    status_code=status.HTTP_201_CREATED,
)
async def investigate_root_cause(
    payload: InvestigateRequest,
    tenant: TenantContext = Depends(require_permission(Permission.ANALYSES_CREATE)),
    db: Session = Depends(get_db),
    llm_provider: LLMProvider = Depends(get_llm_provider),
    embedding_provider: EmbeddingProvider = Depends(get_embedding_provider),
) -> AnalysisDetailResponse:
    """Run a multi-step root-cause investigation and persist findings + evidence."""
    return await service.run_and_persist_investigation(
        db,
        tenant=tenant,
        payload=payload,
        analysis_type="root_cause",
        llm_provider=llm_provider,
        embedding_provider=embedding_provider,
    )


@org_investigations_router.post(
    "/analyze",
    response_model=AnalysisDetailResponse,
    status_code=status.HTTP_201_CREATED,
)
async def analyze_diagnostic(
    payload: InvestigateRequest,
    tenant: TenantContext = Depends(require_permission(Permission.ANALYSES_CREATE)),
    db: Session = Depends(get_db),
    llm_provider: LLMProvider = Depends(get_llm_provider),
    embedding_provider: EmbeddingProvider = Depends(get_embedding_provider),
) -> AnalysisDetailResponse:
    """Run a diagnostic metric analysis and persist findings + evidence."""
    return await service.run_and_persist_investigation(
        db,
        tenant=tenant,
        payload=payload,
        analysis_type="diagnostic",
        llm_provider=llm_provider,
        embedding_provider=embedding_provider,
    )


@org_investigations_router.get("/analyses", response_model=list[AnalysisSummaryResponse])
def list_org_analyses(
    tenant: TenantContext = Depends(require_permission(Permission.DATASETS_VIEW)),
    db: Session = Depends(get_db),
) -> list[AnalysisSummaryResponse]:
    """List past investigations and diagnostic analyses for the organization."""
    return service.list_analyses(db, tenant)


@analyses_router.get("/{analysis_id}", response_model=AnalysisDetailResponse)
def get_analysis_detail(
    analysis_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AnalysisDetailResponse:
    """Fetch full findings and evidence for a specific analysis (RLS-enforced)."""
    analysis, _ = service.resolve_analysis_tenant(db, analysis_id, current_user)
    return AnalysisDetailResponse.model_validate(analysis)


@analyses_router.get("/{analysis_id}/evidence", response_model=list[EvidenceRecordResponse])
def get_analysis_evidence(
    analysis_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[EvidenceRecordResponse]:
    """Fetch individual supporting/contradicting evidence records for an analysis."""
    analysis, _ = service.resolve_analysis_tenant(db, analysis_id, current_user)
    return [EvidenceRecordResponse.model_validate(ev) for ev in analysis.evidence_records]
