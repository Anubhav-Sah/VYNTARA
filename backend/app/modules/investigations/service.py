"""Root-cause investigation orchestration, synthesis, and persistence services."""

import json
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.api.dependencies import TenantContext, get_tenant_context
from app.core.database import set_rls_context
from app.core.exceptions import ForbiddenError, NotFoundError
from app.infrastructure.embeddings import EmbeddingProvider
from app.infrastructure.llm import LLMMessage, LLMProvider, LLMProviderError
from app.modules.analytics.schema_discovery import discover_organization_datasets
from app.modules.auth.models import User
from app.modules.documents.service import has_indexed_documents, search_documents
from app.modules.investigations.analyzer import (
    DeterministicInvestigationResult,
    run_deterministic_investigation,
)
from app.modules.investigations.models import Analysis, AnalysisEvidence
from app.modules.investigations.schemas import (
    AnalysisDetailResponse,
    AnalysisSummaryResponse,
    EvidenceRecordResponse,
    InvestigateRequest,
)
from app.modules.members.permissions import Permission


def _build_deterministic_summary(question: str, result: DeterministicInvestigationResult) -> str:
    if result.status == "insufficient_data" or not result.metric_column:
        return (
            f"Insufficient data to investigate '{question}'. "
            + " ".join(result.limitations)
        )

    parts = [f"Investigated `{result.metric_column}` in `{result.dataset.name}`." if result.dataset else f"Investigated `{result.metric_column}`."]
    if result.overall_delta:
        od = result.overall_delta
        parts.append(
            f"Between {od['previous_period']} and {od['current_period']}, `{result.metric_column}` "
            f"changed from {od['previous_value']} to {od['current_value']} "
            f"(delta {od['delta']}, {od['pct_change']}%)."
        )
    if result.hypotheses:
        top_h = result.hypotheses[0]
        parts.append(f"Primary candidate driver ({top_h.evidence_strength} evidence): {top_h.title} — {top_h.explanation}")
    parts.append("Note: Observational findings indicate correlation and contributing segments, not confirmed causation.")
    return " ".join(parts)


async def _synthesize_executive_summary(
    *,
    organization_name: str,
    question: str,
    result: DeterministicInvestigationResult,
    llm_provider: LLMProvider | None,
) -> str:
    fallback = _build_deterministic_summary(question, result)
    if llm_provider is None or result.status == "insufficient_data":
        return fallback

    findings_snapshot = {
        "metric": result.metric_column,
        "overall_delta": result.overall_delta,
        "anomalies": [a.model_dump() for a in result.anomalies],
        "top_segments": [s.model_dump() for s in result.segments[:8]],
        "hypotheses": [h.model_dump() for h in result.hypotheses],
        "limitations": result.limitations,
    }
    system_prompt = (
        f"You are Vyntara's Root-Cause Analyst for '{organization_name}'.\n"
        "Summarize the investigation strictly from the verified JSON findings below.\n"
        "Rules:\n"
        "1. Separate verified numerical observations from candidate hypotheses.\n"
        "2. Mention both supporting and contradicting evidence.\n"
        "3. Never claim correlation is confirmed causation.\n"
        "4. State explicit limitations and data gaps honestly.\n\n"
        f"Verified Findings JSON:\n{json.dumps(findings_snapshot, default=str)}"
    )
    try:
        res = await llm_provider.generate(
            [
                LLMMessage(role="system", content=system_prompt),
                LLMMessage(role="user", content=question),
            ],
            temperature=0.1,
        )
        return res.content.strip() or fallback
    except LLMProviderError:
        return fallback


def resolve_analysis_tenant(
    db: Session,
    analysis_id: uuid.UUID,
    current_user: User,
) -> tuple[Analysis, TenantContext]:
    """Load an analysis safely under RLS and enforce tenant membership."""
    set_rls_context(db, org_id=None, user_id=current_user.id)
    analysis = db.scalar(
        select(Analysis)
        .options(selectinload(Analysis.evidence_records))
        .where(Analysis.id == analysis_id)
    )
    if analysis is None:
        raise NotFoundError("Analysis not found", code="analysis_not_found")

    tenant = get_tenant_context(analysis.organization_id, current_user=current_user, db=db)
    if Permission.DATASETS_VIEW not in tenant.permissions:
        raise ForbiddenError("Insufficient permissions to view analysis", code="insufficient_permissions")
    return analysis, tenant


async def run_and_persist_investigation(
    db: Session,
    *,
    tenant: TenantContext,
    payload: InvestigateRequest,
    analysis_type: str = "root_cause",
    llm_provider: LLMProvider | None = None,
    embedding_provider: EmbeddingProvider | None = None,
) -> AnalysisDetailResponse:
    """Execute full root-cause investigation, synthesize summary, and persist under RLS."""
    dataset_ids = [payload.dataset_id] if payload.dataset_id else None
    datasets = discover_organization_datasets(
        db, tenant.organization.id, dataset_ids=dataset_ids
    )

    doc_chunks = (
        search_documents(
            db,
            organization_id=tenant.organization.id,
            query=payload.question,
            embedding_provider=embedding_provider,
            top_k=4,
        )
        if has_indexed_documents(db, tenant.organization.id)
        else []
    )

    det_result = run_deterministic_investigation(
        question=payload.question,
        datasets=datasets,
        doc_chunks=doc_chunks,
        preferred_metric=payload.metric_column,
        preferred_time=payload.time_column,
    )

    summary = await _synthesize_executive_summary(
        organization_name=tenant.organization.name,
        question=payload.question,
        result=det_result,
        llm_provider=llm_provider,
    )

    findings_json = {
        "dataset": (
            {
                "dataset_id": str(det_result.dataset.dataset_id),
                "name": det_result.dataset.name,
                "table_name": det_result.dataset.table_name,
                "version": det_result.dataset.version,
            }
            if det_result.dataset
            else None
        ),
        "metric_column": det_result.metric_column,
        "time_column": det_result.time_column,
        "overall_delta": det_result.overall_delta,
        "trend_series": det_result.trend_series,
        "anomalies": [a.model_dump() for a in det_result.anomalies],
        "segments": [s.model_dump() for s in det_result.segments[:30]],
        "hypotheses": [h.model_dump() for h in det_result.hypotheses],
        "recommended_next_checks": det_result.recommended_next_checks,
    }

    set_rls_context(db, org_id=tenant.organization.id, user_id=tenant.user.id)
    analysis = Analysis(
        organization_id=tenant.organization.id,
        created_by=tenant.user.id,
        conversation_id=payload.conversation_id,
        analysis_type=analysis_type,
        question=payload.question.strip(),
        metric_name=det_result.metric_column,
        status=det_result.status,
        summary=summary,
        findings_json=findings_json,
        limitations_json=det_result.limitations,
    )
    db.add(analysis)
    db.flush()

    evidence_dtos: list[EvidenceRecordResponse] = []
    for item in det_result.evidence_items:
        ev = AnalysisEvidence(
            organization_id=tenant.organization.id,
            analysis_id=analysis.id,
            evidence_type=item.evidence_type,
            title=item.title,
            source_ref=item.source_ref,
            data_json=item.data_json,
            supports_hypothesis=item.supports_hypothesis,
        )
        db.add(ev)
        db.flush()
        evidence_dtos.append(EvidenceRecordResponse.model_validate(ev))

    dto = AnalysisDetailResponse(
        id=analysis.id,
        organization_id=analysis.organization_id,
        analysis_type=analysis.analysis_type,
        question=analysis.question,
        metric_name=analysis.metric_name,
        status=analysis.status,
        summary=analysis.summary,
        limitations_json=analysis.limitations_json,
        created_at=analysis.created_at,
        findings_json=analysis.findings_json,
        evidence_records=evidence_dtos,
    )
    db.commit()
    return dto


def list_analyses(db: Session, tenant: TenantContext) -> list[AnalysisSummaryResponse]:
    """List past investigations and analyses for the verified organization."""
    rows = db.scalars(
        select(Analysis)
        .where(Analysis.organization_id == tenant.organization.id)
        .order_by(Analysis.created_at.desc())
        .limit(50)
    ).all()
    return [AnalysisSummaryResponse.model_validate(a) for a in rows]
