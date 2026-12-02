"""Organization member and RBAC management routes."""

import uuid

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from app.api.dependencies import (
    TenantContext,
    get_db,
    get_tenant_context,
    require_permission,
)
from app.modules.members import service
from app.modules.members.permissions import Permission
from app.modules.members.schemas import (
    AddMemberRequest,
    MemberResponse,
    UpdateMemberRoleRequest,
)

members_router = APIRouter(prefix="/organizations/{organization_id}/members", tags=["members"])


@members_router.get("", response_model=list[MemberResponse])
def list_org_members(
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> list[MemberResponse]:
    """List members of the current organization."""
    return service.list_members(db, tenant)


@members_router.post("", response_model=MemberResponse, status_code=status.HTTP_201_CREATED)
def add_org_member(
    payload: AddMemberRequest,
    tenant: TenantContext = Depends(require_permission(Permission.MEMBERS_MANAGE)),
    db: Session = Depends(get_db),
) -> MemberResponse:
    """Add an existing user to the organization."""
    return service.add_member(db, tenant, payload)


@members_router.patch("/{member_id}", response_model=MemberResponse)
def update_org_member_role(
    member_id: uuid.UUID,
    payload: UpdateMemberRoleRequest,
    tenant: TenantContext = Depends(require_permission(Permission.MEMBERS_MANAGE)),
    db: Session = Depends(get_db),
) -> MemberResponse:
    """Update a member's role within the organization."""
    return service.update_member_role(db, tenant, member_id, payload)


@members_router.delete("/{member_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_org_member(
    member_id: uuid.UUID,
    tenant: TenantContext = Depends(require_permission(Permission.MEMBERS_MANAGE)),
    db: Session = Depends(get_db),
) -> Response:
    """Remove a member from the organization."""
    service.remove_member(db, tenant, member_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
