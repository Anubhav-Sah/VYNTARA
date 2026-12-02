"""Role-based access control (RBAC) permission definitions."""

from enum import Enum

from app.modules.members.models import OrgRole


class Permission(str, Enum):
    """Fine-grained organization permissions."""

    DATA_UPLOAD = "data:upload"
    SOURCES_CONNECT = "sources:connect"
    MEMBERS_MANAGE = "members:manage"
    DATASETS_VIEW = "datasets:view"
    ANALYSES_CREATE = "analyses:create"
    CONVERSATIONS_ACCESS = "conversations:access"
    ORG_MANAGE = "org:manage"
    REPORTS_GENERATE = "reports:generate"


ROLE_PERMISSIONS: dict[OrgRole, frozenset[Permission]] = {
    OrgRole.OWNER: frozenset(Permission),
    OrgRole.ADMIN: frozenset(Permission),
    OrgRole.ANALYST: frozenset(
        {
            Permission.DATA_UPLOAD,
            Permission.DATASETS_VIEW,
            Permission.ANALYSES_CREATE,
            Permission.CONVERSATIONS_ACCESS,
            Permission.REPORTS_GENERATE,
        }
    ),
    OrgRole.MEMBER: frozenset(
        {
            Permission.DATASETS_VIEW,
            Permission.ANALYSES_CREATE,
            Permission.CONVERSATIONS_ACCESS,
        }
    ),
    OrgRole.VIEWER: frozenset(
        {
            Permission.DATASETS_VIEW,
            Permission.CONVERSATIONS_ACCESS,
        }
    ),
}


def get_permissions_for_role(role: str | OrgRole) -> frozenset[Permission]:
    """Return the permission set granted to a role."""
    resolved = role if isinstance(role, OrgRole) else OrgRole(role)
    return ROLE_PERMISSIONS[resolved]


def has_permission(role: str | OrgRole, permission: Permission) -> bool:
    """Check whether a role includes a required permission."""
    return permission in get_permissions_for_role(role)
