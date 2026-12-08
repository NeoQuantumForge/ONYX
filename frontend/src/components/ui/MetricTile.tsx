import type { ProvenanceMode } from "../../types/api";
import { ProvenanceBadge } from "../ProvenanceBadge";

interface MetricTileProps {
  label: string;
  value: string | null;
  subtitle?: string;
  source: string;
  mode?: ProvenanceMode;
  conditionsEmulated?: boolean;
  accent?: "default" | "cyan" | "emerald" | "amber" | "rose";
  gatedPhase?: string;
  onClick?: () => void;
}

const ACCENT_TEXT: Record<NonNullable<MetricTileProps["accent"]>, string> = {
  default: "text-slate-100",
  cyan: "text-cyan-300",
  emerald: "text-emerald-300",
  amber: "text-amber-300",
  rose: "text-rose-300",
};

export function MetricTile({
  label,
  value,
  subtitle,
  source,
  mode,
  conditionsEmulated = false,
  accent = "default",
  gatedPhase,
  onClick,
}: MetricTileProps) {
  const isGated = Boolean(gatedPhase);
  const displayValue = value ?? "—";
  const hoverText = isGated
    ? `Source: ${source} (Scheduled for ${gatedPhase})`
    : `Source: ${source}`;

  const Container = onClick ? "button" : "div";

  return (
    <Container
      type={onClick ? "button" : undefined}
      onClick={onClick}
      title={hoverText}
      data-source={source}
      className={`w-full rounded-lg border text-left transition ${
        isGated
          ? "border-slate-800/90 bg-onyx-panel/60 p-3"
          : "border-onyx-border bg-onyx-panel p-4"
      } ${onClick ? "hover:border-cyan-700/70 hover:bg-onyx-surface/50" : ""}`}
    >
      <div className="flex items-center justify-between gap-2">
        <span className="truncate text-[11px] font-medium uppercase tracking-wider text-slate-400">
          {label}
        </span>
        {mode ? (
          <ProvenanceBadge mode={mode} conditionsEmulated={conditionsEmulated} />
        ) : gatedPhase ? (
          <span className="shrink-0 whitespace-nowrap rounded border border-slate-800 bg-onyx-bg px-1.5 py-0.5 font-mono text-[10px] text-slate-500">
            {gatedPhase}
          </span>
        ) : null}
      </div>

      <div
        className={`mt-2 font-mono font-semibold ${
          isGated ? "text-base text-slate-400" : `text-2xl ${ACCENT_TEXT[accent]}`
        }`}
      >
        {isGated ? `— (${gatedPhase})` : displayValue}
      </div>

      <div className="mt-1 flex items-center justify-between gap-2 font-mono text-[11px] text-slate-400">
        <span className="truncate">{subtitle ?? source}</span>
      </div>
    </Container>
  );
}
