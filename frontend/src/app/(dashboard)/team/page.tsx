"use client";

import { FormEvent, useCallback, useEffect, useState } from "react";
import { AppShell } from "@/components/dashboard/AppShell";
import { useSessionWorkspace } from "@/hooks/useSessionWorkspace";
import {
  addMember,
  listMembers,
  removeMember,
  updateMemberRole,
} from "@/services/organizations";
import type { OrganizationMember, OrgRole } from "@/types/auth";

const ASSIGNABLE_ROLES: OrgRole[] = [
  "owner",
  "admin",
  "analyst",
  "member",
  "viewer",
];

export default function TeamPage() {
  const {
    user,
    organizations,
    activeOrganization,
    loading,
    selectOrganization,
    logout,
  } = useSessionWorkspace();

  const [members, setMembers] = useState<OrganizationMember[]>([]);
  const [loadingMembers, setLoadingMembers] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [inviteEmail, setInviteEmail] = useState("");
  const [inviteRole, setInviteRole] = useState<OrgRole>("member");
  const [submitting, setSubmitting] = useState(false);

  const canManageMembers =
    activeOrganization?.permissions.includes("members:manage") ?? false;

  const loadMembers = useCallback(async () => {
    if (!activeOrganization) {
      setMembers([]);
      return;
    }
    setLoadingMembers(true);
    setError(null);
    try {
      const data = await listMembers(activeOrganization.id);
      setMembers(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load members");
    } finally {
      setLoadingMembers(false);
    }
  }, [activeOrganization]);

  useEffect(() => {
    void loadMembers();
  }, [loadMembers]);

  async function handleAddMember(event: FormEvent) {
    event.preventDefault();
    if (!activeOrganization) return;
    setSubmitting(true);
    setError(null);
    try {
      const created = await addMember(activeOrganization.id, {
        email: inviteEmail,
        role: inviteRole,
      });
      setMembers((prev) => [...prev, created]);
      setInviteEmail("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to add member");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleRoleChange(memberId: string, role: OrgRole) {
    if (!activeOrganization) return;
    setError(null);
    try {
      const updated = await updateMemberRole(
        activeOrganization.id,
        memberId,
        role
      );
      setMembers((prev) =>
        prev.map((m) => (m.id === memberId ? updated : m))
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to update role");
    }
  }

  async function handleRemove(memberId: string) {
    if (!activeOrganization) return;
    setError(null);
    try {
      await removeMember(activeOrganization.id, memberId);
      setMembers((prev) => prev.filter((m) => m.id !== memberId));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to remove member");
    }
  }

  if (loading || !user) {
    return (
      <main className="flex min-h-screen items-center justify-center bg-slate-50 text-sm text-slate-600">
        Loading team workspace...
      </main>
    );
  }

  return (
    <AppShell
      user={user}
      organizations={organizations}
      activeOrganization={activeOrganization}
      onSelectOrganization={selectOrganization}
      onLogout={logout}
    >
      <div className="mx-auto max-w-4xl space-y-6">
        <header>
          <h1 className="text-2xl font-semibold text-slate-900">
            Team Members
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            {activeOrganization
              ? `Tenant members and RBAC roles for ${activeOrganization.name}`
              : "Create or select an organization in Overview to manage team members."}
          </p>
        </header>

        {error && (
          <div className="rounded-lg border border-rose-200 bg-rose-50 p-4 text-sm text-rose-700">
            {error}
          </div>
        )}

        {activeOrganization && canManageMembers && (
          <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
            <h2 className="text-base font-semibold text-slate-900">
              Add Registered Member
            </h2>
            <form
              onSubmit={(e) => void handleAddMember(e)}
              className="mt-4 flex flex-wrap gap-3"
            >
              <input
                type="email"
                required
                value={inviteEmail}
                onChange={(e) => setInviteEmail(e.target.value)}
                placeholder="colleague@company.com"
                className="min-w-[220px] flex-1 rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-slate-500 focus:outline-none"
              />
              <select
                value={inviteRole}
                onChange={(e) => setInviteRole(e.target.value as OrgRole)}
                className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
              >
                {ASSIGNABLE_ROLES.filter(
                  (role) =>
                    role !== "owner" || activeOrganization.role === "owner"
                ).map((role) => (
                  <option key={role} value={role}>
                    {role}
                  </option>
                ))}
              </select>
              <button
                type="submit"
                disabled={submitting}
                className="rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white transition hover:bg-slate-800 disabled:opacity-50"
              >
                {submitting ? "Adding..." : "Add Member"}
              </button>
            </form>
          </section>
        )}

        {activeOrganization && (
          <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
            <h2 className="text-base font-semibold text-slate-900">Members</h2>
            {loadingMembers ? (
              <p className="mt-4 text-sm text-slate-500">Loading members...</p>
            ) : (
              <div className="mt-4 overflow-x-auto">
                <table className="w-full text-left text-sm">
                  <thead className="border-b border-slate-200 text-xs uppercase text-slate-500">
                    <tr>
                      <th className="py-2 pr-4">Name</th>
                      <th className="py-2 pr-4">Email</th>
                      <th className="py-2 pr-4">Role</th>
                      {canManageMembers && <th className="py-2">Actions</th>}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {members.map((member) => (
                      <tr key={member.id}>
                        <td className="py-3 pr-4 font-medium text-slate-900">
                          {member.full_name}
                        </td>
                        <td className="py-3 pr-4 text-slate-600">
                          {member.email}
                        </td>
                        <td className="py-3 pr-4">
                          {canManageMembers ? (
                            <select
                              value={member.role}
                              onChange={(e) =>
                                void handleRoleChange(
                                  member.id,
                                  e.target.value as OrgRole
                                )
                              }
                              className="rounded border border-slate-300 bg-white px-2 py-1 text-xs capitalize"
                            >
                              {ASSIGNABLE_ROLES.map((role) => (
                                <option key={role} value={role}>
                                  {role}
                                </option>
                              ))}
                            </select>
                          ) : (
                            <span className="capitalize text-slate-700">
                              {member.role}
                            </span>
                          )}
                        </td>
                        {canManageMembers && (
                          <td className="py-3">
                            <button
                              type="button"
                              onClick={() => void handleRemove(member.id)}
                              className="text-xs font-medium text-rose-600 hover:underline"
                            >
                              Remove
                            </button>
                          </td>
                        )}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        )}
      </div>
    </AppShell>
  );
}
