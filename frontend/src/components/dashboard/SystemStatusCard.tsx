"use client";

import { useCallback, useEffect, useState } from "react";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { getApiBaseUrl } from "@/lib/api";
import { fetchSystemHealth } from "@/services/system";
import type { HealthStatusResponse } from "@/types/system";

export function SystemStatusCard() {
  const [health, setHealth] = useState<HealthStatusResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState<boolean>(true);

  const loadHealth = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await fetchSystemHealth();
      setHealth(data);
    } catch (err) {
      setHealth(null);
      setError(
        err instanceof Error ? err.message : "Unable to reach backend API"
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadHealth();
  }, [loadHealth]);

  return (
    <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-4 border-b border-slate-100 pb-4">
        <div>
          <h2 className="text-base font-semibold text-slate-900">
            Backend & Infrastructure Health
          </h2>
          <p className="mt-1 text-xs text-slate-500">
            Endpoint: <code className="text-slate-700">{getApiBaseUrl()}/health</code>
          </p>
        </div>
        <button
          type="button"
          onClick={() => void loadHealth()}
          disabled={loading}
          className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 transition hover:bg-slate-50 disabled:opacity-50"
        >
          {loading ? "Checking..." : "Refresh Status"}
        </button>
      </div>

      {error ? (
        <div className="mt-4 rounded-lg border border-rose-200 bg-rose-50 p-4 text-sm text-rose-800">
          <div className="flex items-center justify-between">
            <span className="font-medium">Backend API unreachable</span>
            <StatusBadge label="Offline" variant="offline" />
          </div>
          <p className="mt-1 text-xs text-rose-700">
            {error}. Start the FastAPI server on port 8000 to verify live API
            connectivity.
          </p>
        </div>
      ) : health ? (
        <div className="mt-4 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="text-sm text-slate-700">
              <span className="font-medium text-slate-900">{health.app_name}</span>{" "}
              · Release v{health.release_line} ({health.version}) ·{" "}
              <span className="uppercase">{health.environment}</span>
            </div>
            <StatusBadge
              label={health.status === "ok" ? "All Systems Healthy" : "Degraded"}
              variant={health.status === "ok" ? "ok" : "degraded"}
            />
          </div>

          <div className="grid gap-3 sm:grid-cols-2">
            {Object.entries(health.checks).map(([name, check]) => (
              <div
                key={name}
                className="flex items-center justify-between rounded-lg border border-slate-200 bg-slate-50 px-4 py-3"
              >
                <div>
                  <p className="text-sm font-medium capitalize text-slate-900">
                    {name}
                  </p>
                  <p className="text-xs text-slate-500">{check.detail}</p>
                </div>
                <StatusBadge
                  label={check.healthy ? "Connected" : "Unavailable"}
                  variant={check.healthy ? "ok" : "offline"}
                />
              </div>
            ))}
          </div>
        </div>
      ) : (
        <p className="mt-4 text-sm text-slate-500">Checking backend services...</p>
      )}
    </section>
  );
}

