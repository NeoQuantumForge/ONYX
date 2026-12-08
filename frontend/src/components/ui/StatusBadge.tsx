export type StatusVariant =
  | "defined"
  | "deploying"
  | "starting"
  | "bootstrapping"
  | "running"
  | "degraded"
  | "isolated"
  | "failed"
  | "stopped"
  | "ok"
  | "available"
  | "unavailable"
  | "found"
  | "missing"
  | "connected"
  | "connecting"
  | "reconnecting"
  | "disconnected"
  | "info"
  | "warning";

const VARIANT_CLASSES: Record<StatusVariant, string> = {
  defined: "border-slate-700/70 bg-slate-900/80 text-slate-300",
  stopped: "border-slate-700/70 bg-slate-900/80 text-slate-400",
  missing: "border-slate-800 bg-slate-900/60 text-slate-500",
  deploying: "border-sky-700/60 bg-sky-950/70 text-sky-300",
  starting: "border-sky-700/60 bg-sky-950/70 text-sky-300",
  bootstrapping: "border-sky-700/60 bg-sky-950/70 text-sky-300",
  connecting: "border-amber-700/60 bg-amber-950/70 text-amber-300",
  reconnecting: "border-amber-700/60 bg-amber-950/70 text-amber-300",
  info: "border-cyan-700/60 bg-cyan-950/70 text-cyan-300",
  running: "border-emerald-700/60 bg-emerald-950/80 text-emerald-300",
  ok: "border-emerald-700/60 bg-emerald-950/80 text-emerald-300",
  available: "border-emerald-700/60 bg-emerald-950/80 text-emerald-300",
  found: "border-emerald-700/60 bg-emerald-950/80 text-emerald-300",
  connected: "border-emerald-700/60 bg-emerald-950/80 text-emerald-300",
  degraded: "border-amber-700/60 bg-amber-950/80 text-amber-300",
  unavailable: "border-amber-700/50 bg-slate-800/90 text-amber-300",
  warning: "border-amber-700/60 bg-amber-950/80 text-amber-300",
  isolated: "border-purple-700/60 bg-purple-950/80 text-purple-300",
  failed: "border-rose-700/70 bg-rose-950/80 text-rose-300",
  disconnected: "border-rose-700/70 bg-rose-950/80 text-rose-300",
};

interface StatusBadgeProps {
  variant: StatusVariant;
  label?: string;
  title?: string;
}

export function StatusBadge({ variant, label, title }: StatusBadgeProps) {
  return (
    <span
      title={title}
      className={`inline-flex items-center rounded border px-2 py-0.5 font-mono text-[10px] font-semibold uppercase tracking-wider ${VARIANT_CLASSES[variant]}`}
    >
      {label ?? variant}
    </span>
  );
}
