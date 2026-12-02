"use client";

import { FormEvent, useCallback, useEffect, useState } from "react";
import { AppShell } from "@/components/dashboard/AppShell";
import { useSessionWorkspace } from "@/hooks/useSessionWorkspace";
import { listDatasets } from "@/services/dataHub";
import {
  fetchAnalysisDetail,
  listAnalyses,
  runInvestigation,
} from "@/services/investigations";
import type { DatasetSummary } from "@/types/dataHub";
import type { AnalysisDetail, AnalysisSummary } from "@/types/investigations";

const STRENGTH_BADGE: Record<string, string> = {
  strong: "bg-emerald-50 text-emerald-700 border-emerald-200",
  moderate: "bg-amber-50 text-amber-700 border-amber-200",
  weak: "bg-slate-100 text-slate-700 border-slate-200",
};

export default function InvestigationsPage() {
  const {
    user,
    organizations,
    activeOrganization,
    loading,
    selectOrganization,
    logout,
  } = useSessionWorkspace();

  const [analyses, setAnalyses] = useState<AnalysisSummary[]>([]);
  const [datasets, setDatasets] = useState<DatasetSummary[]>([]);
  const [selected, setSelected] = useState<AnalysisDetail | null>(null);
  const [question, setQuestion] = useState("");
  const [datasetId, setDatasetId] = useState("");
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const canAnalyze =
    activeOrganization?.permissions.includes("analyses:create") ?? false;

  const loadData = useCallback(async () => {
    if (!activeOrganization) return;
    setError(null);
    try {
      const [history, dsList] = await Promise.all([
        listAnalyses(activeOrganization.id),
        listDatasets(activeOrganization.id),
      ]);
      setAnalyses(history);
      setDatasets(dsList);
      if (history.length > 0) {
        const detail = await fetchAnalysisDetail(history[0].id);
        setSelected(detail);
      } else {
        setSelected(null);
      }
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to load investigations"
      );
    }
  }, [activeOrganization]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  async function handleInvestigate(event: FormEvent) {
    event.preventDefault();
    if (!activeOrganization || !question.trim()) return;
    setRunning(true);
    setError(null);
    try {
      const created = await runInvestigation(activeOrganization.id, {
        question: question.trim(),
        ...(datasetId ? { dataset_id: datasetId } : {}),
      });
      setSelected(created);
      setAnalyses((prev) => [created, ...prev]);
      setQuestion("");
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to run investigation"
      );
    } finally {
      setRunning(false);
    }
  }

  async function handleSelectAnalysis(id: string) {
    setError(null);
    try {
      const detail = await fetchAnalysisDetail(id);
      setSelected(detail);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to load analysis detail"
      );
    }
  }

  if (loading || !user) {
    return (
      <main className="flex min-h-screen items-center justify-center bg-slate-50 text-sm text-slate-600">
        Loading investigations...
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
            Root-Cause Investigations
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Analyze trends, segment breakdowns, anomalies, supporting vs.
            contradicting evidence, and data gaps.
          </p>
        </header>

        {error && (
          <div className="rounded-lg border border-rose-200 bg-rose-50 p-4 text-sm text-rose-700">
            {error}
          </div>
        )}

        {!activeOrganization ? (
          <section className="rounded-xl border border-slate-200 bg-white p-6 text-sm text-slate-600">
            Select or create an organization in Overview first.
          </section>
        ) : (
          <>
            {canAnalyze && (
              <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
                <h2 className="text-base font-semibold text-slate-900">
                  Run Root-Cause Investigation
                </h2>
                <form
                  onSubmit={(e) => void handleInvestigate(e)}
                  className="mt-4 space-y-3"
                >
                  <input
                    type="text"
                    required
                    minLength={4}
                    value={question}
                    onChange={(e) => setQuestion(e.target.value)}
                    placeholder="Why did our sales decrease this month?"
                    className="w-full rounded-lg border border-slate-300 px-3.5 py-2 text-sm focus:border-slate-500 focus:outline-none"
                  />
                  <div className="flex flex-wrap items-center gap-3">
                    <select
                      value={datasetId}
                      onChange={(e) => setDatasetId(e.target.value)}
                      className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
                    >
                      <option value="">Auto-select best matching dataset</option>
                      {datasets.map((ds) => (
                        <option key={ds.id} value={ds.id}>
                          {ds.name} (v{ds.version})
                        </option>
                      ))}
                    </select>
                    <button
                      type="submit"
                      disabled={running || !question.trim()}
                      className="rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white transition hover:bg-slate-800 disabled:opacity-50"
                    >
                      {running ? "Investigating..." : "Investigate"}
                    </button>
                  </div>
                </form>
              </section>
            )}

            <div className="grid gap-6 lg:grid-cols-3">
              <aside className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
                <h2 className="text-sm font-semibold text-slate-900">
                  Investigation History
                </h2>
                {analyses.length === 0 ? (
                  <p className="mt-3 text-xs text-slate-500">
                    No investigations recorded yet.
                  </p>
                ) : (
                  <ul className="mt-3 space-y-2">
                    {analyses.map((a) => (
                      <li key={a.id}>
                        <button
                          type="button"
                          onClick={() => void handleSelectAnalysis(a.id)}
                          className={`w-full rounded-lg border p-3 text-left text-xs transition ${
                            selected?.id === a.id
                              ? "border-slate-900 bg-slate-50"
                              : "border-slate-200 hover:bg-slate-50"
                          }`}
                        >
                          <p className="font-medium text-slate-900 line-clamp-2">
                            {a.question}
                          </p>
                          <p className="mt-1 text-[11px] text-slate-500">
                            {a.metric_name ?? "No metric"} · {a.status}
                          </p>
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
              </aside>

              <div className="space-y-6 lg:col-span-2">
                {selected ? (
                  <>
                    <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm space-y-4">
                      <div className="flex flex-wrap items-start justify-between gap-2">
                        <div>
                          <p className="text-xs uppercase tracking-wider text-slate-500">
                            Metric: {selected.metric_name ?? "N/A"}
                          </p>
                          <h2 className="mt-1 text-lg font-semibold text-slate-900">
                            {selected.question}
                          </h2>
                        </div>
                        <span className="rounded-full border border-slate-200 bg-slate-50 px-3 py-1 text-xs font-medium text-slate-700">
                          {selected.status}
                        </span>
                      </div>

                      <p className="whitespace-pre-wrap text-sm text-slate-700">
                        {selected.summary}
                      </p>

                      {selected.findings_json.overall_delta && (
                        <div className="grid gap-3 sm:grid-cols-3">
                          <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs">
                            <p className="text-slate-500">
                              Prior ({selected.findings_json.overall_delta.previous_period})
                            </p>
                            <p className="mt-1 font-mono text-sm font-semibold text-slate-900">
                              {selected.findings_json.overall_delta.previous_value.toLocaleString()}
                            </p>
                          </div>
                          <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs">
                            <p className="text-slate-500">
                              Current ({selected.findings_json.overall_delta.current_period})
                            </p>
                            <p className="mt-1 font-mono text-sm font-semibold text-slate-900">
                              {selected.findings_json.overall_delta.current_value.toLocaleString()}
                            </p>
                          </div>
                          <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs">
                            <p className="text-slate-500">Net Change</p>
                            <p className="mt-1 font-mono text-sm font-semibold text-slate-900">
                              {selected.findings_json.overall_delta.delta.toLocaleString()}{" "}
                              {selected.findings_json.overall_delta.pct_change !== null
                                ? `(${selected.findings_json.overall_delta.pct_change}%)`
                                : ""}
                            </p>
                          </div>
                        </div>
                      )}
                    </section>

                    {(selected.findings_json.hypotheses?.length ?? 0) > 0 && (
                      <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm space-y-4">
                        <h3 className="text-base font-semibold text-slate-900">
                          Candidate Explanations &amp; Evidence
                        </h3>
                        {selected.findings_json.hypotheses?.map((h, idx) => (
                          <div
                            key={idx}
                            className="rounded-lg border border-slate-200 bg-slate-50 p-4 space-y-2.5"
                          >
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <h4 className="text-sm font-semibold text-slate-900">
                                {h.title}
                              </h4>
                              <span
                                className={`rounded-full border px-2.5 py-0.5 text-xs font-medium capitalize ${
                                  STRENGTH_BADGE[h.evidence_strength] ??
                                  STRENGTH_BADGE.weak
                                }`}
                              >
                                {h.evidence_strength} evidence
                              </span>
                            </div>
                            <p className="text-xs text-slate-700">{h.explanation}</p>

                            <div className="grid gap-3 md:grid-cols-2 text-xs">
                              <div>
                                <p className="font-semibold text-emerald-800">
                                  Supporting Evidence
                                </p>
                                <ul className="mt-1 list-disc space-y-1 pl-4 text-slate-700">
                                  {h.supporting_evidence.map((s, i) => (
                                    <li key={i}>{s}</li>
                                  ))}
                                </ul>
                              </div>
                              <div>
                                <p className="font-semibold text-amber-800">
                                  Contradicting Evidence
                                </p>
                                <ul className="mt-1 list-disc space-y-1 pl-4 text-slate-700">
                                  {h.contradicting_evidence.length > 0 ? (
                                    h.contradicting_evidence.map((c, i) => (
                                      <li key={i}>{c}</li>
                                    ))
                                  ) : (
                                    <li>None observed in current dataset.</li>
                                  )}
                                </ul>
                              </div>
                            </div>

                            <p className="text-[11px] italic text-slate-600">
                              {h.correlation_vs_causation_note}
                            </p>
                            {h.additional_data_required.length > 0 && (
                              <p className="text-[11px] text-slate-600">
                                <span className="font-semibold">To verify:</span>{" "}
                                {h.additional_data_required.join("; ")}
                              </p>
                            )}
                          </div>
                        ))}
                      </section>
                    )}

                    {(selected.findings_json.segments?.length ?? 0) > 0 && (
                      <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
                        <h3 className="text-base font-semibold text-slate-900">
                          Segment Breakdown
                        </h3>
                        <div className="mt-3 overflow-x-auto">
                          <table className="w-full text-left text-xs">
                            <thead className="border-b border-slate-200 uppercase text-slate-500">
                              <tr>
                                <th className="py-2 pr-3">Dimension</th>
                                <th className="py-2 pr-3">Segment</th>
                                <th className="py-2 pr-3">Prior</th>
                                <th className="py-2 pr-3">Current</th>
                                <th className="py-2">Delta</th>
                              </tr>
                            </thead>
                            <tbody className="divide-y divide-slate-100">
                              {selected.findings_json.segments?.map((seg, idx) => (
                                <tr key={idx}>
                                  <td className="py-2 pr-3 text-slate-500">
                                    {seg.dimension}
                                  </td>
                                  <td className="py-2 pr-3 font-medium text-slate-900">
                                    {seg.segment}
                                  </td>
                                  <td className="py-2 pr-3 font-mono text-slate-600">
                                    {seg.previous_value ?? "—"}
                                  </td>
                                  <td className="py-2 pr-3 font-mono text-slate-900">
                                    {seg.current_value}
                                  </td>
                                  <td className="py-2 font-mono text-slate-700">
                                    {seg.delta !== null && seg.delta !== undefined
                                      ? `${seg.delta} (${seg.pct_change ?? "n/a"}%)`
                                      : "—"}
                                  </td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      </section>
                    )}

                    {selected.limitations_json.length > 0 && (
                      <section className="rounded-xl border border-amber-200 bg-amber-50 p-5 text-xs text-amber-900">
                        <h3 className="font-semibold">
                          Limitations &amp; Uncertainty
                        </h3>
                        <ul className="mt-1.5 list-disc space-y-1 pl-4">
                          {selected.limitations_json.map((lim, i) => (
                            <li key={i}>{lim}</li>
                          ))}
                        </ul>
                      </section>
                    )}
                  </>
                ) : (
                  <section className="rounded-xl border border-slate-200 bg-white p-6 text-sm text-slate-500">
                    Select an investigation or run a new root-cause analysis above.
                  </section>
                )}
              </div>
            </div>
          </>
        )}
      </div>
    </AppShell>
  );
}
