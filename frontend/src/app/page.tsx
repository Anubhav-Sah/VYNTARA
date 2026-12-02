import Link from "next/link";
import { SystemStatusCard } from "@/components/dashboard/SystemStatusCard";

const MILESTONE_STATUS = [
  { id: "M0", name: "Project Foundation", state: "Completed" },
  { id: "M1", name: "Authentication & Multi-Tenancy", state: "Completed" },
  { id: "M2", name: "Centralized Data Hub", state: "Completed" },
  { id: "M3", name: "Universal Chat Foundation", state: "Completed" },
  { id: "M4", name: "Document Intelligence (RAG)", state: "Completed" },
  { id: "M5", name: "Structured Data Analytics", state: "Completed" },
  { id: "M6", name: "Root-Cause Investigation", state: "Completed" },
  { id: "M7", name: "Recommendation Engine & Reports", state: "Completed" },
  { id: "M8", name: "External Integrations", state: "Completed" },
];

export default function HomePage() {
  const version = process.env.NEXT_PUBLIC_APP_VERSION ?? "1.0.0-m1";

  return (
    <main className="mx-auto max-w-4xl px-6 py-12">
      <header className="mb-8 flex flex-wrap items-start justify-between gap-4">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wider text-slate-500">
            Enterprise Intelligence Platform · Release v1.0
          </p>
          <h1 className="mt-1 text-3xl font-semibold tracking-tight text-slate-900">
            Vyntara Platform
          </h1>
          <p className="mt-2 max-w-2xl text-sm text-slate-600">
            Multi-tenant, evidence-driven enterprise intelligence workspace.
            Sign in or create an organization to manage team roles and tenant
            isolation.
          </p>
          <div className="mt-4 flex flex-wrap gap-3">
            <Link
              href="/login"
              className="rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white transition hover:bg-slate-800"
            >
              Sign in
            </Link>
            <Link
              href="/register"
              className="rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 transition hover:bg-slate-50"
            >
              Create account
            </Link>
            <Link
              href="/overview"
              className="rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 transition hover:bg-slate-50"
            >
              Open Workspace
            </Link>
          </div>
        </div>
        <span className="rounded-lg border border-slate-200 bg-white px-3 py-1.5 font-mono text-xs font-medium text-slate-700 shadow-sm">
          version {version}
        </span>
      </header>

      <div className="space-y-6">
        <SystemStatusCard />

        <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
          <h2 className="text-base font-semibold text-slate-900">
            v1.0 Build Roadmap
          </h2>
          <p className="mt-1 text-xs text-slate-500">
            Incremental milestone progression — features are verified before
            advancing.
          </p>
          <ul className="mt-4 divide-y divide-slate-100">
            {MILESTONE_STATUS.map((item) => (
              <li
                key={item.id}
                className="flex items-center justify-between py-2.5 text-sm"
              >
                <span className="text-slate-800">
                  <span className="mr-2 font-mono text-xs font-semibold text-slate-500">
                    {item.id}
                  </span>
                  {item.name}
                </span>
                <span className="text-xs font-medium text-slate-500">
                  {item.state}
                </span>
              </li>
            ))}
          </ul>
        </section>
      </div>
    </main>
  );
}
