"""Organization membership and RBAC role management services."""

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.dependencies import TenantContext
from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError
from app.modules.auth.models import User
from app.modules.members.models import OrgRole, OrganizationMember
from app.modules.members.schemas import (
    AddMemberRequest,
    MemberResponse,
    UpdateMemberRoleRequest,
)


def _to_member_dto(member: OrganizationMember, user: User) -> MemberResponse:
    return MemberResponse(
        id=member.id,
        organization_id=member.organization_id,
        user_id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=OrgRole(member.role),
        created_at=member.created_at,
    )


def _count_owners(db: Session, organization_id: uuid.UUID) -> int:
    count = db.scalar(
        select(func.count())
        .select_from(OrganizationMember)
        .where(
            OrganizationMember.organization_id == organization_id,
            OrganizationMember.role == OrgRole.OWNER.value,
        )
    )
    return int(count or 0)


def list_members(db: Session, tenant: TenantContext) -> list[MemberResponse]:
    """List all members belonging to the verified tenant organization."""
    rows = db.execute(
        select(OrganizationMember, User)
        .join(User, User.id == OrganizationMember.user_id)
        .where(OrganizationMember.organization_id == tenant.organization.id)
        .order_by(OrganizationMember.created_at.asc())
    ).all()
    return [_to_member_dto(member, user) for member, user in rows]


def add_member(db: Session, tenant: TenantContext, payload: AddMemberRequest) -> MemberResponse:
    """Add a registered user to the tenant organization with role validation."""
    if payload.role == OrgRole.OWNER and tenant.role != OrgRole.OWNER:
        raise ForbiddenError("Only an organization owner can assign the owner role", code="owner_required")

    normalized_email = payload.email.strip().lower()
    target_user = db.scalar(select(User).where(User.email == normalized_email))
    if target_user is None or not target_user.is_active:
        raise NotFoundError("No active user found with that email", code="user_not_found")

    existing = db.scalar(
        select(OrganizationMember).where(
            OrganizationMember.organization_id == tenant.organization.id,
            OrganizationMember.user_id == target_user.id,
        )
    )
    if existing is not None:
        raise ConflictError("User is already a member of this organization", code="already_member")

    member = OrganizationMember(
        organization_id=tenant.organization.id,
        user_id=target_user.id,
        role=payload.role.value,
    )
    db.add(member)
    db.flush()

    dto = _to_member_dto(member, target_user)
    db.commit()
    return dto


def update_member_role(
    db: Session,
    tenant: TenantContext,
    member_id: uuid.UUID,
    payload: UpdateMemberRoleRequest,
) -> MemberResponse:
    """Update an existing organization member's role while protecting the last owner."""
    row = db.execute(
        select(OrganizationMember, User)
        .join(User, User.id == OrganizationMember.user_id)
        .where(
            OrganizationMember.id == member_id,
            OrganizationMember.organization_id == tenant.organization.id,
        )
    ).first()
    if row is None:
        raise NotFoundError("Organization member not found", code="member_not_found")

    member, target_user = row
    current_role = OrgRole(member.role)

    if (current_role == OrgRole.OWNER or payload.role == OrgRole.OWNER) and tenant.role != OrgRole.OWNER:
        raise ForbiddenError("Only an organization owner can modify owner roles", code="owner_required")

    if current_role == OrgRole.OWNER and payload.role != OrgRole.OWNER:
        if _count_owners(db, tenant.organization.id) <= 1:
            raise ConflictError("Organization must retain at least one owner", code="last_owner")

    member.role = payload.role.value
    db.flush()

    dto = _to_member_dto(member, target_user)
    db.commit()
    return dto


def remove_member(db: Session, tenant: TenantContext, member_id: uuid.UUID) -> None:
    """Remove a member from the tenant organization while protecting the last owner."""
    member = db.scalar(
        select(OrganizationMember).where(
            OrganizationMember.id == member_id,
            OrganizationMember.organization_id == tenant.organization.id,
        )
    )
    if member is None:
        raise NotFoundError("Organization member not found", code="member_not_found")

    if OrgRole(member.role) == OrgRole.OWNER:
        if tenant.role != OrgRole.OWNER:
            raise ForbiddenError("Only an organization owner can remove an owner", code="owner_required")
        if _count_owners(db, tenant.organization.id) <= 1:
            raise ConflictError("Organization must retain at least one owner", code="last_owner")

    db.delete(member)
    db.commit()
