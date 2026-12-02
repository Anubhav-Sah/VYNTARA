"""Organization lifecycle and tenant-scoped lookup services."""

import re
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import set_rls_context
from app.core.exceptions import ConflictError
from app.modules.auth.models import User
from app.modules.members.models import OrgRole, OrganizationMember
from app.modules.members.permissions import get_permissions_for_role
from app.modules.organizations.models import Organization
from app.modules.organizations.schemas import (
    OrganizationCreate,
    OrganizationSummaryResponse,
    OrganizationUpdate,
)


def _slugify(name: str) -> str:
    """Convert an organization name to a URL-safe lowercase slug."""
    base = re.sub(r"[^a-z0-9]+", "-", name.strip().lower()).strip("-")
    return base[:80] or "org"


def build_organization_summary(org: Organization, role: str) -> OrganizationSummaryResponse:
    perms = sorted(p.value for p in get_permissions_for_role(role))
    return OrganizationSummaryResponse(
        id=org.id,
        name=org.name,
        slug=org.slug,
        created_at=org.created_at,
        updated_at=org.updated_at,
        role=role,
        permissions=perms,
    )


def create_organization(db: Session, user: User, payload: OrganizationCreate) -> OrganizationSummaryResponse:
    """Create a new organization and assign the creator as its initial owner."""
    if payload.slug:
        slug = payload.slug
        if db.scalar(select(Organization).where(Organization.slug == slug)) is not None:
            raise ConflictError("Organization slug is already in use", code="slug_exists")
    else:
        base_slug = _slugify(payload.name)
        slug = base_slug
        if db.scalar(select(Organization).where(Organization.slug == slug)) is not None:
            slug = f"{base_slug}-{uuid.uuid4().hex[:6]}"

    org_id = uuid.uuid4()
    org = Organization(id=org_id, name=payload.name.strip(), slug=slug)
    db.add(org)
    db.flush()

    set_rls_context(db, org_id=org_id, user_id=user.id)
    member = OrganizationMember(
        organization_id=org_id,
        user_id=user.id,
        role=OrgRole.OWNER.value,
    )
    db.add(member)
    db.flush()

    dto = build_organization_summary(org, OrgRole.OWNER.value)
    db.commit()
    return dto


def list_user_organizations(db: Session, user: User) -> list[OrganizationSummaryResponse]:
    """List only organizations where the authenticated user holds a membership."""
    set_rls_context(db, org_id=None, user_id=user.id)
    rows = db.execute(
        select(Organization, OrganizationMember.role)
        .join(OrganizationMember, OrganizationMember.organization_id == Organization.id)
        .where(OrganizationMember.user_id == user.id)
        .order_by(Organization.created_at.asc())
    ).all()
    return [build_organization_summary(org, role) for org, role in rows]


def update_organization(
    db: Session,
    org: Organization,
    role: OrgRole,
    payload: OrganizationUpdate,
) -> OrganizationSummaryResponse:
    """Update organization profile fields under an authorized tenant context."""
    org.name = payload.name.strip()
    db.flush()
    dto = build_organization_summary(org, role.value)
    db.commit()
    return dto
