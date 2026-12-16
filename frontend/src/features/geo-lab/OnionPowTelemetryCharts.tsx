import {
  Area,
  CartesianGrid,
  ComposedChart,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { DataTable, type Column } from "../../components/ui/DataTable";
import { ProvenanceBadge } from "../../components/ProvenanceBadge";
import { useGeoStore } from "../../stores/geoStore";
import type { OnionPowTelemetryPointModel } from "../../types/api";

export interface OnionPowTelemetryChartsProps {
  compact?: boolean;
}

/**
 * Phase 16 live telemetry plots for Tor v3 Onion Service Equi-X PoW DoS Defense:
 * 1. Dynamic Equi-X Puzzle Effort Scaling (suggested_effort & equix_solve_ms)
 * 2. Priority-Queue Throttling (flood offered vs. throttled vs. admitted & pqueue depth)
 * 3. Legitimate Client Survival Latency & Survival Rate (%)
 * All series are driven strictly by backend `/api/v1/geo/state` -> `onion_pow.telemetry_series`.
 */
export function OnionPowTelemetryCharts({ compact = false }: OnionPowTelemetryChartsProps) {
  const onionPow = useGeoStore((s) => s.onionPow);
  const series = onionPow.telemetry_series;

  const chartHeight = compact ? 150 : 190;

  return (
    <div data-testid="onion-pow-telemetry-charts" className="space-y-3 font-mono text-[11px]">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-300">
          Equi-X Effort Scaling · Priority-Queue Throttling · Legitimate Client Survival Telemetry
        </div>
        <div className="flex items-center gap-1.5">
          <span className="text-[10px] text-slate-400">
            Queue Cap: {onionPow.pow_queue_rate}/s · Burst: {onionPow.pow_queue_burst}
          </span>
          <ProvenanceBadge mode={onionPow.telemetry_mode} />
        </div>
      </div>

      {series.length === 0 ? (
        <div className="rounded border border-dashed border-slate-800 bg-slate-950/60 p-3 text-xs text-slate-400">
          Trigger <strong>Launch Onion Intro-Point Flood</strong> or{" "}
          <strong>Toggle Equi-X PoW Defense</strong> to stream dynamic Equi-X effort scaling,
          priority-queue throttling, and legitimate client survival latency telemetry.
        </div>
      ) : (
        <div className={`grid grid-cols-1 gap-3 ${compact ? "" : "lg:grid-cols-3"}`}>
          {/* Chart 1: Dynamic Equi-X Puzzle Effort Scaling */}
          <div
            data-testid="onion-pow-effort-chart"
            className="rounded border border-slate-800 bg-slate-950/70 p-2.5"
          >
            <div className="mb-1.5 flex items-center justify-between text-[10px]">
              <span className="font-semibold uppercase text-cyan-300">
                1. Equi-X Puzzle Effort Scaling
              </span>
              <span className="text-slate-400">
                Peak {Math.max(...series.map((p) => p.suggested_effort))}
              </span>
            </div>
            <div style={{ width: "100%", height: chartHeight }}>
              <ResponsiveContainer width="100%" height="100%" minWidth={0}>
                <ComposedChart data={series} margin={{ top: 4, right: 8, left: -12, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                  <XAxis dataKey="t_s" tick={{ fontSize: 9, fill: "#94a3b8" }} unit="s" />
                  <YAxis yAxisId="effort" tick={{ fontSize: 9, fill: "#22D3EE" }} />
                  <YAxis
                    yAxisId="solve"
                    orientation="right"
                    tick={{ fontSize: 9, fill: "#A78BFA" }}
                    unit="ms"
                  />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: "#0f172a",
                      borderColor: "#334155",
                      color: "#e2e8f0",
                      fontSize: "10px",
                    }}
                  />
                  <Legend wrapperStyle={{ fontSize: "9px" }} />
                  <Area
                    yAxisId="effort"
                    type="monotone"
                    dataKey="suggested_effort"
                    name="Equi-X Effort"
                    stroke="#22D3EE"
                    fill="#0891B2"
                    fillOpacity={0.28}
                    strokeWidth={2}
                    isAnimationActive={false}
                  />
                  <Line
                    yAxisId="solve"
                    type="monotone"
                    dataKey="equix_solve_ms"
                    name="Solve Time (ms)"
                    stroke="#A78BFA"
                    dot={false}
                    strokeWidth={1.8}
                    isAnimationActive={false}
                  />
                </ComposedChart>
              </ResponsiveContainer>
            </div>
          </div>

          {/* Chart 2: Priority-Queue Throttling */}
          <div
            data-testid="onion-pow-pqueue-chart"
            className="rounded border border-slate-800 bg-slate-950/70 p-2.5"
          >
            <div className="mb-1.5 flex items-center justify-between text-[10px]">
              <span className="font-semibold uppercase text-amber-300">
                2. Priority-Queue Throttling (cells/s)
              </span>
              <span className="text-slate-400">
                Depth {onionPow.pqueue_depth} ({onionPow.pqueue_utilization_pct.toFixed(0)}%)
              </span>
            </div>
            <div style={{ width: "100%", height: chartHeight }}>
              <ResponsiveContainer width="100%" height="100%" minWidth={0}>
                <ComposedChart data={series} margin={{ top: 4, right: 8, left: -12, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                  <XAxis dataKey="t_s" tick={{ fontSize: 9, fill: "#94a3b8" }} unit="s" />
                  <YAxis tick={{ fontSize: 9, fill: "#94a3b8" }} />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: "#0f172a",
                      borderColor: "#334155",
                      color: "#e2e8f0",
                      fontSize: "10px",
                    }}
                  />
                  <Legend wrapperStyle={{ fontSize: "9px" }} />
                  <Area
                    type="monotone"
                    dataKey="flood_pqueue_throttled_rps"
                    name="PoW Throttled"
                    stroke="#F59E0B"
                    fill="#D97706"
                    fillOpacity={0.28}
                    strokeWidth={2}
                    isAnimationActive={false}
                  />
                  <Area
                    type="monotone"
                    dataKey="flood_intro_dropped_rps"
                    name="IntroDoS Dropped"
                    stroke="#FB923C"
                    fill="#EA580C"
                    fillOpacity={0.18}
                    strokeWidth={1.5}
                    isAnimationActive={false}
                  />
                  <Line
                    type="monotone"
                    dataKey="flood_admitted_rps"
                    name="Flood Admitted"
                    stroke="#EF4444"
                    dot={false}
                    strokeWidth={1.8}
                    isAnimationActive={false}
                  />
                </ComposedChart>
              </ResponsiveContainer>
            </div>
          </div>

          {/* Chart 3: Legitimate Client Survival Latency & Rate */}
          <div
            data-testid="onion-pow-survival-chart"
            className="rounded border border-slate-800 bg-slate-950/70 p-2.5"
          >
            <div className="mb-1.5 flex items-center justify-between text-[10px]">
              <span className="font-semibold uppercase text-emerald-300">
                3. Legitimate Client Survival & Latency
              </span>
              <span className="text-slate-400">
                {onionPow.legit_survival_pct.toFixed(1)}% ·{" "}
                {onionPow.legit_survival_latency_ms.toFixed(0)} ms
              </span>
            </div>
            <div style={{ width: "100%", height: chartHeight }}>
              <ResponsiveContainer width="100%" height="100%" minWidth={0}>
                <LineChart data={series} margin={{ top: 4, right: 8, left: -12, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                  <XAxis dataKey="t_s" tick={{ fontSize: 9, fill: "#94a3b8" }} unit="s" />
                  <YAxis yAxisId="lat" tick={{ fontSize: 9, fill: "#94a3b8" }} />
                  <YAxis
                    yAxisId="pct"
                    orientation="right"
                    domain={[0, 100]}
                    tick={{ fontSize: 9, fill: "#34D399" }}
                  />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: "#0f172a",
                      borderColor: "#334155",
                      fontSize: "10px",
                    }}
                  />
                  <Legend wrapperStyle={{ fontSize: "9px" }} />
                  <Line
                    yAxisId="lat"
                    type="monotone"
                    dataKey="legit_latency_ms"
                    name="Survival Latency (ms)"
                    stroke="#F43F5E"
                    dot={false}
                    strokeWidth={2}
                    isAnimationActive={false}
                  />
                  <Line
                    yAxisId="pct"
                    type="monotone"
                    dataKey="legit_survival_pct"
                    name="Survival Rate (%)"
                    stroke="#34D399"
                    dot={false}
                    strokeWidth={2}
                    isAnimationActive={false}
                  />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </div>
        </div>
      )}

      {/* Sortable Per-Tick Equi-X & Queue Saturation Breakdown Table */}
      {!compact && series.length > 0 && (
        <DataTable<OnionPowTelemetryPointModel>
          rows={series}
          rowKey={(r) => String(r.t_s)}
          maxHeightClass="max-h-52"
          columns={
            [
              { key: "t_s", header: "Tick (s)", align: "right", sortValue: (r) => r.t_s, render: (r) => `${r.t_s}s` },
              {
                key: "suggested_effort",
                header: "Equi-X Effort",
                align: "right",
                sortValue: (r) => r.suggested_effort,
                render: (r) => <span className="font-semibold text-cyan-300">{r.suggested_effort}</span>,
              },
              {
                key: "equix_solve_ms",
                header: "Solve (ms)",
                align: "right",
                sortValue: (r) => r.equix_solve_ms,
                render: (r) => `${r.equix_solve_ms.toFixed(1)} ms`,
              },
              {
                key: "flood_offered_rps",
                header: "Flood Offered",
                align: "right",
                sortValue: (r) => r.flood_offered_rps,
                render: (r) => `${r.flood_offered_rps.toFixed(0)} rps`,
              },
              {
                key: "flood_pqueue_throttled_rps",
                header: "PoW Throttled",
                align: "right",
                sortValue: (r) => r.flood_pqueue_throttled_rps,
                render: (r) => <span className="text-amber-300">{r.flood_pqueue_throttled_rps.toFixed(0)} rps</span>,
              },
              {
                key: "flood_admitted_rps",
                header: "Flood Admitted",
                align: "right",
                sortValue: (r) => r.flood_admitted_rps,
                render: (r) => <span className="text-rose-300">{r.flood_admitted_rps.toFixed(1)} rps</span>,
              },
              {
                key: "legit_survival_pct",
                header: "Legit Survival",
                align: "right",
                sortValue: (r) => r.legit_survival_pct,
                render: (r) => (
                  <span className={r.legit_survival_pct >= 80 ? "text-emerald-300" : "text-rose-300"}>
                    {r.legit_survival_pct.toFixed(1)}%
                  </span>
                ),
              },
              {
                key: "legit_latency_ms",
                header: "Client Latency",
                align: "right",
                sortValue: (r) => r.legit_latency_ms,
                render: (r) => `${r.legit_latency_ms.toFixed(0)} ms`,
              },
              {
                key: "pqueue_utilization_pct",
                header: "Queue Util",
                align: "right",
                sortValue: (r) => r.pqueue_utilization_pct,
                render: (r) => `${r.pqueue_utilization_pct.toFixed(1)}%`,
              },
            ] as Column<OnionPowTelemetryPointModel>[]
          }
        />
      )}

      {/* Active Tor v3 Onion Service torrc Directives Readout */}
      {!compact && onionPow.torrc_directives.length > 0 && (
        <div
          data-testid="onion-pow-torrc-readout"
          className="rounded border border-slate-800 bg-slate-950/80 p-2.5"
        >
          <div className="mb-1 flex flex-wrap items-center justify-between gap-2 text-[10px]">
            <span className="font-semibold uppercase text-cyan-300">
              Active Tor v3 HiddenService torrc Directives
            </span>
            <span className="text-slate-400">
              {onionPow.onion_address ? `${onionPow.onion_address} · ` : ""}
              {onionPow.pow_support_reason || "Tor PoW probe ready"}
            </span>
          </div>
          <pre className="overflow-x-auto whitespace-pre-wrap text-[10px] leading-relaxed text-emerald-200">
            {onionPow.torrc_directives.join("\n")}
          </pre>
        </div>
      )}
    </div>
  );
}
