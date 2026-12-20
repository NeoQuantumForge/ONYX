import type { ReactNode } from "react";
import {
  Area,
  AreaChart,
  CartesianGrid,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { ProvenanceMode } from "../../types/api";
import { ProvenanceBadge } from "../ProvenanceBadge";
import { StatusBadge } from "./StatusBadge";

export interface ChartEventMarker {
  ts: string;
  label: string;
  color?: string;
}

export interface LiveTimeSeriesChartProps {
  title: string;
  source: string;
  unit: string;
  mode: ProvenanceMode;
  points: [string, number][];
  strokeColor?: string;
  yDomain?: [number | "auto", number | "auto"];
  formatValue?: (value: number) => string;
  disconnected?: boolean;
  conditionsEmulated?: boolean;
  markers?: ChartEventMarker[];
  emptyMessage?: string;
  emptyAction?: ReactNode;
}

function formatClockLabel(isoTs: string): string {
  const parsed = new Date(isoTs);
  if (Number.isNaN(parsed.getTime())) {
    return isoTs.slice(11, 19) || isoTs;
  }
  return parsed.toISOString().slice(11, 19);
}

export function LiveTimeSeriesChart({
  title,
  source,
  unit,
  mode,
  points,
  strokeColor = "#22d3ee",
  yDomain = ["auto", "auto"],
  formatValue,
  disconnected = false,
  conditionsEmulated = false,
  markers = [],
  emptyMessage = "No probe samples recorded yet — run baseline telemetry to stream live frames.",
  emptyAction,
}: LiveTimeSeriesChartProps) {
  const chartData = points.map(([ts, value]) => ({
    ts,
    label: formatClockLabel(ts),
    value,
  }));
  const chartLabels = new Set(chartData.map((d) => d.label));
  const visibleMarkers = markers
    .map((m) => ({ ...m, xLabel: formatClockLabel(m.ts) }))
    .filter((m) => chartLabels.has(m.xLabel));

  const latestPoint = points.length > 0 ? points[points.length - 1] : null;
  const prevPoint = points.length >= 2 ? points[points.length - 2] : null;
  const latest = latestPoint ? latestPoint[1] : null;
  const latestClock = latestPoint ? formatClockLabel(latestPoint[0]) : null;
  const delta = latestPoint && prevPoint ? latestPoint[1] - prevPoint[1] : null;
  const formattedDelta =
    delta === null
      ? null
      : `${delta > 0 ? "+" : delta < 0 ? "" : "±"}${Math.abs(delta) < 0.05 ? "0.0" : delta.toFixed(Math.abs(delta) < 10 ? 2 : 1)}${unit ? ` ${unit}` : ""}`;
  const deltaToneClass =
    delta === null || Math.abs(delta) < 0.05
      ? "border-slate-700/80 bg-slate-900/70 text-slate-400"
      : delta > 0
        ? "border-amber-600/50 bg-amber-950/50 text-amber-300"
        : "border-emerald-600/50 bg-emerald-950/50 text-emerald-300";

  const formattedLatest =
    latest === null
      ? "—"
      : formatValue
        ? formatValue(latest)
        : `${latest.toFixed(1)} ${unit}`.trim();

  const gradientId = `onyx-area-${title.toLowerCase().replace(/[^a-z0-9]+/g, "-")}`;

  return (
    <section
      title={`Data source: ${source}`}
      data-source={source}
      className="rounded-lg border border-onyx-border bg-onyx-panel p-4"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="text-sm font-semibold text-slate-100">{title}</h3>
          <div className="mt-0.5 flex flex-wrap items-center gap-x-1.5 gap-y-0.5 font-mono text-[11px] text-slate-400">
            <span>
              source: {source} · {points.length} sample{points.length === 1 ? "" : "s"}
            </span>
            {latestClock && (
              <span
                className="inline-flex items-center gap-1 text-slate-300"
                data-testid={`chart-last-ts-${gradientId}`}
              >
                ·
                {!disconnected && (
                  <span
                    className="inline-block h-1.5 w-1.5 animate-pulse rounded-full bg-emerald-400"
                    aria-hidden="true"
                  />
                )}
                last {latestClock} UTC
              </span>
            )}
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-mono text-sm font-semibold text-cyan-300">{formattedLatest}</span>
          {formattedDelta && (
            <span
              title="Delta from previous sample"
              data-testid={`chart-delta-${gradientId}`}
              className={`rounded border px-1.5 py-0.5 font-mono text-[10px] ${deltaToneClass}`}
            >
              Δ {formattedDelta}
            </span>
          )}
          {disconnected && <StatusBadge variant="disconnected" label="STALE" />}
          <ProvenanceBadge mode={mode} conditionsEmulated={conditionsEmulated} />
        </div>
      </div>

      <div className="mt-3 h-44 w-full rounded border border-slate-800/90 bg-onyx-bg p-2">
        {chartData.length === 0 ? (
          <div className="flex h-full flex-col items-center justify-center gap-2 text-center font-mono text-xs text-slate-400">
            <span>{emptyMessage}</span>
            {emptyAction}
          </div>
        ) : (
          <ResponsiveContainer
            width="100%"
            height="100%"
            minWidth={0}
            initialDimension={{ width: 480, height: 160 }}
          >
            <AreaChart data={chartData} margin={{ top: 8, right: 8, left: -12, bottom: 0 }}>
              <defs>
                <linearGradient id={gradientId} x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor={strokeColor} stopOpacity={0.35} />
                  <stop offset="95%" stopColor={strokeColor} stopOpacity={0.02} />
                </linearGradient>
              </defs>
              <CartesianGrid stroke="#1e293b" strokeDasharray="3 3" vertical={false} />
              <XAxis
                dataKey="label"
                tick={{ fill: "#64748b", fontSize: 10, fontFamily: "monospace" }}
                axisLine={{ stroke: "#22304a" }}
                tickLine={false}
                minTickGap={24}
              />
              <YAxis
                domain={yDomain}
                tick={{ fill: "#64748b", fontSize: 10, fontFamily: "monospace" }}
                axisLine={{ stroke: "#22304a" }}
                tickLine={false}
                width={48}
              />
              <Tooltip
                contentStyle={{
                  backgroundColor: "#0f1624",
                  borderColor: "#22304a",
                  borderRadius: "6px",
                  fontSize: "11px",
                  fontFamily: "monospace",
                  color: "#e2e8f0",
                }}
                formatter={(val) => {
                  const num = typeof val === "number" ? val : Number(val);
                  return [
                    formatValue ? formatValue(num) : `${num.toFixed(1)} ${unit}`.trim(),
                    title,
                  ];
                }}
                labelFormatter={(lbl) => `UTC ${String(lbl)}`}
              />
              {visibleMarkers.map((m, idx) => (
                <ReferenceLine
                  key={`${m.ts}-${idx}`}
                  x={m.xLabel}
                  stroke={m.color ?? "#f59e0b"}
                  strokeDasharray="4 3"
                  label={{
                    value: m.label,
                    position: "insideTopRight",
                    fill: m.color ?? "#fbbf24",
                    fontSize: 9,
                  }}
                />
              ))}
              <Area
                type="monotone"
                dataKey="value"
                stroke={strokeColor}
                strokeWidth={2}
                fillOpacity={1}
                fill={`url(#${gradientId})`}
                isAnimationActive={false}
              />
            </AreaChart>
          </ResponsiveContainer>
        )}
      </div>
    </section>
  );
}
