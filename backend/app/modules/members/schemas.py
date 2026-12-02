"""Pydantic schemas for organization membership management."""

from datetime import datetime
import uuid

from pydantic import BaseModel, EmailStr

from app.modules.members.models import OrgRole


class AddMemberRequest(BaseModel):
    """Add an existing registered user to an organization."""

    email: EmailStr
    role: OrgRole = OrgRole.MEMBER


class UpdateMemberRoleRequest(BaseModel):
    """Change a member's organization role."""

    role: OrgRole


class MemberResponse(BaseModel):
    """Organization member DTO."""

    id: uuid.UUID
    organization_id: uuid.UUID
    user_id: uuid.UUID
    email: EmailStr
    full_name: str
    role: OrgRole
    created_at: datetime
