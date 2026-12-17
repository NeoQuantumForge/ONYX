import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { ProvenanceBadge } from "../../components/ProvenanceBadge";
import { useGeoStore } from "../../stores/geoStore";

const STATE_LEVEL: Record<string, number> = {
  IDLE: 0,
  BURST_OBSERVED: 1,
  GAP_INJECTION: 2,
};

export function CircuitPaddingTelemetryCharts() {
  const circuitPadding = useGeoStore((s) => s.circuitPadding);
  const transitions = circuitPadding.transitions ?? [];
  const cmp = circuitPadding.classifier_comparison;

  const transitionData = transitions.map((tr) => ({
    step: `T${tr.step}`,
    stateLevel: STATE_LEVEL[tr.to_state] ?? 0,
    stateName: tr.to_state,
    paddingCells: tr.padding_cells,
    overheadPct: tr.cumulative_overhead_pct,
    rawGapMs: tr.inter_packet_gap_ms,
    maskedGapMs: tr.masked_gap_ms,
  }));

  const classifierBarData = cmp
    ? [
        {
          metric: "Recall (%)",
          Before: Number((cmp.before.recall * 100).toFixed(1)),
          After: Number((cmp.after.recall * 100).toFixed(1)),
        },
        {
          metric: "FPR (%)",
          Before: Number((cmp.before.fpr * 100).toFixed(1)),
          After: Number((cmp.after.fpr * 100).toFixed(1)),
        },
        {
          metric: "F1 (%)",
          Before: Number((cmp.before.f1 * 100).toFixed(1)),
          After: Number((cmp.after.f1 * 100).toFixed(1)),
        },
        {
          metric: "ROC-AUC (%)",
          Before: Number((cmp.before.roc_auc * 100).toFixed(1)),
          After: Number((cmp.after.roc_auc * 100).toFixed(1)),
        },
      ]
    : [];

  return (
    <div
      data-testid="circuit-padding-telemetry-charts"
      className="grid grid-cols-1 gap-3 lg:grid-cols-2"
    >
      {/* Chart 1: Live State Machine Transitions & Padding Overhead */}
      <div className="rounded-lg border border-onyx-border bg-onyx-bg/80 p-3 font-mono text-[11px]">
        <div className="mb-2 flex items-center justify-between gap-2">
          <span className="font-semibold text-violet-300">
            CIRCPAD State Transitions & Padding-Cell Overhead
          </span>
          <ProvenanceBadge mode={circuitPadding.telemetry_mode} />
        </div>
        <div className="h-44 w-full">
          <ResponsiveContainer width="100%" height="100%" minWidth={0}>
            <AreaChart data={transitionData} margin={{ top: 6, right: 8, left: -12, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
              <XAxis dataKey="step" tick={{ fill: "#94a3b8", fontSize: 10 }} />
              <YAxis tick={{ fill: "#94a3b8", fontSize: 10 }} />
              <Tooltip
                contentStyle={{
                  backgroundColor: "#0f172a",
                  border: "1px solid #334155",
                  color: "#e2e8f0",
                  fontSize: "10px",
                }}
              />
              <Legend wrapperStyle={{ fontSize: "10px" }} />
              <Area
                type="stepAfter"
                dataKey="paddingCells"
                name="RELAY_DROP Pad Cells"
                stroke="#a78bfa"
                fill="#7c3aed"
                fillOpacity={0.35}
              />
              <Area
                type="monotone"
                dataKey="overheadPct"
                name="Cumulative Overhead (%)"
                stroke="#34d399"
                fill="#10b981"
                fillOpacity={0.2}
              />
            </AreaChart>
          </ResponsiveContainer>
        </div>
        <div className="mt-1.5 flex flex-wrap items-center justify-between text-[10px] text-slate-400">
          <span>
            Tor Directives:{" "}
            <code className="text-violet-300">{circuitPadding.tor_directives.join(" · ")}</code>
          </span>
        </div>
      </div>

      {/* Chart 2: Before vs After WF/HS Classifier Recall & FPR */}
      <div className="rounded-lg border border-onyx-border bg-onyx-bg/80 p-3 font-mono text-[11px]">
        <div className="mb-2 flex items-center justify-between gap-2">
          <span className="font-semibold text-emerald-300">
            WF/HS Classifier Recall & FPR (Before vs. CIRCPAD)
          </span>
          <ProvenanceBadge mode="inferred" />
        </div>
        <div className="h-44 w-full">
          <ResponsiveContainer width="100%" height="100%" minWidth={0}>
            <BarChart data={classifierBarData} margin={{ top: 6, right: 8, left: -12, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
              <XAxis dataKey="metric" tick={{ fill: "#94a3b8", fontSize: 10 }} />
              <YAxis domain={[0, 100]} tick={{ fill: "#94a3b8", fontSize: 10 }} />
              <Tooltip
                contentStyle={{
                  backgroundColor: "#0f172a",
                  border: "1px solid #334155",
                  color: "#e2e8f0",
                  fontSize: "10px",
                }}
              />
              <Legend wrapperStyle={{ fontSize: "10px" }} />
              <Bar dataKey="Before" fill="#f43f5e" radius={[3, 3, 0, 0]} />
              <Bar dataKey="After" fill="#34d399" radius={[3, 3, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>
        {cmp && (
          <div className="mt-1.5 flex flex-wrap items-center justify-between gap-2 text-[10px] text-slate-400">
            <span>
              Mann-Whitney p:{" "}
              <strong className="text-cyan-300">
                {cmp.mann_whitney_p !== null ? cmp.mann_whitney_p.toExponential(2) : "—"}
              </strong>
            </span>
            <span>
              Cliff&apos;s δ:{" "}
              <strong className="text-violet-300">
                {cmp.cliffs_delta !== null ? cmp.cliffs_delta.toFixed(3) : "—"} (
                {cmp.cliffs_magnitude})
              </strong>
            </span>
            <span>
              Gap Δ 95% CI:{" "}
              <strong className="text-emerald-300">
                {cmp.gap_diff_ci_95
                  ? `[${cmp.gap_diff_ci_95[0].toFixed(1)}, ${cmp.gap_diff_ci_95[1].toFixed(1)}] ms`
                  : "—"}
              </strong>
            </span>
          </div>
        )}
      </div>
    </div>
  );
}
