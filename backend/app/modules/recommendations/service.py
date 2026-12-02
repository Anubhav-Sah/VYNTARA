"""Evidence-based recommendation generation, prioritization, and lifecycle management."""

import uuid

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.api.dependencies import TenantContext, get_tenant_context
from app.core.database import set_rls_context
from app.core.exceptions import AppError, ForbiddenError, NotFoundError
from app.infrastructure.llm import LLMMessage, LLMProvider, LLMProviderError
from app.modules.auth.models import User
from app.modules.investigations.models import Analysis, AnalysisStatus
from app.modules.members.permissions import Permission
from app.modules.recommendations.models import (
    Recommendation,
    RecommendationPriority,
    RecommendationStatus,
)
from app.modules.recommendations.schemas import (
    RecommendationResponse,
    RecommendationUpdateRequest,
)


def _derive_grounded_recommendations(analysis: Analysis) -> list[dict]:
    """Build strictly evidence-backed recommendations from verified investigation findings."""
    findings = analysis.findings_json or {}
    metric = analysis.metric_name or findings.get("metric_column") or "target metric"
    overall_delta = findings.get("overall_delta")
    segments = findings.get("segments") or []
    hypotheses = findings.get("hypotheses") or []
    next_checks = findings.get("recommended_next_checks") or []

    candidates: list[dict] = []

    # 1. Targeted remediation for top declining segment
    declining = [s for s in segments if isinstance(s.get("delta"), (int, float)) and s["delta"] < 0]
    if declining:
        worst = min(declining, key=lambda s: float(s["delta"]))
        dim = worst["dimension"]
        seg = worst["segment"]
        prev_v = worst.get("previous_value")
        curr_v = worst.get("current_value")
        delta_v = float(worst["delta"])
        pct_v = worst.get("pct_change")

        top_h = hypotheses[0] if hypotheses else {}
        strength = top_h.get("evidence_strength", "moderate")
        priority = (
            RecommendationPriority.HIGH.value
            if strength == "strong" or (pct_v is not None and abs(float(pct_v)) >= 25.0)
            else RecommendationPriority.MEDIUM.value
        )

        ev_list = [
            f"{dim}='{seg}' declined from {prev_v} to {curr_v} in `{metric}` (delta {delta_v}, {pct_v}%)."
        ]
        for s in top_h.get("supporting_evidence", [])[:2]:
            if s not in ev_list:
                ev_list.append(s)

        recoverable_low = round(abs(delta_v) * 0.25, 2)
        recoverable_high = round(abs(delta_v) * 0.75, 2)
        expected_benefit = (
            f"Recovering 25%–75% of the observed `{seg}` decline represents an estimated "
            f"+{recoverable_low:,} to +{recoverable_high:,} improvement in `{metric}` per period "
            f"(bounded by observed segment drop; not guaranteed)."
        )

        candidates.append(
            {
                "problem_identified": f"Sharp `{metric}` decline in {dim} = '{seg}' ({pct_v}% period-over-period).",
                "recommended_action": (
                    f"Launch a targeted retention and root-cause intervention focused specifically on "
                    f"`{dim} = {seg}` accounts/operations rather than broad company-wide changes."
                ),
                "rationale": (
                    f"Segmentation shows `{seg}` accounted for the largest verified drop in `{metric}`, "
                    "making targeted remediation more capital-efficient than blanket interventions."
                ),
                "supporting_evidence": ev_list,
                "expected_benefit": expected_benefit,
                "priority": priority,
                "potential_risks": [
                    f"Over-indexing on `{seg}` without confirming root causation may waste budget if external market shifts drove the drop.",
                    "Reactive discounting or emergency incentives could compress margins.",
                ],
                "success_measurement": (
                    f"Track `{metric}` specifically for `{dim} = '{seg}'` over the next 1–2 reporting periods "
                    f"against the {curr_v} baseline."
                ),
            }
        )

    # 2. Qualitative/operational hypothesis action (if doc-backed or secondary metric hypothesis exists)
    for hyp in hypotheses[1:3]:
        sup = hyp.get("supporting_evidence") or []
        if not sup:
            continue
        strength = hyp.get("evidence_strength", "weak")
        priority = (
            RecommendationPriority.MEDIUM.value
            if strength in {"strong", "moderate"}
            else RecommendationPriority.LOW.value
        )
        candidates.append(
            {
                "problem_identified": hyp.get("title", f"Secondary driver affecting `{metric}`"),
                "recommended_action": (
                    f"Audit and address the operational factor highlighted in `{hyp.get('title')}` "
                    f"before scaling corrective spend."
                ),
                "rationale": hyp.get("explanation", "Observed supporting signal in secondary metrics or documents."),
                "supporting_evidence": sup[:3],
                "expected_benefit": None,  # Honestly omit numerical ROI when not estimable from data
                "priority": priority,
                "potential_risks": [
                    "Observed association is correlational; causal effect remains unverified without controlled tracking."
                ],
                "success_measurement": (
                    f"Verify directional stabilization in `{metric}` alongside the linked operational indicator."
                ),
            }
        )

    # 3. Causation verification / instrumentation recommendation from data gaps
    if next_checks:
        gap_summary = "; ".join(next_checks[:2])
        ev = [f"Identified data gap: {gap}" for gap in next_checks[:2]]
        if overall_delta:
            ev.append(
                f"Overall `{metric}` moved from {overall_delta.get('previous_value')} to {overall_delta.get('current_value')}."
            )
        candidates.append(
            {
                "problem_identified": f"Causal driver verification gap for `{metric}`.",
                "recommended_action": f"Collect and ingest missing verification data: {gap_summary}",
                "rationale": (
                    "Current datasets establish segment correlation but lack granular causal/experiment records."
                ),
                "supporting_evidence": ev,
                "expected_benefit": None,
                "priority": RecommendationPriority.LOW.value,
                "potential_risks": ["Delaying all operational action while waiting for perfect data could prolong decline."],
                "success_measurement": "Ingest required dataset/logs into Data Hub and re-run investigation to confirm causation.",
            }
        )

    return candidates


async def _polish_action_with_llm(
    *,
    organization_name: str,
    candidate: dict,
    llm_provider: LLMProvider | None,
) -> str:
    """Optionally refine recommended_action phrasing while preserving grounded numbers."""
    fallback = candidate["recommended_action"]
    if llm_provider is None:
        return fallback
    prompt = (
        f"Organization: {organization_name}\n"
        f"Problem: {candidate['problem_identified']}\n"
        f"Supporting Evidence: {candidate['supporting_evidence']}\n"
        f"Draft Action: {fallback}\n\n"
        "Rewrite ONLY the `recommended_action` in 1–2 concise, concrete sentences strictly grounded in the evidence above. "
        "Do not invent any new numbers or claims."
    )
    try:
        res = await llm_provider.generate(
            [LLMMessage(role="user", content=prompt)],
            temperature=0.1,
            max_tokens=180,
        )
        polished = res.content.strip()
        return polished if len(polished) >= 12 else fallback
    except LLMProviderError:
        return fallback


def resolve_recommendation_tenant(
    db: Session,
    recommendation_id: uuid.UUID,
    current_user: User,
    required_permission: Permission = Permission.DATASETS_VIEW,
) -> tuple[Recommendation, TenantContext]:
    """Load a recommendation safely under RLS and enforce tenant RBAC."""
    set_rls_context(db, org_id=None, user_id=current_user.id)
    rec = db.scalar(select(Recommendation).where(Recommendation.id == recommendation_id))
    if rec is None:
        raise NotFoundError("Recommendation not found", code="recommendation_not_found")

    tenant = get_tenant_context(rec.organization_id, current_user=current_user, db=db)
    if required_permission not in tenant.permissions:
        raise ForbiddenError(
            f"Role '{tenant.role.value}' lacks required permission '{required_permission.value}'",
            code="insufficient_permissions",
        )
    return rec, tenant


async def generate_recommendations_for_analysis(
    db: Session,
    *,
    analysis: Analysis,
    tenant: TenantContext,
    regenerate: bool = False,
    llm_provider: LLMProvider | None = None,
) -> list[RecommendationResponse]:
    """Generate and persist evidence-backed recommendations for a completed Analysis."""
    if analysis.status != AnalysisStatus.COMPLETED.value:
        raise AppError(
            "Cannot generate recommendations from an insufficient-data or failed analysis.",
            status_code=400,
            code="analysis_insufficient_data",
        )

    set_rls_context(db, org_id=tenant.organization.id, user_id=tenant.user.id)
    existing = list(
        db.scalars(
            select(Recommendation)
            .where(Recommendation.analysis_id == analysis.id)
            .order_by(Recommendation.created_at.asc())
        ).all()
    )
    if existing and not regenerate:
        return [RecommendationResponse.model_validate(r) for r in existing]

    if existing and regenerate:
        db.execute(delete(Recommendation).where(Recommendation.analysis_id == analysis.id))
        db.flush()

    candidates = _derive_grounded_recommendations(analysis)
    if not candidates:
        raise AppError(
            "Analysis lacked sufficient verified evidence to produce grounded recommendations.",
            status_code=400,
            code="insufficient_evidence_for_recommendations",
        )

    created_dtos: list[RecommendationResponse] = []
    for item in candidates:
        action_text = await _polish_action_with_llm(
            organization_name=tenant.organization.name,
            candidate=item,
            llm_provider=llm_provider,
        )
        rec = Recommendation(
            organization_id=tenant.organization.id,
            analysis_id=analysis.id,
            created_by=tenant.user.id,
            problem_identified=item["problem_identified"],
            recommended_action=action_text,
            rationale=item["rationale"],
            supporting_evidence=item["supporting_evidence"],
            expected_benefit=item["expected_benefit"],
            priority=item["priority"],
            potential_risks=item["potential_risks"],
            success_measurement=item["success_measurement"],
            status=RecommendationStatus.PROPOSED.value,
        )
        db.add(rec)
        db.flush()
        created_dtos.append(RecommendationResponse.model_validate(rec))

    db.commit()
    return created_dtos


def list_recommendations(
    db: Session,
    *,
    current_user: User,
    organization_id: uuid.UUID | None = None,
    analysis_id: uuid.UUID | None = None,
) -> list[RecommendationResponse]:
    """List recommendations scoped to an organization or across user memberships."""
    if organization_id is not None:
        tenant = get_tenant_context(organization_id, current_user=current_user, db=db)
        if Permission.DATASETS_VIEW not in tenant.permissions:
            raise ForbiddenError("Insufficient permissions to view recommendations")
        stmt = select(Recommendation).where(
            Recommendation.organization_id == tenant.organization.id
        )
    else:
        set_rls_context(db, org_id=None, user_id=current_user.id)
        stmt = select(Recommendation)

    if analysis_id is not None:
        stmt = stmt.where(Recommendation.analysis_id == analysis_id)

    rows = db.scalars(stmt.order_by(Recommendation.created_at.desc()).limit(100)).all()
    return [RecommendationResponse.model_validate(r) for r in rows]


def update_recommendation_status(
    db: Session,
    rec: Recommendation,
    payload: RecommendationUpdateRequest,
) -> RecommendationResponse:
    """Update workflow status on a recommendation."""
    rec.status = payload.status.value
    db.flush()
    dto = RecommendationResponse.model_validate(rec)
    db.commit()
    return dto
