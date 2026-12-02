"use client";

import { ChatWorkspace } from "@/components/chat/ChatWorkspace";
import { AppShell } from "@/components/dashboard/AppShell";
import { useSessionWorkspace } from "@/hooks/useSessionWorkspace";

export default function ChatPage() {
  const {
    user,
    organizations,
    activeOrganization,
    loading,
    selectOrganization,
    logout,
  } = useSessionWorkspace();

  if (loading || !user) {
    return (
      <main className="flex min-h-screen items-center justify-center bg-slate-50 text-sm text-slate-600">
        Loading chat workspace...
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
      {activeOrganization ? (
        <ChatWorkspace organization={activeOrganization} />
      ) : (
        <section className="mx-auto max-w-2xl rounded-xl border border-slate-200 bg-white p-6 text-sm text-slate-600">
          Create or select an organization in Overview before starting a
          conversation.
        </section>
      )}
    </AppShell>
  );
}
