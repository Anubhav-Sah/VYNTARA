import { apiFetch } from "@/lib/api";
import type {
  OrganizationMember,
  OrganizationSummary,
  OrgRole,
} from "@/types/auth";

export async function listOrganizations(): Promise<OrganizationSummary[]> {
  return apiFetch<OrganizationSummary[]>("/organizations", { auth: true });
}

export async function createOrganization(input: {
  name: string;
  slug?: string;
}): Promise<OrganizationSummary> {
  return apiFetch<OrganizationSummary>("/organizations", {
    method: "POST",
    auth: true,
    body: JSON.stringify(input),
  });
}

export async function listMembers(
  organizationId: string
): Promise<OrganizationMember[]> {
  return apiFetch<OrganizationMember[]>(
    `/organizations/${organizationId}/members`,
    { auth: true }
  );
}

export async function addMember(
  organizationId: string,
  input: { email: string; role: OrgRole }
): Promise<OrganizationMember> {
  return apiFetch<OrganizationMember>(
    `/organizations/${organizationId}/members`,
    {
      method: "POST",
      auth: true,
      body: JSON.stringify(input),
    }
  );
}

export async function updateMemberRole(
  organizationId: string,
  memberId: string,
  role: OrgRole
): Promise<OrganizationMember> {
  return apiFetch<OrganizationMember>(
    `/organizations/${organizationId}/members/${memberId}`,
    {
      method: "PATCH",
      auth: true,
      body: JSON.stringify({ role }),
    }
  );
}

export async function removeMember(
  organizationId: string,
  memberId: string
): Promise<void> {
  return apiFetch<void>(
    `/organizations/${organizationId}/members/${memberId}`,
    {
      method: "DELETE",
      auth: true,
    }
  );
}
