"use client";

import type { AnalyticsChartSpec } from "@/types/chat";

interface AnalyticsChartProps {
  spec: AnalyticsChartSpec;
  rows: Record<string, unknown>[];
}

const SERIES_COLORS = ["#0f172a", "#2563eb", "#059669"];

export function AnalyticsChart({ spec, rows }: AnalyticsChartProps) {
  const yKey = spec.y_keys[0];
  if (!yKey || rows.length < 2) return null;

  const points = rows.slice(0, 16).map((row) => ({
    label: String(row[spec.x_key] ?? "—"),
    value: Number(row[yKey] ?? 0),
  }));

  const maxValue = Math.max(...points.map((p) => Math.abs(p.value)), 1);

  if (spec.chart_type === "line") {
    const width = 460;
    const height = 160;
    const padX = 24;
    const padY = 20;
    const innerW = width - padX * 2;
    const innerH = height - padY * 2;

    const coords = points.map((pt, idx) => {
      const x =
        padX +
        (points.length === 1 ? innerW / 2 : (idx / (points.length - 1)) * innerW);
      const y = padY + innerH - (Math.max(0, pt.value) / maxValue) * innerH;
      return { ...pt, x, y };
    });
    const polyline = coords.map((c) => `${c.x},${c.y}`).join(" ");

    return (
      <div className="rounded-lg border border-slate-200 bg-white p-3">
        <p className="text-xs font-semibold text-slate-800">
          {spec.title} ({yKey} by {spec.x_key})
        </p>
        <svg viewBox={`0 0 ${width} ${height}`} className="mt-2 w-full">
          <polyline
            fill="none"
            stroke={SERIES_COLORS[1]}
            strokeWidth="2.5"
            points={polyline}
          />
          {coords.map((c, idx) => (
            <g key={idx}>
              <circle cx={c.x} cy={c.y} r="3.5" fill={SERIES_COLORS[0]} />
              <text
                x={c.x}
                y={height - 4}
                textAnchor="middle"
                className="fill-slate-500 text-[9px]"
              >
                {c.label.slice(0, 10)}
              </text>
            </g>
          ))}
        </svg>
      </div>
    );
  }

  return (
    <div className="rounded-lg border border-slate-200 bg-white p-3">
      <p className="text-xs font-semibold text-slate-800">
        {spec.title} ({yKey} by {spec.x_key})
      </p>
      <div className="mt-2.5 space-y-2">
        {points.map((pt, idx) => {
          const pct = Math.min(100, Math.max(2, (Math.max(0, pt.value) / maxValue) * 100));
          return (
            <div key={idx} className="space-y-0.5">
              <div className="flex items-center justify-between text-[11px] text-slate-700">
                <span className="truncate pr-2 font-medium">{pt.label}</span>
                <span className="font-mono text-slate-600">
                  {pt.value.toLocaleString()}
                </span>
              </div>
              <div className="h-2 w-full rounded-full bg-slate-100">
                <div
                  className="h-2 rounded-full bg-slate-800"
                  style={{ width: `${pct}%` }}
                />
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
