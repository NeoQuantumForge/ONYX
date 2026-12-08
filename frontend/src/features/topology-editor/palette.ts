import type { ExecutionMode, LinkConditions, NodeKind } from "../../types/api";

export interface NodeKindMeta {
  kind: NodeKind;
  label: string;
  shortBadge: string;
  group: "Tor Core" | "Lab Infrastructure" | "Teaching / Simulated";
  defaultPrefix: string;
  defaultExecution: ExecutionMode;
  allowedExecutions: ExecutionMode[];
  accentBorder: string;
  accentBg: string;
  accentText: string;
  description: string;
}

export const NODE_KIND_META: Record<NodeKind, NodeKindMeta> = {
  directory_authority: {
    kind: "directory_authority",
    label: "Directory Authority",
    shortBadge: "DA",
    group: "Tor Core",
    defaultPrefix: "da",
    defaultExecution: "tor_process",
    allowedExecutions: ["tor_process", "simulated"],
    accentBorder: "border-cyan-500/70",
    accentBg: "bg-cyan-950/60",
    accentText: "text-cyan-300",
    description: "Private Tor v3 directory authority voting consensus.",
  },
  guard_relay: {
    kind: "guard_relay",
    label: "Guard Relay",
    shortBadge: "G",
    group: "Tor Core",
    defaultPrefix: "guard",
    defaultExecution: "tor_process",
    allowedExecutions: ["tor_process", "simulated"],
    accentBorder: "border-emerald-500/70",
    accentBg: "bg-emerald-950/50",
    accentText: "text-emerald-300",
    description: "Entry guard relay (configured role; consensus flags verified at runtime).",
  },
  middle_relay: {
    kind: "middle_relay",
    label: "Middle Relay",
    shortBadge: "M",
    group: "Tor Core",
    defaultPrefix: "middle",
    defaultExecution: "tor_process",
    allowedExecutions: ["tor_process", "simulated"],
    accentBorder: "border-sky-500/70",
    accentBg: "bg-sky-950/50",
    accentText: "text-sky-300",
    description: "Intermediate Tor relay forwarding cells between guard and exit.",
  },
  exit_relay: {
    kind: "exit_relay",
    label: "Exit Relay",
    shortBadge: "E",
    group: "Tor Core",
    defaultPrefix: "exit",
    defaultExecution: "tor_process",
    allowedExecutions: ["tor_process", "simulated"],
    accentBorder: "border-amber-500/70",
    accentBg: "bg-amber-950/50",
    accentText: "text-amber-300",
    description: "Exit relay restricted strictly to the private laboratory CIDR.",
  },
  bridge: {
    kind: "bridge",
    label: "Bridge Relay",
    shortBadge: "B",
    group: "Tor Core",
    defaultPrefix: "bridge",
    defaultExecution: "tor_process",
    allowedExecutions: ["tor_process", "simulated"],
    accentBorder: "border-indigo-500/70",
    accentBg: "bg-indigo-950/50",
    accentText: "text-indigo-300",
    description: "Pluggable transport Tor bridge (obfs4 / none / experimental).",
  },
  tor_client: {
    kind: "tor_client",
    label: "Tor Client",
    shortBadge: "CL",
    group: "Tor Core",
    defaultPrefix: "client",
    defaultExecution: "tor_process",
    allowedExecutions: ["tor_process", "simulated"],
    accentBorder: "border-teal-500/70",
    accentBg: "bg-teal-950/50",
    accentText: "text-teal-300",
    description: "Tor SOCKS client building circuits through the private lab network.",
  },
  onion_service: {
    kind: "onion_service",
    label: "Onion Service",
    shortBadge: ".onion",
    group: "Tor Core",
    defaultPrefix: "onion",
    defaultExecution: "tor_process",
    allowedExecutions: ["tor_process", "simulated"],
    accentBorder: "border-purple-500/70",
    accentBg: "bg-purple-950/50",
    accentText: "text-purple-300",
    description: "Tor v3 onion service fronting a lab target server.",
  },
  router: {
    kind: "router",
    label: "Lab Router",
    shortBadge: "RTR",
    group: "Lab Infrastructure",
    defaultPrefix: "router",
    defaultExecution: "lab_host",
    allowedExecutions: ["lab_host", "simulated"],
    accentBorder: "border-slate-400/70",
    accentBg: "bg-slate-800/70",
    accentText: "text-slate-200",
    description: "Routed L2/L3 bridge segment forwarding isolated lab traffic.",
  },
  server: {
    kind: "server",
    label: "Lab Server",
    shortBadge: "SRV",
    group: "Lab Infrastructure",
    defaultPrefix: "server",
    defaultExecution: "lab_host",
    allowedExecutions: ["lab_host", "simulated"],
    accentBorder: "border-blue-500/70",
    accentBg: "bg-blue-950/50",
    accentText: "text-blue-300",
    description: "Laboratory HTTP/HTTPS/TCP/UDP server endpoint.",
  },
  observer: {
    kind: "observer",
    label: "Observer",
    shortBadge: "OBS",
    group: "Lab Infrastructure",
    defaultPrefix: "observer",
    defaultExecution: "lab_host",
    allowedExecutions: ["lab_host", "simulated"],
    accentBorder: "border-violet-500/70",
    accentBg: "bg-violet-950/50",
    accentText: "text-violet-300",
    description: "Passive packet-capture vantage host inside the isolated lab.",
  },
  adversary: {
    kind: "adversary",
    label: "Adversary",
    shortBadge: "ADV",
    group: "Lab Infrastructure",
    defaultPrefix: "adversary",
    defaultExecution: "lab_host",
    allowedExecutions: ["lab_host", "simulated"],
    accentBorder: "border-rose-500",
    accentBg: "bg-rose-950/60",
    accentText: "text-rose-300",
    description: "Controlled research adversary vantage (SIMULATED INTENT).",
  },
  introduction_point: {
    kind: "introduction_point",
    label: "Intro Point (Sim)",
    shortBadge: "IP",
    group: "Teaching / Simulated",
    defaultPrefix: "intro",
    defaultExecution: "simulated",
    allowedExecutions: ["simulated"],
    accentBorder: "border-dashed border-fuchsia-500/70",
    accentBg: "bg-fuchsia-950/30",
    accentText: "text-fuchsia-300",
    description: "Teaching annotation only; real relays adopt intro roles dynamically.",
  },
  rendezvous_point: {
    kind: "rendezvous_point",
    label: "Rendezvous (Sim)",
    shortBadge: "RP",
    group: "Teaching / Simulated",
    defaultPrefix: "rend",
    defaultExecution: "simulated",
    allowedExecutions: ["simulated"],
    accentBorder: "border-dashed border-pink-500/70",
    accentBg: "bg-pink-950/30",
    accentText: "text-pink-300",
    description: "Teaching annotation only; real relays adopt rendezvous roles dynamically.",
  },
  simulated_infrastructure: {
    kind: "simulated_infrastructure",
    label: "Simulated Infra",
    shortBadge: "SIM",
    group: "Teaching / Simulated",
    defaultPrefix: "sim",
    defaultExecution: "simulated",
    allowedExecutions: ["simulated"],
    accentBorder: "border-dashed border-amber-500/70",
    accentBg: "bg-amber-950/30",
    accentText: "text-amber-300",
    description: "Model-only node population (e.g. Sybil scale modelling); never deployed.",
  },
};

export const PALETTE_GROUPS = [
  "Tor Core",
  "Lab Infrastructure",
  "Teaching / Simulated",
] as const;

export const PALETTE_ITEMS: NodeKindMeta[] = Object.values(NODE_KIND_META);

export function nextUniqueNodeName(kind: NodeKind, existingNames: string[]): string {
  const prefix = NODE_KIND_META[kind].defaultPrefix;
  const taken = new Set(existingNames.map((n) => n.trim().toLowerCase()));
  for (let i = 1; i <= 999; i += 1) {
    const candidate = `${prefix}-${String(i).padStart(2, "0")}`;
    if (!taken.has(candidate)) return candidate;
  }
  return `${prefix}-${Date.now().toString(36).slice(-4)}`;
}

export function defaultLinkConditions(): LinkConditions {
  return {
    delay_ms: 0,
    jitter_ms: 0,
    jitter_distribution: "normal",
    loss_pct: 0,
    loss_correlation_pct: 0,
    duplicate_pct: 0,
    reorder_pct: 0,
    corrupt_pct: 0,
    rate_kbit: null,
    direction: "both",
  };
}

export function hasActiveLinkConditions(c?: LinkConditions | null): boolean {
  if (!c) return false;
  return (
    (c.delay_ms ?? 0) > 0 ||
    (c.jitter_ms ?? 0) > 0 ||
    (c.loss_pct ?? 0) > 0 ||
    (c.duplicate_pct ?? 0) > 0 ||
    (c.reorder_pct ?? 0) > 0 ||
    (c.corrupt_pct ?? 0) > 0 ||
    (c.rate_kbit !== null && c.rate_kbit !== undefined)
  );
}

export function formatConditionsSummary(c?: LinkConditions | null): string {
  if (!c || !hasActiveLinkConditions(c)) return "";
  const parts: string[] = [];
  if ((c.delay_ms ?? 0) > 0) {
    parts.push(
      (c.jitter_ms ?? 0) > 0 ? `${c.delay_ms}±${c.jitter_ms}ms` : `${c.delay_ms}ms`
    );
  }
  if ((c.loss_pct ?? 0) > 0) parts.push(`${c.loss_pct}% loss`);
  if (c.rate_kbit !== null && c.rate_kbit !== undefined) {
    parts.push(c.rate_kbit >= 1000 ? `${(c.rate_kbit / 1000).toFixed(1)}M` : `${c.rate_kbit}k`);
  }
  if ((c.reorder_pct ?? 0) > 0) parts.push(`${c.reorder_pct}% reord`);
  if ((c.duplicate_pct ?? 0) > 0) parts.push(`${c.duplicate_pct}% dup`);
  if ((c.corrupt_pct ?? 0) > 0) parts.push(`${c.corrupt_pct}% corr`);
  return parts.join(" · ");
}
