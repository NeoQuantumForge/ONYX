import type { ProvenanceMode } from "../types/api";

interface ProvenanceBadgeProps {
  mode: ProvenanceMode;
  conditionsEmulated?: boolean;
}

const MODE_STYLES: Record<ProvenanceMode, { label: string; className: string; title: string }> = {
  real: {
    label: "REAL",
    className: "bg-emerald-950/80 text-emerald-300 border-emerald-700/60",
    title: "Measured directly from genuine software, kernel, or hardware state",
  },
  simulated: {
    label: "SIM",
    className: "bg-amber-950/80 text-amber-300 border-amber-700/60",
    title: "Produced by an analytical or Monte-Carlo simulation model",
  },
  inferred: {
    label: "INFERRED",
    className: "bg-sky-950/80 text-sky-300 border-sky-700/60",
    title: "Derived statistically or via dissection/classification from recorded observations",
  },
};

export function ProvenanceBadge({ mode, conditionsEmulated = false }: ProvenanceBadgeProps) {
  const cfg = MODE_STYLES[mode];
  return (
    <span className="inline-flex items-center gap-1">
      <span
        title={cfg.title}
        className={`inline-flex items-center rounded border px-1.5 py-0.5 font-mono text-[10px] font-semibold tracking-wider ${cfg.className}`}
      >
        {cfg.label}
      </span>
      {conditionsEmulated && (
        <span
          title="Artificial kernel network conditions (tc/netem/nftables) were active"
          className="inline-flex items-center gap-0.5 rounded border border-purple-700/60 bg-purple-950/80 px-1.5 py-0.5 font-mono text-[10px] font-semibold tracking-wider text-purple-300"
        >
          <span aria-hidden="true">⚙</span>
          <span>EMULATED</span>
        </span>
      )}
    </span>
  );
}
