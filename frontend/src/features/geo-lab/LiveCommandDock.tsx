import {
  Activity,
  Flame,
  Radar,
  Shield,
  ShieldAlert,
  ShieldCheck,
  Waves,
  XCircle,
  Zap,
} from "lucide-react";
import { ProvenanceBadge } from "../../components/ProvenanceBadge";
import type { ActiveGlobeCommandModel, GlobeCommandId } from "../../types/api";
import { AgencyTradecraftControls } from "./AgencyTradecraftControls";
import { BgpRaptorControls } from "./BgpRaptorControls";
import { CircuitPaddingControls } from "./CircuitPaddingControls";
import { OnionPowControls } from "./OnionPowControls";
import { ResearchBundleExportButton } from "./ResearchBundleExportButton";

interface CommandButtonSpec {
  id: GlobeCommandId;
  label: string;
  shortLabel: string;
  ref: string;
  category: "attack" | "defence";
  description: string;
  icon: "radar" | "waves" | "shield-alert" | "flame" | "shield" | "activity" | "zap" | "shield-check";
}

const COMMANDS: CommandButtonSpec[] = [
  {
    id: "timing_correlation",
    label: "E2E Timing Correlation",
    shortLabel: "Timing Corr.",
    ref: "S16/S17",
    category: "attack",
    description: "Crimson Guard↔Exit correlation beam + camera pan",
    icon: "radar",
  },
  {
    id: "website_fingerprinting",
    label: "Website Fingerprinting",
    shortLabel: "Web Fingerprint",
    ref: "S20",
    category: "attack",
    description: "Client-uplink burst classifier waves",
    icon: "waves",
  },
  {
    id: "guard_sybil_eclipse",
    label: "Guard / Sybil Eclipse",
    shortLabel: "Sybil Eclipse",
    ref: "S13/S21",
    category: "attack",
    description: "Crimson eclipse rings around target Guard relay",
    icon: "shield-alert",
  },
  {
    id: "relay_dos",
    label: "Relay DoS / Drop",
    shortLabel: "Relay DoS",
    ref: "S22/S23",
    category: "attack",
    description: "Expanding impact shockwave rings + drop degradation",
    icon: "flame",
  },
  {
    id: "s24_node_isolation",
    label: "S24 Node Isolation",
    shortLabel: "S24 Isolate",
    ref: "S24",
    category: "defence",
    description: "Geodesic containment shield dome + circuit reroute",
    icon: "shield",
  },
  {
    id: "s25_cover_traffic",
    label: "S25 ONYX Cover Traffic",
    shortLabel: "S25 Cover",
    ref: "S25",
    category: "defence",
    description: "Flattened constant-rate dummy pulse stream",
    icon: "activity",
  },
  {
    id: "s26_traffic_shaping",
    label: "S26 Kernel Shaping",
    shortLabel: "S26 Shaping",
    ref: "S26",
    category: "defence",
    description: "Paced kernel tbf/netem uplink shaping stream",
    icon: "zap",
  },
  {
    id: "tor_padding",
    label: "Tor Native Padding",
    shortLabel: "Tor Padding",
    ref: "S25-PAD",
    category: "defence",
    description: "Emerald encryption-envelope aura along circuits",
    icon: "shield-check",
  },
];

function renderIcon(icon: CommandButtonSpec["icon"]) {
  const cls = "h-3 w-3 shrink-0";
  switch (icon) {
    case "radar":
      return <Radar className={cls} />;
    case "waves":
      return <Waves className={cls} />;
    case "shield-alert":
      return <ShieldAlert className={cls} />;
    case "flame":
      return <Flame className={cls} />;
    case "shield":
      return <Shield className={cls} />;
    case "activity":
      return <Activity className={cls} />;
    case "zap":
      return <Zap className={cls} />;
    case "shield-check":
      return <ShieldCheck className={cls} />;
  }
}

export interface LiveCommandDockProps {
  activeCommands: ActiveGlobeCommandModel[];
  mutating: boolean;
  compact?: boolean;
  selectedNodeId?: string | null;
  selectedNodeName?: string | null;
  onTrigger: (commandId: GlobeCommandId) => void;
  onClear: (commandId?: GlobeCommandId) => void;
}

export function LiveCommandDock({
  activeCommands,
  mutating,
  compact = false,
  selectedNodeId = null,
  selectedNodeName,
  onTrigger,
  onClear,
}: LiveCommandDockProps) {
  const activeById = new Map<GlobeCommandId, ActiveGlobeCommandModel>();
  for (const cmd of activeCommands) activeById.set(cmd.command_id, cmd);

  const attacks = COMMANDS.filter((c) => c.category === "attack");
  const defences = COMMANDS.filter((c) => c.category === "defence");

  return (
    <div
      data-testid="live-command-dock"
      className="rounded-lg border border-onyx-border bg-onyx-panel/95 p-2.5 font-mono text-[11px]"
    >
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <span className="text-[10px] font-bold uppercase tracking-wider text-cyan-300">
            Live Attack & Defence Command Dock
          </span>
          {selectedNodeName && (
            <span className="rounded border border-slate-700 bg-onyx-bg px-1.5 py-0.5 text-[9px] text-slate-300">
              Target: {selectedNodeName}
            </span>
          )}
        </div>
        <div className="flex items-center gap-1.5">
          {activeCommands.length > 0 && (
            <button
              type="button"
              disabled={mutating}
              onClick={() => onClear(undefined)}
              className="inline-flex items-center gap-1 rounded border border-slate-600 bg-onyx-bg px-2 py-0.5 text-[10px] text-slate-300 hover:border-rose-500 hover:text-rose-200 disabled:opacity-50"
            >
              <XCircle className="h-3 w-3" />
              Clear All ({activeCommands.length})
            </button>
          )}
        </div>
      </div>

      <div className={`grid gap-2 ${compact ? "grid-cols-1 xl:grid-cols-2" : "grid-cols-1 lg:grid-cols-2"}`}>
        {/* Attacks Group */}
        <div className="space-y-1">
          <div className="text-[9px] font-semibold uppercase tracking-wider text-rose-400">
            Phase 9 Attacks (Click to Trigger / Toggle)
          </div>
          <div className="grid grid-cols-2 gap-1.5 sm:grid-cols-4">
            {attacks.map((cmd) => {
              const active = activeById.get(cmd.id);
              return (
                <button
                  key={cmd.id}
                  type="button"
                  disabled={mutating}
                  data-testid={`command-dock-${cmd.id}`}
                  title={cmd.description}
                  onClick={() => (active ? onClear(cmd.id) : onTrigger(cmd.id))}
                  className={`flex items-center justify-between gap-1 rounded border px-2 py-1 text-left text-[10px] transition disabled:opacity-50 ${
                    active
                      ? "border-rose-400 bg-rose-950/85 text-rose-100 shadow-sm shadow-rose-900/50"
                      : "border-rose-900/50 bg-onyx-bg/85 text-slate-200 hover:border-rose-500/70 hover:text-rose-200"
                  }`}
                >
                  <span className="inline-flex min-w-0 items-center gap-1">
                    {renderIcon(cmd.icon)}
                    <span className="truncate">{compact ? cmd.shortLabel : cmd.label}</span>
                  </span>
                  <span className="shrink-0 text-[8px] opacity-70">{cmd.ref}</span>
                </button>
              );
            })}
          </div>
        </div>

        {/* Defences Group */}
        <div className="space-y-1">
          <div className="text-[9px] font-semibold uppercase tracking-wider text-emerald-400">
            Phase 10 Defences (Click to Activate / Toggle)
          </div>
          <div className="grid grid-cols-2 gap-1.5 sm:grid-cols-4">
            {defences.map((cmd) => {
              const active = activeById.get(cmd.id);
              return (
                <button
                  key={cmd.id}
                  type="button"
                  disabled={mutating}
                  data-testid={`command-dock-${cmd.id}`}
                  title={cmd.description}
                  onClick={() => (active ? onClear(cmd.id) : onTrigger(cmd.id))}
                  className={`flex items-center justify-between gap-1 rounded border px-2 py-1 text-left text-[10px] transition disabled:opacity-50 ${
                    active
                      ? "border-emerald-400 bg-emerald-950/85 text-emerald-100 shadow-sm shadow-emerald-900/50"
                      : "border-emerald-900/50 bg-onyx-bg/85 text-slate-200 hover:border-emerald-500/70 hover:text-emerald-200"
                  }`}
                >
                  <span className="inline-flex min-w-0 items-center gap-1">
                    {renderIcon(cmd.icon)}
                    <span className="truncate">{compact ? cmd.shortLabel : cmd.label}</span>
                  </span>
                  <span className="shrink-0 text-[8px] opacity-70">{cmd.ref}</span>
                </button>
              );
            })}
          </div>
        </div>
      </div>

      {/* Active Command Summaries */}
      {activeCommands.length > 0 && (
        <div className="mt-2 flex flex-wrap gap-1.5 border-t border-slate-800/80 pt-1.5">
          {activeCommands.map((cmd) => (
            <div
              key={cmd.command_id}
              className={`inline-flex items-center gap-1.5 rounded border px-2 py-0.5 text-[10px] ${
                cmd.category === "attack"
                  ? "border-rose-600/70 bg-rose-950/50 text-rose-200"
                  : "border-emerald-600/70 bg-emerald-950/50 text-emerald-200"
              }`}
            >
              <span>{cmd.summary}</span>
              <ProvenanceBadge mode={cmd.mode} />
            </div>
          ))}
        </div>
      )}

      {/* Phase 15: BGP Prefix Hijacking, Asymmetric RAPTOR & RPKI / Counter-RAPTOR Dock Row */}
      <div className="mt-2 border-t border-slate-800/80 pt-2">
        <BgpRaptorControls variant="dock" targetNodeId={selectedNodeId} />
      </div>

      {/* Phase 16: Tor v3 Onion Service Intro-Point Flood & Equi-X PoW DoS Defense Dock Row */}
      <div className="mt-2 border-t border-slate-800/80 pt-2">
        <OnionPowControls variant="dock" targetOnionNodeId={selectedNodeId} />
      </div>

      {/* Phase 18: Intelligence Agency & Physical/Orbital Infrastructure Attack-Defence Simulator */}
      <div className="mt-2 border-t border-slate-800/80 pt-2">
        <AgencyTradecraftControls variant="dock" />
      </div>

      {/* Phase 17: Adaptive Circuit Padding State Machine & One-Click Research Bundle Export */}
      <div className="mt-2 border-t border-slate-800/80 pt-2">
        <CircuitPaddingControls variant="dock" />
      </div>
      <div className="mt-2 border-t border-slate-800/80 pt-2">
        <ResearchBundleExportButton variant="dock" compact={compact} />
      </div>
    </div>
  );
}
