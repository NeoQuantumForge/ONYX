import { create } from "zustand";
import { isValidNodeRuntimeStatus } from "../network-visualization/visualEncoding";
import type {
  CircuitDetailResponse,
  DeploymentDetailResponse,
  EventEnvelope,
  MetricWireSeries,
  NodeRuntimeStatus,
} from "../types/api";

/**
 * Live deployment, emulation, Tor circuit, and link-throughput runtime projection store.
 * Shared identically by Network Architect (2D) and Globe Mode (3D).
 * Never stores synthetic placeholder values when no deployment/event has populated it.
 */
export interface NodeRuntimeRecord {
  nodeId: string;
  status: NodeRuntimeStatus;
  pid: number | null;
  torFingerprint: string | null;
  torFlags: string[];
  introRole: boolean;
  rendRole: boolean;
  simulatedCompromise: boolean;
  compromiseProfile: string | null;
  lastUpdatedSeq: number;
  lastUpdatedAt: string | null;
}

export interface RuntimeCircuitRecord {
  circuitId: string;
  controllerNodeId: string | null;
  status: "launched" | "extended" | "built" | "failed" | "closed";
  purpose: string | null;
  hsState: string | null;
  hopNodeIds: string[];
  lastUpdatedSeq: number;
}

export interface RuntimePartitionRecord {
  partitionId: string;
  linkIds: string[];
  setA: string[];
  setB: string[];
  appliedSeq: number;
}

export function isLinkSeveredByPartitions(
  linkId: string,
  nodeA: string,
  nodeB: string,
  partitions: Record<string, RuntimePartitionRecord>
): boolean {
  for (const part of Object.values(partitions)) {
    if (part.linkIds.includes(linkId)) return true;
    const crossAB = part.setA.includes(nodeA) && part.setB.includes(nodeB);
    const crossBA = part.setA.includes(nodeB) && part.setB.includes(nodeA);
    if (crossAB || crossBA) return true;
  }
  return false;
}

function defaultNodeRecord(nodeId: string): NodeRuntimeRecord {
  return {
    nodeId,
    status: "defined",
    pid: null,
    torFingerprint: null,
    torFlags: [],
    introRole: false,
    rendRole: false,
    simulatedCompromise: false,
    compromiseProfile: null,
    lastUpdatedSeq: 0,
    lastUpdatedAt: null,
  };
}

function extractNodeId(event: EventEnvelope): string | null {
  if (event.subject?.node_id) return event.subject.node_id;
  const payload = event.payload as Record<string, unknown>;
  if (typeof payload.node_id === "string" && payload.node_id.trim()) {
    return payload.node_id;
  }
  return null;
}

function extractStringArray(raw: unknown): string[] {
  if (!Array.isArray(raw)) return [];
  return raw.filter((item): item is string => typeof item === "string" && item.length > 0);
}

function extractCircuitHops(payload: Record<string, unknown>): string[] {
  if (Array.isArray(payload.hop_node_ids)) {
    return extractStringArray(payload.hop_node_ids);
  }
  if (Array.isArray(payload.path)) {
    const ids: string[] = [];
    for (const hop of payload.path) {
      if (typeof hop === "string" && hop) {
        ids.push(hop);
      } else if (hop && typeof hop === "object" && typeof (hop as Record<string, unknown>).node_id === "string") {
        ids.push((hop as Record<string, unknown>).node_id as string);
      }
    }
    return ids;
  }
  return [];
}

function recomputeActiveCircuits(circuits: Record<string, RuntimeCircuitRecord>): number | null {
  const entries = Object.values(circuits);
  if (entries.length === 0) return null;
  return entries.filter((c) => c.status !== "closed" && c.status !== "failed").length;
}

const THROUGHPUT_METRICS = new Set([
  "throughput_bps",
  "goodput_bps",
  "link_throughput_bps",
  "wire_throughput_bps",
]);

export interface RuntimeStoreState {
  activeDeploymentId: string | null;
  nodeRuntime: Record<string, NodeRuntimeRecord>;
  circuits: Record<string, RuntimeCircuitRecord>;
  partitions: Record<string, RuntimePartitionRecord>;
  linkThroughputBps: Record<string, number>;
  activeCircuitCount: number | null;
  activeCaptureCount: number | null;
  lastRuntimeSeq: number;

  applyRuntimeEvent: (event: EventEnvelope) => void;
  ingestRuntimeMetrics: (series: MetricWireSeries[]) => void;
  syncFromDeployment: (
    deployment: DeploymentDetailResponse | null,
    circuits?: CircuitDetailResponse[]
  ) => void;
  reset: () => void;
}

export const useRuntimeStore = create<RuntimeStoreState>((set) => ({
  activeDeploymentId: null,
  nodeRuntime: {},
  circuits: {},
  partitions: {},
  linkThroughputBps: {},
  activeCircuitCount: null,
  activeCaptureCount: null,
  lastRuntimeSeq: 0,

  applyRuntimeEvent: (event) => {
    const payload = (event.payload ?? {}) as Record<string, unknown>;
    const seq = event.seq;

    set((state) => {
      const nextLastSeq = Math.max(state.lastRuntimeSeq, seq);

      if (event.event_type === "infra.deployment_started") {
        const depId =
          event.subject?.deployment_id ??
          (typeof payload.deployment_id === "string" ? payload.deployment_id : state.activeDeploymentId);
        return { activeDeploymentId: depId ?? null, lastRuntimeSeq: nextLastSeq };
      }

      if (event.event_type === "infra.deployment_stopped") {
        return {
          activeDeploymentId: null,
          circuits: {},
          activeCircuitCount: 0,
          lastRuntimeSeq: nextLastSeq,
        };
      }

      if (event.event_type === "capture.started") {
        return {
          activeCaptureCount: (state.activeCaptureCount ?? 0) + 1,
          lastRuntimeSeq: nextLastSeq,
        };
      }

      if (event.event_type === "capture.stopped" || event.event_type === "capture.completed") {
        return {
          activeCaptureCount: Math.max(0, (state.activeCaptureCount ?? 1) - 1),
          lastRuntimeSeq: nextLastSeq,
        };
      }

      if (event.event_type === "infra.panic" || event.event_type === "infra.cleanup_completed") {
        const nextNodes: Record<string, NodeRuntimeRecord> = {};
        for (const [id, rec] of Object.entries(state.nodeRuntime)) {
          nextNodes[id] = {
            ...rec,
            status: "stopped",
            pid: null,
            introRole: false,
            rendRole: false,
            simulatedCompromise: false,
            compromiseProfile: null,
            lastUpdatedSeq: Math.max(rec.lastUpdatedSeq, seq),
            lastUpdatedAt: event.timestamp,
          };
        }
        return {
          activeDeploymentId: null,
          nodeRuntime: nextNodes,
          circuits: {},
          partitions: {},
          linkThroughputBps: {},
          activeCircuitCount: null,
          activeCaptureCount: 0,
          lastRuntimeSeq: nextLastSeq,
        };
      }

      if (event.event_type === "infra.node_status_changed") {
        const nodeId = extractNodeId(event);
        const statusRaw = payload.status;
        if (!nodeId || !isValidNodeRuntimeStatus(statusRaw)) return { lastRuntimeSeq: nextLastSeq };
        const existing = state.nodeRuntime[nodeId] ?? defaultNodeRecord(nodeId);
        if (seq < existing.lastUpdatedSeq) return {};
        const nextRecord: NodeRuntimeRecord = {
          ...existing,
          status: statusRaw,
          pid: typeof payload.pid === "number" ? payload.pid : existing.pid,
          torFingerprint:
            typeof payload.tor_fingerprint === "string"
              ? payload.tor_fingerprint
              : existing.torFingerprint,
          simulatedCompromise:
            typeof payload.simulated_compromise === "boolean"
              ? payload.simulated_compromise
              : existing.simulatedCompromise,
          lastUpdatedSeq: seq,
          lastUpdatedAt: event.timestamp,
        };
        return {
          nodeRuntime: { ...state.nodeRuntime, [nodeId]: nextRecord },
          lastRuntimeSeq: nextLastSeq,
        };
      }

      if (event.event_type === "emulation.node_failure_injected") {
        const nodeId = extractNodeId(event);
        if (!nodeId) return { lastRuntimeSeq: nextLastSeq };
        const existing = state.nodeRuntime[nodeId] ?? defaultNodeRecord(nodeId);
        if (seq < existing.lastUpdatedSeq) return {};
        return {
          nodeRuntime: {
            ...state.nodeRuntime,
            [nodeId]: {
              ...existing,
              status: "failed",
              lastUpdatedSeq: seq,
              lastUpdatedAt: event.timestamp,
            },
          },
          lastRuntimeSeq: nextLastSeq,
        };
      }

      if (event.event_type === "emulation.node_recovered") {
        const nodeId = extractNodeId(event);
        if (!nodeId) return { lastRuntimeSeq: nextLastSeq };
        const existing = state.nodeRuntime[nodeId] ?? defaultNodeRecord(nodeId);
        if (seq < existing.lastUpdatedSeq) return {};
        return {
          nodeRuntime: {
            ...state.nodeRuntime,
            [nodeId]: {
              ...existing,
              status: "running",
              lastUpdatedSeq: seq,
              lastUpdatedAt: event.timestamp,
            },
          },
          lastRuntimeSeq: nextLastSeq,
        };
      }

      if (event.event_type === "defence.node_isolated") {
        const nodeId = extractNodeId(event);
        if (!nodeId) return { lastRuntimeSeq: nextLastSeq };
        const existing = state.nodeRuntime[nodeId] ?? defaultNodeRecord(nodeId);
        if (seq < existing.lastUpdatedSeq) return {};
        const isolated = payload.isolated !== false;
        return {
          nodeRuntime: {
            ...state.nodeRuntime,
            [nodeId]: {
              ...existing,
              status: isolated ? "isolated" : "running",
              lastUpdatedSeq: seq,
              lastUpdatedAt: event.timestamp,
            },
          },
          lastRuntimeSeq: nextLastSeq,
        };
      }

      if (event.event_type === "attack.node_compromise_simulated") {
        const nodeId = extractNodeId(event);
        if (!nodeId) return { lastRuntimeSeq: nextLastSeq };
        const existing = state.nodeRuntime[nodeId] ?? defaultNodeRecord(nodeId);
        if (seq < existing.lastUpdatedSeq) return {};
        const compromised = payload.compromised !== false;
        return {
          nodeRuntime: {
            ...state.nodeRuntime,
            [nodeId]: {
              ...existing,
              simulatedCompromise: compromised,
              compromiseProfile:
                compromised && typeof payload.profile === "string" ? payload.profile : null,
              lastUpdatedSeq: seq,
              lastUpdatedAt: event.timestamp,
            },
          },
          lastRuntimeSeq: nextLastSeq,
        };
      }

      if (event.event_type === "attack.stopped") {
        const targetNodeId = extractNodeId(event);
        const nextNodes = { ...state.nodeRuntime };
        if (targetNodeId && nextNodes[targetNodeId]) {
          nextNodes[targetNodeId] = {
            ...nextNodes[targetNodeId],
            simulatedCompromise: false,
            compromiseProfile: null,
            lastUpdatedSeq: Math.max(nextNodes[targetNodeId].lastUpdatedSeq, seq),
            lastUpdatedAt: event.timestamp,
          };
        } else {
          for (const [id, rec] of Object.entries(nextNodes)) {
            if (rec.simulatedCompromise) {
              nextNodes[id] = {
                ...rec,
                simulatedCompromise: false,
                compromiseProfile: null,
                lastUpdatedSeq: Math.max(rec.lastUpdatedSeq, seq),
                lastUpdatedAt: event.timestamp,
              };
            }
          }
        }
        return { nodeRuntime: nextNodes, lastRuntimeSeq: nextLastSeq };
      }

      if (event.event_type === "tor.relay_flags_changed") {
        const nodeId = extractNodeId(event);
        if (!nodeId) return { lastRuntimeSeq: nextLastSeq };
        const existing = state.nodeRuntime[nodeId] ?? defaultNodeRecord(nodeId);
        if (seq < existing.lastUpdatedSeq) return {};
        const flags = extractStringArray(payload.flags ?? payload.tor_flags);
        return {
          nodeRuntime: {
            ...state.nodeRuntime,
            [nodeId]: {
              ...existing,
              torFlags: flags,
              lastUpdatedSeq: seq,
              lastUpdatedAt: event.timestamp,
            },
          },
          lastRuntimeSeq: nextLastSeq,
        };
      }

      if (event.event_type === "emulation.partition_applied") {
        const partitionId =
          typeof payload.partition_id === "string"
            ? payload.partition_id
            : event.subject?.link_id ?? `part_${seq}`;
        const linkIds = extractStringArray(payload.link_ids);
        if (event.subject?.link_id && !linkIds.includes(event.subject.link_id)) {
          linkIds.push(event.subject.link_id);
        }
        const record: RuntimePartitionRecord = {
          partitionId,
          linkIds,
          setA: extractStringArray(payload.set_a),
          setB: extractStringArray(payload.set_b),
          appliedSeq: seq,
        };
        return {
          partitions: { ...state.partitions, [partitionId]: record },
          lastRuntimeSeq: nextLastSeq,
        };
      }

      if (event.event_type === "emulation.partition_healed") {
        const partitionId =
          typeof payload.partition_id === "string"
            ? payload.partition_id
            : event.subject?.link_id ?? null;
        if (!partitionId) {
          return { partitions: {}, lastRuntimeSeq: nextLastSeq };
        }
        const nextParts = { ...state.partitions };
        delete nextParts[partitionId];
        return { partitions: nextParts, lastRuntimeSeq: nextLastSeq };
      }

      if (
        event.event_type === "tor.circuit_launched" ||
        event.event_type === "tor.circuit_extended" ||
        event.event_type === "tor.circuit_built" ||
        event.event_type === "tor.circuit_failed" ||
        event.event_type === "tor.circuit_closed"
      ) {
        const circuitId =
          event.subject?.circuit_id ??
          (typeof payload.circuit_id === "string" ? payload.circuit_id : null);
        if (!circuitId) return { lastRuntimeSeq: nextLastSeq };
        const existing = state.circuits[circuitId];
        if (existing && seq < existing.lastUpdatedSeq) return {};

        const statusMap: Record<string, RuntimeCircuitRecord["status"]> = {
          "tor.circuit_launched": "launched",
          "tor.circuit_extended": "extended",
          "tor.circuit_built": "built",
          "tor.circuit_failed": "failed",
          "tor.circuit_closed": "closed",
        };
        const status = statusMap[event.event_type];
        const hops = extractCircuitHops(payload);
        const hopNodeIds = hops.length > 0 ? hops : existing?.hopNodeIds ?? [];
        const purpose =
          typeof payload.purpose === "string" ? payload.purpose : existing?.purpose ?? null;
        const hsState =
          typeof payload.hs_state === "string" ? payload.hs_state : existing?.hsState ?? null;

        const nextCircuits = { ...state.circuits };
        if (status === "closed" || status === "failed") {
          delete nextCircuits[circuitId];
        } else {
          nextCircuits[circuitId] = {
            circuitId,
            controllerNodeId:
              event.subject?.node_id ??
              (typeof payload.controller_node_id === "string"
                ? payload.controller_node_id
                : existing?.controllerNodeId ?? null),
            status,
            purpose,
            hsState,
            hopNodeIds,
            lastUpdatedSeq: seq,
          };
        }

        // Update dynamic intro/rend badges on relays when Tor reports HS_SERVICE_INTRO / HS_CLIENT_REND
        const nextNodes = { ...state.nodeRuntime };
        const terminalHop = hopNodeIds[hopNodeIds.length - 1];
        if (terminalHop && status === "built") {
          const isIntro = purpose === "HS_SERVICE_INTRO" || hsState === "HSSI_ESTABLISHED";
          const isRend = purpose === "HS_CLIENT_REND" || hsState === "HSCR_JOINED";
          if (isIntro || isRend) {
            const nodeRec = nextNodes[terminalHop] ?? defaultNodeRecord(terminalHop);
            nextNodes[terminalHop] = {
              ...nodeRec,
              introRole: nodeRec.introRole || isIntro,
              rendRole: nodeRec.rendRole || isRend,
              lastUpdatedSeq: Math.max(nodeRec.lastUpdatedSeq, seq),
              lastUpdatedAt: event.timestamp,
            };
          }
        }

        return {
          circuits: nextCircuits,
          nodeRuntime: nextNodes,
          activeCircuitCount: recomputeActiveCircuits(nextCircuits),
          lastRuntimeSeq: nextLastSeq,
        };
      }

      return {};
    });
  },

  ingestRuntimeMetrics: (series) => {
    set((state) => {
      let changed = false;
      const nextThroughput = { ...state.linkThroughputBps };
      for (const item of series) {
        if (!THROUGHPUT_METRICS.has(item.metric) || item.points.length === 0) continue;
        const linkId = item.subject?.link_id;
        if (!linkId) continue;
        const latestVal = item.points[item.points.length - 1][1];
        if (typeof latestVal === "number" && Number.isFinite(latestVal)) {
          nextThroughput[linkId] = Math.max(0, latestVal);
          changed = true;
        }
      }
      return changed ? { linkThroughputBps: nextThroughput } : {};
    });
  },

  syncFromDeployment: (deployment, circuits) => {
    set((state) => {
      if (!deployment) {
        return {
          activeDeploymentId: null,
          activeCircuitCount: null,
        };
      }
      const nextNodes: Record<string, NodeRuntimeRecord> = { ...state.nodeRuntime };
      for (const node of deployment.nodes ?? []) {
        const statusVal: NodeRuntimeStatus = isValidNodeRuntimeStatus(node.status)
          ? node.status
          : "defined";
        const existing = nextNodes[node.node_id] ?? defaultNodeRecord(node.node_id);
        nextNodes[node.node_id] = {
          ...existing,
          status: statusVal,
          pid: node.pid ?? null,
          torFingerprint: node.tor_fingerprint ?? existing.torFingerprint,
          torFlags: Array.isArray(node.tor_flags) ? node.tor_flags : existing.torFlags,
          introRole: Boolean(node.intro_role),
          rendRole: Boolean(node.rend_role),
          simulatedCompromise: Boolean(node.simulated_compromise),
          lastUpdatedSeq: Math.max(existing.lastUpdatedSeq, deployment.as_of_seq),
        };
      }
      const nextCircuits: Record<string, RuntimeCircuitRecord> = { ...state.circuits };
      if (circuits) {
        for (const circ of circuits) {
          const st = circ.status.toLowerCase();
          if (st === "closed" || st === "failed") {
            delete nextCircuits[circ.id];
          } else if (st === "launched" || st === "extended" || st === "built") {
            nextCircuits[circ.id] = {
              circuitId: circ.id,
              controllerNodeId: circ.controller_node_id,
              status: st,
              purpose: circ.purpose ?? null,
              hsState: circ.hs_state ?? null,
              hopNodeIds: (circ.path ?? [])
                .map((h) => h.node_id)
                .filter((id): id is string => typeof id === "string" && id.length > 0),
              lastUpdatedSeq: deployment.as_of_seq,
            };
          }
        }
      }
      return {
        activeDeploymentId:
          deployment.status === "stopped" || deployment.status === "failed" ? null : deployment.id,
        nodeRuntime: nextNodes,
        circuits: nextCircuits,
        activeCircuitCount:
          deployment.active_circuit_count ?? recomputeActiveCircuits(nextCircuits),
        lastRuntimeSeq: Math.max(state.lastRuntimeSeq, deployment.as_of_seq),
      };
    });
  },

  reset: () =>
    set({
      activeDeploymentId: null,
      nodeRuntime: {},
      circuits: {},
      partitions: {},
      linkThroughputBps: {},
      activeCircuitCount: null,
      activeCaptureCount: null,
      lastRuntimeSeq: 0,
    }),
}));
