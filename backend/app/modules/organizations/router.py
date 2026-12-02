"""Organization management API routes."""

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.dependencies import (
    TenantContext,
    get_current_user,
    get_db,
    get_tenant_context,
    require_permission,
)
from app.modules.auth.models import User
from app.modules.members.permissions import Permission
from app.modules.organizations import service
from app.modules.organizations.schemas import (
    OrganizationCreate,
    OrganizationSummaryResponse,
    OrganizationUpdate,
)

organizations_router = APIRouter(prefix="/organizations", tags=["organizations"])


@organizations_router.post(
    "",
    response_model=OrganizationSummaryResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_org(
    payload: OrganizationCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrganizationSummaryResponse:
    """Create a new organization and make the caller its owner."""
    return service.create_organization(db, current_user, payload)


@organizations_router.get("", response_model=list[OrganizationSummaryResponse])
def list_orgs(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[OrganizationSummaryResponse]:
    """List organizations the authenticated user belongs to."""
    return service.list_user_organizations(db, current_user)


@organizations_router.get("/{organization_id}", response_model=OrganizationSummaryResponse)
def get_org(
    tenant: TenantContext = Depends(get_tenant_context),
) -> OrganizationSummaryResponse:
    """Retrieve a single organization if the caller is a member."""
    return service.build_organization_summary(tenant.organization, tenant.role.value)


@organizations_router.patch("/{organization_id}", response_model=OrganizationSummaryResponse)
def patch_org(
    payload: OrganizationUpdate,
    tenant: TenantContext = Depends(require_permission(Permission.ORG_MANAGE)),
    db: Session = Depends(get_db),
) -> OrganizationSummaryResponse:
    """Update organization metadata (requires owner or admin)."""
    return service.update_organization(db, tenant.organization, tenant.role, payload)
