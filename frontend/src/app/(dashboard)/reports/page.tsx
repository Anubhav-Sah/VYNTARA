"use client";

import { FormEvent, useCallback, useEffect, useState } from "react";
import { AppShell } from "@/components/dashboard/AppShell";
import { useSessionWorkspace } from "@/hooks/useSessionWorkspace";
import { listAnalyses } from "@/services/investigations";
import { createReport, listReports } from "@/services/recommendations";
import type { AnalysisSummary } from "@/types/investigations";
import type { ReportItem } from "@/types/recommendations";

export default function ReportsPage() {
  const {
    user,
    organizations,
    activeOrganization,
    loading,
    selectOrganization,
    logout,
  } = useSessionWorkspace();

  const [reports, setReports] = useState<ReportItem[]>([]);
  const [analyses, setAnalyses] = useState<AnalysisSummary[]>([]);
  const [selectedReport, setSelectedReport] = useState<ReportItem | null>(null);
  const [analysisId, setAnalysisId] = useState("");
  const [title, setTitle] = useState("");
  const [generating, setGenerating] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const canGenerate =
    activeOrganization?.permissions.includes("reports:generate") ?? false;

  const loadReports = useCallback(async () => {
    if (!activeOrganization) return;
    setError(null);
    try {
      const [repList, anaList] = await Promise.all([
        listReports(activeOrganization.id),
        listAnalyses(activeOrganization.id),
      ]);
      setReports(repList);
      setAnalyses(anaList);
      setSelectedReport((prev) =>
        prev && repList.some((r) => r.id === prev.id)
          ? prev
          : repList[0] ?? null
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load reports");
    }
  }, [activeOrganization]);

  useEffect(() => {
    setSelectedReport(null);
    setAnalysisId("");
    void loadReports();
  }, [activeOrganization?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  async function handleGenerateReport(event: FormEvent) {
    event.preventDefault();
    if (!activeOrganization) return;
    setGenerating(true);
    setError(null);
    try {
      const created = await createReport({
        organization_id: activeOrganization.id,
        ...(analysisId ? { analysis_id: analysisId } : {}),
        ...(title.trim() ? { title: title.trim() } : {}),
        report_type: analysisId ? "investigation_report" : "executive_summary",
      });
      setReports((prev) => [created, ...prev]);
      setSelectedReport(created);
      setTitle("");
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to generate report"
      );
    } finally {
      setGenerating(false);
    }
  }

  function handleDownloadMarkdown(report: ReportItem) {
    const blob = new Blob([report.content_markdown], { type: "text/markdown" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `${report.title.toLowerCase().replace(/[^a-z0-9]+/g, "-")}.md`;
    link.click();
    URL.revokeObjectURL(url);
  }

  if (loading || !user) {
    return (
      <main className="flex min-h-screen items-center justify-center bg-slate-50 text-sm text-slate-600">
        Loading reports...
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
      <div className="mx-auto max-w-5xl space-y-6">
        <header>
          <h1 className="text-2xl font-semibold text-slate-900">
            Intelligence Reports
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Compile verified investigations, evidence, recommendations, and
            limitations into shareable Markdown reports.
          </p>
        </header>

        {error && (
          <div className="rounded-lg border border-rose-200 bg-rose-50 p-4 text-sm text-rose-700">
            {error}
          </div>
        )}

        {activeOrganization && canGenerate && (
          <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
            <h2 className="text-base font-semibold text-slate-900">
              Generate Report
            </h2>
            <form
              onSubmit={(e) => void handleGenerateReport(e)}
              className="mt-4 space-y-3"
            >
              <div className="grid gap-3 md:grid-cols-2">
                <input
                  type="text"
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  placeholder="Optional custom report title..."
                  className="rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-slate-500 focus:outline-none"
                />
                <select
                  value={analysisId}
                  onChange={(e) => setAnalysisId(e.target.value)}
                  className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
                >
                  <option value="">Executive Summary (latest recs)</option>
                  {analyses.map((a) => (
                    <option key={a.id} value={a.id}>
                      Investigation: {a.question}
                    </option>
                  ))}
                </select>
              </div>
              <button
                type="submit"
                disabled={generating}
                className="rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
              >
                {generating ? "Generating..." : "Generate Report"}
              </button>
            </form>
          </section>
        )}

        <div className="grid gap-6 lg:grid-cols-3">
          <aside className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <h2 className="text-sm font-semibold text-slate-900">
              Saved Reports
            </h2>
            {reports.length === 0 ? (
              <p className="mt-3 text-xs text-slate-500">
                No reports generated yet.
              </p>
            ) : (
              <ul className="mt-3 space-y-2">
                {reports.map((rep) => (
                  <li key={rep.id}>
                    <button
                      type="button"
                      onClick={() => setSelectedReport(rep)}
                      className={`w-full rounded-lg border p-3 text-left text-xs transition ${
                        selectedReport?.id === rep.id
                          ? "border-slate-900 bg-slate-50"
                          : "border-slate-200 hover:bg-slate-50"
                      }`}
                    >
                      <p className="font-medium text-slate-900 line-clamp-2">
                        {rep.title}
                      </p>
                      <p className="mt-1 text-[11px] text-slate-500">
                        {new Date(rep.created_at).toLocaleDateString()}
                      </p>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </aside>

          <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm lg:col-span-2">
            {selectedReport ? (
              <div className="space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 pb-3">
                  <div>
                    <h2 className="text-lg font-semibold text-slate-900">
                      {selectedReport.title}
                    </h2>
                    <p className="text-xs text-slate-500">
                      Type: {selectedReport.report_type}
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => handleDownloadMarkdown(selectedReport)}
                    className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
                  >
                    Download .md
                  </button>
                </div>
                <pre className="whitespace-pre-wrap rounded-lg border border-slate-200 bg-slate-50 p-4 font-mono text-xs text-slate-800">
                  {selectedReport.content_markdown}
                </pre>
              </div>
            ) : (
              <p className="text-sm text-slate-500">
                Select or generate a report to view its contents.
              </p>
            )}
          </section>
        </div>
      </div>
    </AppShell>
  );
}
