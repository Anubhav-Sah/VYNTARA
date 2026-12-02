"use client";

import { FormEvent, useCallback, useEffect, useState } from "react";
import { AppShell } from "@/components/dashboard/AppShell";
import { useSessionWorkspace } from "@/hooks/useSessionWorkspace";
import { listAnalyses } from "@/services/investigations";
import {
  generateRecommendations,
  listRecommendations,
  updateRecommendationStatus,
} from "@/services/recommendations";
import type { AnalysisSummary } from "@/types/investigations";
import type {
  RecommendationItem,
  RecommendationPriority,
  RecommendationStatus,
} from "@/types/recommendations";

const PRIORITY_BADGE: Record<RecommendationPriority, string> = {
  high: "border-rose-200 bg-rose-50 text-rose-700",
  medium: "border-amber-200 bg-amber-50 text-amber-700",
  low: "border-slate-200 bg-slate-100 text-slate-700",
};

const STATUS_OPTIONS: RecommendationStatus[] = [
  "proposed",
  "accepted",
  "in_progress",
  "completed",
  "dismissed",
];

export default function RecommendationsPage() {
  const {
    user,
    organizations,
    activeOrganization,
    loading,
    selectOrganization,
    logout,
  } = useSessionWorkspace();

  const [recommendations, setRecommendations] = useState<RecommendationItem[]>(
    []
  );
  const [analyses, setAnalyses] = useState<AnalysisSummary[]>([]);
  const [selectedAnalysisId, setSelectedAnalysisId] = useState("");
  const [generating, setGenerating] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const canModify =
    activeOrganization?.permissions.includes("analyses:create") ?? false;

  const loadData = useCallback(async () => {
    if (!activeOrganization) return;
    setError(null);
    try {
      const [recs, hist] = await Promise.all([
        listRecommendations(activeOrganization.id),
        listAnalyses(activeOrganization.id),
      ]);
      setRecommendations(recs);
      const completed = hist.filter((a) => a.status === "completed");
      setAnalyses(completed);
      if (completed.length > 0 && !selectedAnalysisId) {
        setSelectedAnalysisId(completed[0].id);
      }
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to load recommendations"
      );
    }
  }, [activeOrganization, selectedAnalysisId]);

  useEffect(() => {
    setSelectedAnalysisId("");
    void loadData();
  }, [activeOrganization?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  async function handleGenerate(event: FormEvent) {
    event.preventDefault();
    if (!selectedAnalysisId) return;
    setGenerating(true);
    setError(null);
    try {
      await generateRecommendations(selectedAnalysisId);
      await loadData();
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Failed to generate recommendations"
      );
    } finally {
      setGenerating(false);
    }
  }

  async function handleStatusChange(id: string, status: RecommendationStatus) {
    setError(null);
    try {
      const updated = await updateRecommendationStatus(id, status);
      setRecommendations((prev) =>
        prev.map((r) => (r.id === id ? updated : r))
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update status");
    }
  }

  if (loading || !user) {
    return (
      <main className="flex min-h-screen items-center justify-center bg-slate-50 text-sm text-slate-600">
        Loading recommendations...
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
            Evidence-Based Recommendations
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Action plans generated directly from verified root-cause
            investigations, with evidence, expected impact, risks, and KPIs.
          </p>
        </header>

        {error && (
          <div className="rounded-lg border border-rose-200 bg-rose-50 p-4 text-sm text-rose-700">
            {error}
          </div>
        )}

        {activeOrganization && canModify && (
          <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
            <h2 className="text-base font-semibold text-slate-900">
              Generate Recommendations from Investigation
            </h2>
            {analyses.length === 0 ? (
              <p className="mt-2 text-sm text-slate-500">
                Complete a root-cause investigation first on the Investigations
                page.
              </p>
            ) : (
              <form
                onSubmit={(e) => void handleGenerate(e)}
                className="mt-4 flex flex-wrap gap-3"
              >
                <select
                  value={selectedAnalysisId}
                  onChange={(e) => setSelectedAnalysisId(e.target.value)}
                  className="min-w-[260px] flex-1 rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
                >
                  {analyses.map((a) => (
                    <option key={a.id} value={a.id}>
                      {a.question} ({a.metric_name ?? "Metric"})
                    </option>
                  ))}
                </select>
                <button
                  type="submit"
                  disabled={generating || !selectedAnalysisId}
                  className="rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
                >
                  {generating ? "Generating..." : "Generate Recommendations"}
                </button>
              </form>
            )}
          </section>
        )}

        {recommendations.length === 0 ? (
          <section className="rounded-xl border border-slate-200 bg-white p-6 text-sm text-slate-500">
            No recommendations generated yet.
          </section>
        ) : (
          <div className="space-y-4">
            {recommendations.map((rec) => (
              <article
                key={rec.id}
                className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm space-y-3"
              >
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <span
                      className={`inline-block rounded-full border px-2.5 py-0.5 text-xs font-medium uppercase ${PRIORITY_BADGE[rec.priority]}`}
                    >
                      {rec.priority} priority
                    </span>
                    <h2 className="mt-2 text-base font-semibold text-slate-900">
                      {rec.problem_identified}
                    </h2>
                  </div>

                  {canModify ? (
                    <select
                      value={rec.status}
                      onChange={(e) =>
                        void handleStatusChange(
                          rec.id,
                          e.target.value as RecommendationStatus
                        )
                      }
                      className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs capitalize"
                    >
                      {STATUS_OPTIONS.map((st) => (
                        <option key={st} value={st}>
                          {st.replace("_", " ")}
                        </option>
                      ))}
                    </select>
                  ) : (
                    <span className="rounded bg-slate-100 px-2.5 py-1 text-xs capitalize text-slate-700">
                      {rec.status.replace("_", " ")}
                    </span>
                  )}
                </div>

                <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-sm text-slate-800">
                  <span className="font-semibold">Recommended Action: </span>
                  {rec.recommended_action}
                </div>

                <p className="text-xs text-slate-700">
                  <span className="font-semibold">Why suggested: </span>
                  {rec.rationale}
                </p>

                <div className="grid gap-4 md:grid-cols-2 text-xs">
                  <div>
                    <p className="font-semibold text-slate-800">
                      Supporting Evidence
                    </p>
                    <ul className="mt-1 list-disc space-y-1 pl-4 text-slate-600">
                      {rec.supporting_evidence.map((ev, idx) => (
                        <li key={idx}>{ev}</li>
                      ))}
                    </ul>
                  </div>
                  <div>
                    <p className="font-semibold text-slate-800">
                      Potential Risks
                    </p>
                    <ul className="mt-1 list-disc space-y-1 pl-4 text-slate-600">
                      {rec.potential_risks.map((risk, idx) => (
                        <li key={idx}>{risk}</li>
                      ))}
                    </ul>
                  </div>
                </div>

                <div className="grid gap-3 border-t border-slate-100 pt-3 text-xs md:grid-cols-2">
                  <p className="text-slate-700">
                    <span className="font-semibold">Expected Benefit: </span>
                    {rec.expected_benefit ??
                      "Not directly estimable from current data."}
                  </p>
                  <p className="text-slate-700">
                    <span className="font-semibold">Success Metric: </span>
                    {rec.success_measurement}
                  </p>
                </div>
              </article>
            ))}
          </div>
        )}
      </div>
    </AppShell>
  );
}
