"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import type { OrganizationSummary, User } from "@/types/auth";

interface AppShellProps {
  user: User;
  organizations: OrganizationSummary[];
  activeOrganization: OrganizationSummary | null;
  onSelectOrganization: (orgId: string) => void;
  onLogout: () => Promise<void>;
  children: React.ReactNode;
}

const NAV_ITEMS = [
  { href: "/overview", label: "Overview" },
  { href: "/chat", label: "AI Chat" },
  { href: "/data-hub", label: "Data Hub" },
  { href: "/investigations", label: "Investigations" },
  { href: "/recommendations", label: "Recommendations" },
  { href: "/reports", label: "Reports" },
  { href: "/team", label: "Team Members" },
];

export function AppShell({
  user,
  organizations,
  activeOrganization,
  onSelectOrganization,
  onLogout,
  children,
}: AppShellProps) {
  const pathname = usePathname();
  const version = process.env.NEXT_PUBLIC_APP_VERSION ?? "1.0.0-m1";

  return (
    <div className="flex min-h-screen bg-slate-50">
      <aside className="flex w-64 flex-col border-r border-slate-200 bg-white">
        <div className="border-b border-slate-200 px-5 py-4">
          <div className="flex items-center justify-between">
            <span className="text-base font-semibold tracking-tight text-slate-900">
              Vyntara
            </span>
            <span className="rounded bg-slate-100 px-2 py-0.5 font-mono text-[11px] text-slate-600">
              {version}
            </span>
          </div>
          <p className="mt-1 text-xs text-slate-500">Enterprise Intelligence</p>
        </div>

        <div className="border-b border-slate-200 px-4 py-3">
          <label
            htmlFor="org-switcher"
            className="block text-[11px] font-medium uppercase tracking-wider text-slate-500"
          >
            Organization
          </label>
          {organizations.length > 0 ? (
            <select
              id="org-switcher"
              value={activeOrganization?.id ?? ""}
              onChange={(e) => onSelectOrganization(e.target.value)}
              className="mt-1.5 w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-sm text-slate-900 focus:border-slate-500 focus:outline-none"
            >
              {organizations.map((org) => (
                <option key={org.id} value={org.id}>
                  {org.name} ({org.role})
                </option>
              ))}
            </select>
          ) : (
            <p className="mt-1.5 text-xs text-slate-500">
              No organizations yet
            </p>
          )}
        </div>

        <nav className="flex-1 space-y-1 px-3 py-4">
          {NAV_ITEMS.map((item) => {
            const active = pathname === item.href;
            return (
              <Link
                key={item.href}
                href={item.href}
                className={`block rounded-lg px-3 py-2 text-sm font-medium transition ${
                  active
                    ? "bg-slate-900 text-white"
                    : "text-slate-700 hover:bg-slate-100"
                }`}
              >
                {item.label}
              </Link>
            );
          })}
          <Link
            href="/"
            className="block rounded-lg px-3 py-2 text-sm font-medium text-slate-500 transition hover:bg-slate-100"
          >
            System Health
          </Link>
        </nav>

        <div className="border-t border-slate-200 p-4">
          <p className="truncate text-sm font-medium text-slate-900">
            {user.full_name}
          </p>
          <p className="truncate text-xs text-slate-500">{user.email}</p>
          <button
            type="button"
            onClick={() => void onLogout()}
            className="mt-3 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-700 transition hover:bg-slate-50"
          >
            Sign Out
          </button>
        </div>
      </aside>

      <main className="flex-1 p-8">{children}</main>
    </div>
  );
}
