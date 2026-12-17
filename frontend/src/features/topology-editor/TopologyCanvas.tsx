import { useCallback, useMemo, useRef, useState } from "react";
import {
  Background,
  BackgroundVariant,
  Controls,
  MiniMap,
  ReactFlow,
  ReactFlowProvider,
  useReactFlow,
  type Connection,
  type Edge,
  type NodeMouseHandler,
  type OnNodeDrag,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { useGeoStore } from "../../stores/geoStore";
import { isLinkSeveredByPartitions, useRuntimeStore } from "../../stores/runtimeStore";
import type {
  LinkModel,
  NodeKind,
  NodeModel,
  TopologyValidationResponse,
} from "../../types/api";
import { OnyxTopologyNode, type OnyxFlowNodeType } from "./OnyxTopologyNode";
import { formatConditionsSummary, hasActiveLinkConditions } from "./palette";

const NODE_TYPES = {
  onyxNode: OnyxTopologyNode,
};

interface TopologyCanvasInnerProps {
  nodes: NodeModel[];
  links: LinkModel[];
  selectedNodeId: string | null;
  selectedLinkId: string | null;
  validation: TopologyValidationResponse | null;
  onSelectNode: (nodeId: string | null) => void;
  onSelectLink: (linkId: string | null) => void;
  onDropNodeKind: (kind: NodeKind, position: [number, number]) => void;
  onMoveNode: (nodeId: string, position: [number, number]) => void;
  onConnectNodes: (sourceId: string, targetId: string) => void;
}

function TopologyCanvasInner({
  nodes,
  links,
  selectedNodeId,
  selectedLinkId,
  validation,
  onSelectNode,
  onSelectLink,
  onDropNodeKind,
  onMoveNode,
  onConnectNodes,
}: TopologyCanvasInnerProps) {
  const wrapperRef = useRef<HTMLDivElement | null>(null);
  const { screenToFlowPosition } = useReactFlow();
  const nodeRuntime = useRuntimeStore((s) => s.nodeRuntime);
  const partitions = useRuntimeStore((s) => s.partitions);
  const linkPhysics = useGeoStore((s) => s.linkPhysics);

  const issueCountsByNode = useMemo(() => {
    const map: Record<string, { errors: number; warnings: number }> = {};
    for (const issue of validation?.issues ?? []) {
      if (!issue.node_id) continue;
      if (!map[issue.node_id]) map[issue.node_id] = { errors: 0, warnings: 0 };
      if (issue.level === "error") map[issue.node_id].errors += 1;
      else map[issue.node_id].warnings += 1;
    }
    return map;
  }, [validation]);

  const [dragOverrides, setDragOverrides] = useState<Record<string, { x: number; y: number }>>({});

  const flowNodes: OnyxFlowNodeType[] = useMemo(
    () =>
      nodes.map((node, idx) => {
        const fallbackX = 80 + (idx % 4) * 220;
        const fallbackY = 60 + Math.floor(idx / 4) * 130;
        const override = dragOverrides[node.id];
        const x = override ? override.x : (node.layout?.architect?.[0] ?? fallbackX);
        const y = override ? override.y : (node.layout?.architect?.[1] ?? fallbackY);
        const counts = issueCountsByNode[node.id] ?? { errors: 0, warnings: 0 };
        const rt = nodeRuntime[node.id];
        return {
          id: node.id,
          type: "onyxNode",
          position: { x, y },
          selected: node.id === selectedNodeId,
          data: {
            node,
            errorCount: counts.errors,
            warningCount: counts.warnings,
            runtimeStatus: rt?.status ?? "defined",
            simulatedCompromise: rt?.simulatedCompromise ?? false,
            introRole: rt?.introRole ?? false,
            rendRole: rt?.rendRole ?? false,
          },
        };
      }),
    [nodes, selectedNodeId, issueCountsByNode, nodeRuntime, dragOverrides]
  );

  const handleNodeDrag: OnNodeDrag = useCallback((_event, node) => {
    setDragOverrides((prev) => ({
      ...prev,
      [node.id]: { x: node.position.x, y: node.position.y },
    }));
  }, []);

  const flowEdges: Edge[] = useMemo(
    () =>
      links.map((link) => {
        const activeConds = hasActiveLinkConditions(link.conditions);
        const condSummary = formatConditionsSummary(link.conditions);
        const phys = linkPhysics[link.id];
        const geoSevered = phys?.transport_medium === "severed" || (phys?.loss_pct ?? 0) >= 99.9;
        const geoFailover = Boolean(phys?.failover_active);
        const severed = isLinkSeveredByPartitions(link.id, link.a, link.b, partitions) || geoSevered;
        const med: string = phys?.transport_medium ?? link.conditions?.medium ?? "auto";
        const medTag =
          med === "subsea_fiber"
            ? phys?.cable_name
              ? `subsea:${phys.cable_name}`
              : "subsea"
            : med === "leo_satellite"
              ? "LEO sat"
              : med === "meo_satellite"
                ? "MEO sat"
                : med === "geo_satellite"
                  ? "GEO sat"
                  : med === "bridge_relay"
                    ? "bridge"
                    : med === "terrestrial_fiber"
                      ? "fiber"
                      : "";
        const geoRttPart = phys && phys.rtt_ms > 0 ? `${Math.round(phys.rtt_ms)}ms` : "";
        const edgeLabel = severed
          ? geoSevered
            ? "SEVERED"
            : "PARTITIONED"
          : [geoFailover ? "REROUTED" : medTag, condSummary || geoRttPart]
              .filter(Boolean)
              .join(" · ") || (link.kind === "logical" ? "logical" : undefined);

        const stroke = severed
          ? "#f43f5e"
          : link.id === selectedLinkId
            ? "#22d3ee"
            : geoFailover
              ? "#f59e0b"
              : med.includes("satellite")
                ? "#38bdf8"
                : med === "subsea_fiber"
                  ? "#06b6d4"
                  : link.kind === "logical"
                    ? "#a78bfa"
                    : link.kind === "lan"
                      ? "#34d399"
                      : activeConds
                        ? "#f59e0b"
                        : "#64748b";
        return {
          id: link.id,
          source: link.a,
          target: link.b,
          selected: link.id === selectedLinkId,
          animated: !severed && (activeConds || geoFailover || med.includes("satellite")),
          label: edgeLabel,
          labelStyle: {
            fill: severed ? "#fda4af" : geoFailover ? "#fde68a" : "#e2e8f0",
            fontSize: 10,
            fontFamily: "monospace",
          },
          labelBgStyle: { fill: "#0f172a", fillOpacity: 0.92 },
          style: {
            stroke,
            strokeWidth: link.id === selectedLinkId ? 2.5 : geoFailover ? 2.2 : 1.75,
            strokeDasharray: severed
              ? "4 6"
              : link.kind === "logical" || med.includes("satellite")
                ? "5 5"
                : undefined,
            opacity: severed ? 0.7 : 1,
          },
        };
      }),
    [links, selectedLinkId, partitions, linkPhysics]
  );

  const handleDragOver = useCallback((event: React.DragEvent) => {
    event.preventDefault();
    event.dataTransfer.dropEffect = "move";
  }, []);

  const handleDrop = useCallback(
    (event: React.DragEvent) => {
      event.preventDefault();
      const kind = event.dataTransfer.getData("application/onyx-node-kind") as NodeKind | "";
      if (!kind) return;
      const pos = screenToFlowPosition({ x: event.clientX, y: event.clientY });
      onDropNodeKind(kind, [Math.round(pos.x), Math.round(pos.y)]);
    },
    [screenToFlowPosition, onDropNodeKind]
  );

  const handleNodeDragStop: OnNodeDrag = useCallback(
    (_event, node) => {
      setDragOverrides((prev) => {
        if (!(node.id in prev)) return prev;
        const next = { ...prev };
        delete next[node.id];
        return next;
      });
      onMoveNode(node.id, [Math.round(node.position.x), Math.round(node.position.y)]);
    },
    [onMoveNode]
  );

  const handleConnect = useCallback(
    (connection: Connection) => {
      if (connection.source && connection.target && connection.source !== connection.target) {
        onConnectNodes(connection.source, connection.target);
      }
    },
    [onConnectNodes]
  );

  const handleNodeClick: NodeMouseHandler = useCallback(
    (_event, node) => {
      onSelectLink(null);
      onSelectNode(node.id);
    },
    [onSelectLink, onSelectNode]
  );

  return (
    <div
      ref={wrapperRef}
      data-testid="architect-canvas"
      className="h-full min-h-[420px] w-full overflow-hidden rounded-lg border border-onyx-border bg-[#070b12]"
      onDragOver={handleDragOver}
      onDrop={handleDrop}
    >
      <ReactFlow
        nodes={flowNodes}
        edges={flowEdges}
        nodeTypes={NODE_TYPES}
        onNodeDrag={handleNodeDrag}
        onConnect={handleConnect}
        onNodeClick={handleNodeClick}
        onEdgeClick={(_ev, edge) => {
          onSelectNode(null);
          onSelectLink(edge.id);
        }}
        onPaneClick={() => {
          onSelectNode(null);
          onSelectLink(null);
        }}
        onNodeDragStop={handleNodeDragStop}
        fitView
        fitViewOptions={{ padding: 0.2 }}
        proOptions={{ hideAttribution: true }}
      >
        <Background variant={BackgroundVariant.Dots} gap={20} size={1} color="#1e293b" />
        <Controls className="!border-onyx-border !bg-onyx-panel" />
        <MiniMap
          pannable
          zoomable
          nodeColor="#22d3ee"
          maskColor="rgba(7, 11, 18, 0.72)"
          className="!border-onyx-border !bg-onyx-panel"
        />
      </ReactFlow>
    </div>
  );
}

export function TopologyCanvas(props: TopologyCanvasInnerProps) {
  return (
    <ReactFlowProvider>
      <TopologyCanvasInner {...props} />
    </ReactFlowProvider>
  );
}
