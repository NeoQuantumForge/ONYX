import { Handle, Position, type Node, type NodeProps } from "@xyflow/react";
import {
  AlertTriangle,
  Cpu,
  Eye,
  Globe,
  HardDrive,
  Laptop,
  Network,
  Radio,
  Shield,
  Skull,
  Waypoints,
} from "lucide-react";
import type { NodeKind, NodeModel, NodeRuntimeStatus } from "../../types/api";
import { NODE_STATUS_VISUALS } from "../../network-visualization/visualEncoding";
import { NODE_KIND_META } from "./palette";

export interface OnyxFlowNodeData extends Record<string, unknown> {
  node: NodeModel;
  errorCount: number;
  warningCount: number;
  runtimeStatus?: NodeRuntimeStatus;
  simulatedCompromise?: boolean;
  introRole?: boolean;
  rendRole?: boolean;
}

export type OnyxFlowNodeType = Node<OnyxFlowNodeData, "onyxNode">;

function KindIcon({ kind, className }: { kind: NodeKind; className?: string }) {
  switch (kind) {
    case "directory_authority":
      return <Shield className={className} />;
    case "tor_client":
      return <Laptop className={className} />;
    case "onion_service":
      return <Globe className={className} />;
    case "router":
      return <Network className={className} />;
    case "server":
      return <HardDrive className={className} />;
    case "observer":
      return <Eye className={className} />;
    case "adversary":
      return <Skull className={className} />;
    case "bridge":
      return <Waypoints className={className} />;
    case "introduction_point":
    case "rendezvous_point":
      return <Radio className={className} />;
    default:
      return <Cpu className={className} />;
  }
}

export function OnyxTopologyNode({ data, selected }: NodeProps<OnyxFlowNodeType>) {
  const { node, errorCount, warningCount } = data;
  const runtimeStatus: NodeRuntimeStatus = data.runtimeStatus ?? "defined";
  const statusVisual = NODE_STATUS_VISUALS[runtimeStatus];
  const simulatedCompromise = Boolean(data.simulatedCompromise);
  const introRole = Boolean(data.introRole);
  const rendRole = Boolean(data.rendRole);
  const meta = NODE_KIND_META[node.kind];
  const isSimulated = node.execution === "simulated";
  const isAdversary = node.kind === "adversary";
  const pinnedAddr = typeof node.config?.address === "string" ? node.config.address : null;
  const bridgeTransport =
    node.kind === "bridge" && typeof node.config?.transport === "string"
      ? node.config.transport
      : null;
  const activeBorderClass =
    runtimeStatus !== "defined" ? statusVisual.borderClass : meta.accentBorder;

  return (
    <div
      data-testid={`canvas-node-${node.name}`}
      data-runtime-status={runtimeStatus}
      data-status-color={statusVisual.hex}
      style={
        isSimulated
          ? {
              backgroundImage:
                "repeating-linear-gradient(135deg, rgba(245,158,11,0.08) 0px, rgba(245,158,11,0.08) 6px, transparent 6px, transparent 12px)",
            }
          : undefined
      }
      className={`min-w-[164px] max-w-[205px] rounded-lg border-2 px-2.5 py-2 shadow-lg transition ${
        activeBorderClass
      } ${selected ? "ring-2 ring-cyan-400 ring-offset-1 ring-offset-slate-950" : ""} ${
        isAdversary || simulatedCompromise ? "bg-rose-950/75" : "bg-onyx-panel/95"
      }`}
    >
      <Handle
        type="target"
        position={Position.Left}
        className="!h-2.5 !w-2.5 !border-slate-900 !bg-cyan-400"
      />
      <Handle
        type="source"
        position={Position.Right}
        className="!h-2.5 !w-2.5 !border-slate-900 !bg-cyan-400"
      />
      <Handle
        type="target"
        id="top"
        position={Position.Top}
        className="!h-2 !w-2 !border-slate-900 !bg-slate-400"
      />
      <Handle
        type="source"
        id="bottom"
        position={Position.Bottom}
        className="!h-2 !w-2 !border-slate-900 !bg-slate-400"
      />

      <div className="flex items-start justify-between gap-2">
        <div className="flex min-w-0 items-center gap-1.5">
          <span
            className={`flex h-6 w-6 shrink-0 items-center justify-center rounded border border-white/10 ${meta.accentBg} ${meta.accentText}`}
          >
            <KindIcon kind={node.kind} className="h-3.5 w-3.5" />
          </span>
          <div className="min-w-0">
            <div className="truncate font-mono text-xs font-semibold text-slate-100">
              {node.name}
            </div>
            <div className="truncate font-mono text-[10px] text-slate-400">{meta.label}</div>
          </div>
        </div>

        <span
          className={`shrink-0 rounded px-1.5 py-0.5 font-mono text-[10px] font-bold ${meta.accentBg} ${meta.accentText}`}
        >
          {bridgeTransport && bridgeTransport !== "none"
            ? `${meta.shortBadge}:${bridgeTransport}`
            : meta.shortBadge}
        </span>
      </div>

      <div className="mt-1.5 flex flex-wrap items-center justify-between gap-1 font-mono text-[9px]">
        <div className="flex flex-wrap items-center gap-1">
          {isSimulated ? (
            <span className="rounded border border-amber-500/50 bg-amber-950/70 px-1 py-0.5 text-amber-300">
              SIM
            </span>
          ) : (
            <span className="rounded border border-slate-700 bg-slate-900 px-1 py-0.5 text-slate-300">
              {node.execution === "tor_process" ? "TOR" : "HOST"}
            </span>
          )}
          {isAdversary && (
            <span className="rounded border border-rose-500/70 bg-rose-950 px-1 py-0.5 text-rose-200">
              SIMULATED INTENT
            </span>
          )}
          {simulatedCompromise && (
            <span className="rounded border border-rose-500 bg-rose-950 px-1 py-0.5 text-rose-200">
              SIMULATED COMPROMISE
            </span>
          )}
          {runtimeStatus !== "defined" && (
            <span
              data-testid={`architect-node-status-${node.name}`}
              className={`rounded border px-1 py-0.5 font-semibold ${statusVisual.badgeClass}`}
            >
              {statusVisual.label}
            </span>
          )}
          {introRole && (
            <span className="rounded border border-dashed border-fuchsia-400 bg-fuchsia-950/70 px-1 py-0.5 text-fuchsia-200">
              INTRO
            </span>
          )}
          {rendRole && (
            <span className="rounded border border-dashed border-pink-400 bg-pink-950/70 px-1 py-0.5 text-pink-200">
              REND
            </span>
          )}
          {pinnedAddr && <span className="text-cyan-300">{pinnedAddr}</span>}
        </div>

        {(errorCount > 0 || warningCount > 0) && (
          <span
            title={`${errorCount} error(s), ${warningCount} warning(s)`}
            className={`inline-flex items-center gap-0.5 rounded px-1 py-0.5 ${
              errorCount > 0
                ? "bg-rose-950 text-rose-300 ring-1 ring-rose-600/70"
                : "bg-amber-950 text-amber-300 ring-1 ring-amber-600/70"
            }`}
          >
            <AlertTriangle className="h-2.5 w-2.5" />
            {errorCount > 0 ? errorCount : warningCount}
          </span>
        )}
      </div>
    </div>
  );
}
