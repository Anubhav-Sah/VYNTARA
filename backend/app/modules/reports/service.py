"""Executive and investigation report generation and retrieval services."""

from datetime import datetime, timezone
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.dependencies import TenantContext, get_tenant_context
from app.core.database import set_rls_context
from app.core.exceptions import ForbiddenError, NotFoundError
from app.modules.auth.models import User
from app.modules.data_sources.models import DataAsset, DataSource
from app.modules.datasets.models import Dataset
from app.modules.investigations.models import Analysis
from app.modules.members.permissions import Permission
from app.modules.recommendations.models import Recommendation
from app.modules.reports.models import Report
from app.modules.reports.schemas import ReportCreateRequest, ReportResponse


def _render_markdown_report(
    *,
    org_name: str,
    title: str,
    analysis: Analysis | None,
    recommendations: list[Recommendation],
    stats: dict[str, int],
) -> str:
    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    lines: list[str] = [
        f"# {title}",
        "",
        f"**Organization:** {org_name}  ",
        f"**Generated:** {now_str}  ",
        "",
        "## Data Hub Coverage",
        f"- Data Sources: {stats['data_sources']}",
        f"- Structured Datasets: {stats['datasets']}",
        f"- Unstructured Documents: {stats['documents']}",
        "",
    ]

    if analysis is not None:
        findings = analysis.findings_json or {}
        lines.extend(
            [
                "## Investigation Overview",
                f"- **Question:** {analysis.question}",
                f"- **Metric:** `{analysis.metric_name or 'N/A'}`",
                f"- **Status:** `{analysis.status}`",
                "",
                "### Executive Summary",
                analysis.summary,
                "",
            ]
        )

        delta = findings.get("overall_delta")
        if delta:
            lines.extend(
                [
                    "### Period Comparison",
                    f"- Prior (`{delta.get('previous_period')}`): {delta.get('previous_value')}",
                    f"- Current (`{delta.get('current_period')}`): {delta.get('current_value')}",
                    f"- Net Delta: {delta.get('delta')} ({delta.get('pct_change')}%)",
                    "",
                ]
            )

        hypotheses = findings.get("hypotheses") or []
        if hypotheses:
            lines.append("### Candidate Causes & Evidence")
            for idx, h in enumerate(hypotheses, start=1):
                lines.append(
                    f"#### {idx}. {h.get('title')} ({h.get('evidence_strength', 'unknown')} evidence)"
                )
                lines.append(h.get("explanation", ""))
                if h.get("supporting_evidence"):
                    lines.append("- **Supporting Evidence:**")
                    for s in h["supporting_evidence"]:
                        lines.append(f"  - {s}")
                if h.get("contradicting_evidence"):
                    lines.append("- **Contradicting Evidence:**")
                    for c in h["contradicting_evidence"]:
                        lines.append(f"  - {c}")
                lines.append(f"- **Caveat:** {h.get('correlation_vs_causation_note', '')}")
                lines.append("")

        if analysis.limitations_json:
            lines.append("### Limitations & Uncertainty")
            for lim in analysis.limitations_json:
                lines.append(f"- {lim}")
            lines.append("")

    if recommendations:
        lines.append("## Prioritized Recommendations")
        for idx, rec in enumerate(recommendations, start=1):
            lines.extend(
                [
                    f"### {idx}. [{rec.priority.upper()}] {rec.problem_identified}",
                    f"- **Recommended Action:** {rec.recommended_action}",
                    f"- **Rationale:** {rec.rationale}",
                    f"- **Expected Benefit:** {rec.expected_benefit or 'Not directly estimable from current data.'}",
                    f"- **Success Measurement:** {rec.success_measurement}",
                    f"- **Status:** `{rec.status}`",
                    "",
                ]
            )
    else:
        lines.extend(
            [
                "## Recommendations",
                "- No persisted recommendations attached to this report yet.",
                "",
            ]
        )

    return "\n".join(lines).strip()


def resolve_report_tenant(
    db: Session,
    report_id: uuid.UUID,
    current_user: User,
) -> tuple[Report, TenantContext]:
    """Load a report safely under RLS and verify tenant membership."""
    set_rls_context(db, org_id=None, user_id=current_user.id)
    report = db.scalar(select(Report).where(Report.id == report_id))
    if report is None:
        raise NotFoundError("Report not found", code="report_not_found")

    tenant = get_tenant_context(report.organization_id, current_user=current_user, db=db)
    if Permission.DATASETS_VIEW not in tenant.permissions:
        raise ForbiddenError("Insufficient permissions to view report", code="insufficient_permissions")
    return report, tenant


def create_report(
    db: Session,
    *,
    current_user: User,
    payload: ReportCreateRequest,
) -> ReportResponse:
    """Compile and persist a Markdown intelligence report under RLS."""
    tenant = get_tenant_context(payload.organization_id, current_user=current_user, db=db)
    if Permission.REPORTS_GENERATE not in tenant.permissions:
        raise ForbiddenError(
            f"Role '{tenant.role.value}' lacks required permission '{Permission.REPORTS_GENERATE.value}'",
            code="insufficient_permissions",
        )

    analysis: Analysis | None = None
    recommendations: list[Recommendation] = []
    if payload.analysis_id is not None:
        analysis = db.scalar(
            select(Analysis).where(
                Analysis.id == payload.analysis_id,
                Analysis.organization_id == tenant.organization.id,
            )
        )
        if analysis is None:
            raise NotFoundError("Analysis not found in organization", code="analysis_not_found")
        recommendations = list(
            db.scalars(
                select(Recommendation)
                .where(Recommendation.analysis_id == analysis.id)
                .order_by(Recommendation.created_at.asc())
            ).all()
        )
    else:
        recommendations = list(
            db.scalars(
                select(Recommendation)
                .where(Recommendation.organization_id == tenant.organization.id)
                .order_by(Recommendation.created_at.desc())
                .limit(10)
            ).all()
        )

    stats = {
        "data_sources": int(
            db.scalar(
                select(func.count()).select_from(DataSource).where(
                    DataSource.organization_id == tenant.organization.id
                )
            )
            or 0
        ),
        "datasets": int(
            db.scalar(
                select(func.count()).select_from(Dataset).where(
                    Dataset.organization_id == tenant.organization.id
                )
            )
            or 0
        ),
        "documents": int(
            db.scalar(
                select(func.count())
                .select_from(DataAsset)
                .where(
                    DataAsset.organization_id == tenant.organization.id,
                    DataAsset.asset_kind == "document",
                )
            )
            or 0
        ),
    }

    title = (
        payload.title.strip()
        if payload.title
        else (
            f"Intelligence Report: {analysis.question[:80]}"
            if analysis
            else f"{tenant.organization.name} Executive Intelligence Summary"
        )
    )
    markdown = _render_markdown_report(
        org_name=tenant.organization.name,
        title=title,
        analysis=analysis,
        recommendations=recommendations,
        stats=stats,
    )

    report = Report(
        organization_id=tenant.organization.id,
        analysis_id=analysis.id if analysis else None,
        created_by=current_user.id,
        title=title,
        report_type=payload.report_type,
        content_markdown=markdown,
        summary_json={
            "recommendation_count": len(recommendations),
            **stats,
        },
    )
    db.add(report)
    db.flush()
    dto = ReportResponse.model_validate(report)
    db.commit()
    return dto


def list_reports(
    db: Session,
    *,
    current_user: User,
    organization_id: uuid.UUID | None = None,
) -> list[ReportResponse]:
    """List generated reports for an organization or across user memberships."""
    if organization_id is not None:
        tenant = get_tenant_context(organization_id, current_user=current_user, db=db)
        if Permission.DATASETS_VIEW not in tenant.permissions:
            raise ForbiddenError("Insufficient permissions to view reports")
        stmt = select(Report).where(Report.organization_id == tenant.organization.id)
    else:
        set_rls_context(db, org_id=None, user_id=current_user.id)
        stmt = select(Report)

    rows = db.scalars(stmt.order_by(Report.created_at.desc()).limit(50)).all()
    return [ReportResponse.model_validate(r) for r in rows]
