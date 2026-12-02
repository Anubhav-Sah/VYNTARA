"""Enterprise intelligence report API routes."""

import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user, get_db
from app.modules.auth.models import User
from app.modules.reports import service
from app.modules.reports.schemas import ReportCreateRequest, ReportResponse

reports_router = APIRouter(prefix="/reports", tags=["reports"])


@reports_router.post("", response_model=ReportResponse, status_code=status.HTTP_201_CREATED)
def create_report(
    payload: ReportCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ReportResponse:
    """Generate and persist a structured Markdown intelligence report."""
    return service.create_report(db, current_user=current_user, payload=payload)


@reports_router.get("", response_model=list[ReportResponse])
def list_reports(
    organization_id: uuid.UUID | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ReportResponse]:
    """List generated reports for an organization or user memberships."""
    return service.list_reports(
        db, current_user=current_user, organization_id=organization_id
    )


@reports_router.get("/{report_id}", response_model=ReportResponse)
def get_report(
    report_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ReportResponse:
    """Fetch a single generated report (RLS-verified)."""
    report, _ = service.resolve_report_tenant(db, report_id, current_user)
    return ReportResponse.model_validate(report)
