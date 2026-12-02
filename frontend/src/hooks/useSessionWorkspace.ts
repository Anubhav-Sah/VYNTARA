"use client";

import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { getAccessToken, getActiveOrgId, setActiveOrgId } from "@/lib/auth";
import { fetchCurrentUser, logoutUser } from "@/services/auth";
import {
  createOrganization,
  listOrganizations,
} from "@/services/organizations";
import type { OrganizationSummary, User } from "@/types/auth";

export function useSessionWorkspace() {
  const router = useRouter();
  const [user, setUser] = useState<User | null>(null);
  const [organizations, setOrganizations] = useState<OrganizationSummary[]>([]);
  const [activeOrgId, setActiveOrgState] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadWorkspace = useCallback(async () => {
    if (!getAccessToken()) {
      router.replace("/login");
      return;
    }

    setLoading(true);
    setError(null);
    try {
      const [me, orgs] = await Promise.all([
        fetchCurrentUser(),
        listOrganizations(),
      ]);
      setUser(me);
      setOrganizations(orgs);

      const savedId = getActiveOrgId();
      const matched = orgs.find((org) => org.id === savedId) ?? orgs[0] ?? null;
      if (matched) {
        setActiveOrgId(matched.id);
        setActiveOrgState(matched.id);
      } else {
        setActiveOrgState(null);
      }
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to load workspace session"
      );
      if (!getAccessToken()) {
        router.replace("/login");
      }
    } finally {
      setLoading(false);
    }
  }, [router]);

  useEffect(() => {
    void loadWorkspace();
  }, [loadWorkspace]);

  const selectOrganization = useCallback((orgId: string) => {
    setActiveOrgId(orgId);
    setActiveOrgState(orgId);
  }, []);

  const handleCreateOrganization = useCallback(
    async (name: string) => {
      const created = await createOrganization({ name });
      setOrganizations((prev) => [...prev, created]);
      setActiveOrgId(created.id);
      setActiveOrgState(created.id);
      return created;
    },
    []
  );

  const handleLogout = useCallback(async () => {
    await logoutUser();
    router.replace("/login");
  }, [router]);

  const activeOrganization =
    organizations.find((org) => org.id === activeOrgId) ?? null;

  return {
    user,
    organizations,
    activeOrganization,
    loading,
    error,
    reload: loadWorkspace,
    selectOrganization,
    createOrganization: handleCreateOrganization,
    logout: handleLogout,
  };
}
