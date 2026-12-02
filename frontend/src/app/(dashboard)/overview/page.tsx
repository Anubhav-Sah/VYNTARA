"use client";

import { FormEvent, useState } from "react";
import { AppShell } from "@/components/dashboard/AppShell";
import { SystemStatusCard } from "@/components/dashboard/SystemStatusCard";
import { useSessionWorkspace } from "@/hooks/useSessionWorkspace";

export default function OverviewPage() {
  const {
    user,
    organizations,
    activeOrganization,
    loading,
    error,
    selectOrganization,
    createOrganization,
    logout,
  } = useSessionWorkspace();

  const [orgName, setOrgName] = useState("");
  const [creating, setCreating] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  async function handleCreateOrg(event: FormEvent) {
    event.preventDefault();
    if (!orgName.trim()) return;
    setCreating(true);
    setFormError(null);
    try {
      await createOrganization(orgName.trim());
      setOrgName("");
    } catch (err) {
      setFormError(
        err instanceof Error ? err.message : "Failed to create organization"
      );
    } finally {
      setCreating(false);
    }
  }

  if (loading || !user) {
    return (
      <main className="flex min-h-screen items-center justify-center bg-slate-50 text-sm text-slate-600">
        Loading workspace...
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
            Organization Overview
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Manage your tenant context, active role permissions, and platform
            health.
          </p>
        </header>

        {error && (
          <div className="rounded-lg border border-rose-200 bg-rose-50 p-4 text-sm text-rose-700">
            {error}
          </div>
        )}

        <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
          <h2 className="text-base font-semibold text-slate-900">
            Active Organization
          </h2>

          {activeOrganization ? (
            <div className="mt-4 space-y-3">
              <div className="grid gap-4 sm:grid-cols-3">
                <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                  <p className="text-xs text-slate-500">Organization</p>
                  <p className="mt-1 text-sm font-semibold text-slate-900">
                    {activeOrganization.name}
                  </p>
                </div>
                <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                  <p className="text-xs text-slate-500">Slug</p>
                  <p className="mt-1 font-mono text-sm text-slate-800">
                    {activeOrganization.slug}
                  </p>
                </div>
                <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                  <p className="text-xs text-slate-500">Your Role</p>
                  <p className="mt-1 text-sm font-semibold capitalize text-slate-900">
                    {activeOrganization.role}
                  </p>
                </div>
              </div>

              <div>
                <p className="text-xs font-medium text-slate-500">
                  Granted Permissions
                </p>
                <div className="mt-2 flex flex-wrap gap-2">
                  {activeOrganization.permissions.map((perm) => (
                    <span
                      key={perm}
                      className="rounded-md border border-slate-200 bg-slate-50 px-2.5 py-1 font-mono text-xs text-slate-700"
                    >
                      {perm}
                    </span>
                  ))}
                </div>
              </div>
            </div>
          ) : (
            <p className="mt-2 text-sm text-slate-600">
              You do not belong to an organization yet. Create your first
              organization below.
            </p>
          )}
        </section>

        <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
          <h2 className="text-base font-semibold text-slate-900">
            Create New Organization
          </h2>
          {formError && (
            <p className="mt-2 text-sm text-rose-600">{formError}</p>
          )}
          <form
            onSubmit={(e) => void handleCreateOrg(e)}
            className="mt-4 flex flex-wrap gap-3"
          >
            <input
              type="text"
              required
              minLength={2}
              value={orgName}
              onChange={(e) => setOrgName(e.target.value)}
              placeholder="Acme Analytics Corp"
              className="min-w-[240px] flex-1 rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-slate-500 focus:outline-none"
            />
            <button
              type="submit"
              disabled={creating}
              className="rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white transition hover:bg-slate-800 disabled:opacity-50"
            >
              {creating ? "Creating..." : "Create Organization"}
            </button>
          </form>
        </section>

        <SystemStatusCard />
      </div>
    </AppShell>
  );
}
