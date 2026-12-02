"""Shared FastAPI dependencies for configuration, DB sessions, auth, and tenant RBAC."""

from dataclasses import dataclass
import uuid

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.database import get_db, set_rls_context
from app.core.exceptions import ForbiddenError, UnauthorizedError
from app.core.security import decode_token
from app.modules.auth.models import User
from app.modules.members.models import OrgRole, OrganizationMember
from app.modules.members.permissions import Permission, get_permissions_for_role
from app.modules.organizations.models import Organization

_bearer_scheme = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class TenantContext:
    """Verified organization and RBAC context for the current request."""

    user: User
    organization: Organization
    membership: OrganizationMember
    role: OrgRole
    permissions: frozenset[Permission]


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    """Authenticate the bearer JWT access token and return the active user."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise UnauthorizedError("Missing bearer authentication token", code="missing_token")

    claims = decode_token(credentials.credentials, expected_type="access")
    try:
        user_id = uuid.UUID(claims["sub"])
    except (KeyError, ValueError) as exc:
        raise UnauthorizedError("Malformed token subject", code="invalid_token") from exc

    user = db.scalar(select(User).where(User.id == user_id))
    if user is None or not user.is_active:
        raise UnauthorizedError("User account is inactive or missing", code="inactive_user")
    return user


def get_tenant_context(
    organization_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TenantContext:
    """Verify organization membership and bind transaction-local PostgreSQL RLS context."""
    set_rls_context(db, org_id=organization_id, user_id=current_user.id)

    row = db.execute(
        select(OrganizationMember, Organization)
        .join(Organization, Organization.id == OrganizationMember.organization_id)
        .where(
            OrganizationMember.organization_id == organization_id,
            OrganizationMember.user_id == current_user.id,
        )
    ).first()

    if row is None:
        raise ForbiddenError(
            "You do not have access to this organization",
            code="organization_access_denied",
        )

    membership, organization = row
    role = OrgRole(membership.role)
    return TenantContext(
        user=current_user,
        organization=organization,
        membership=membership,
        role=role,
        permissions=get_permissions_for_role(role),
    )


def require_permission(permission: Permission):
    """Build a FastAPI dependency that enforces a specific organization permission."""

    def _permission_guard(tenant: TenantContext = Depends(get_tenant_context)) -> TenantContext:
        if permission not in tenant.permissions:
            raise ForbiddenError(
                f"Role '{tenant.role.value}' lacks required permission '{permission.value}'",
                code="insufficient_permissions",
            )
        return tenant

    return _permission_guard


__all__ = [
    "Settings",
    "TenantContext",
    "get_current_user",
    "get_db",
    "get_settings",
    "get_tenant_context",
    "require_permission",
]
