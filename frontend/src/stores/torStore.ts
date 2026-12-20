import { create } from "zustand";
import { onyxApi } from "../services/api";
import { emitLabMutation } from "./labMutationBus";
import type {
  CircuitDetailResponse,
  ConsensusResponse,
  DeploymentDetailResponse,
  DeploymentSummaryResponse,
  DirectedCircuitCreateRequest,
  EventEnvelope,
  InferredRendezvousJoinResponse,
  OnionRoleRelaySummary,
  PluggableTransportSpec,
  SocksProbeRequest,
  SocksProbeResponse,
  StreamItemResponse,
  TorInstallationResponse,
  TorOptionSpec,
  TunnelActionRequest,
  TunnelActionResponse,
  TunnelAttackRequest,
  TunnelAttackResponse,
  TunnelCountermeasureId,
  TunnelLabStateResponse,
  TunnelObservatoryResponse,
} from "../types/api";
import { useRuntimeStore } from "./runtimeStore";

export interface TorStoreState {
  installation: TorInstallationResponse | null;
  deployments: DeploymentSummaryResponse[];
  activeDeploymentId: string | null;
  activeDeployment: DeploymentDetailResponse | null;
  circuits: CircuitDetailResponse[];
  introRelays: OnionRoleRelaySummary[];
  rendRelays: OnionRoleRelaySummary[];
  inferredRendezvousJoins: InferredRendezvousJoinResponse[];
  hsDescEvents: Array<Record<string, unknown>>;
  streams: StreamItemResponse[];
  consensus: ConsensusResponse | null;
  tunnels: TunnelObservatoryResponse | null;
  tunnelLab: TunnelLabStateResponse | null;
  transports: PluggableTransportSpec[];
  transportsHonestyNotice: string;
  torOptions: TorOptionSpec[];
  loading: boolean;
  busyAction: string | null;
  error: string | null;

  loadInstallation: () => Promise<void>;
  loadDeployments: () => Promise<void>;
  loadActiveDeployment: (deploymentId?: string) => Promise<void>;
  loadCircuitsAndStreams: (deploymentId?: string) => Promise<void>;
  loadConsensus: (deploymentId?: string) => Promise<void>;
  loadTunnels: (deploymentId?: string) => Promise<void>;
  loadTunnelLabState: () => Promise<void>;
  runTunnelAction: (req: TunnelActionRequest) => Promise<TunnelActionResponse>;
  launchTunnelAttack: (req: TunnelAttackRequest) => Promise<TunnelAttackResponse>;
  stopTunnelAttack: (
    attackId: string,
    countermeasure?: TunnelCountermeasureId,
    topologyId?: string | null
  ) => Promise<TunnelAttackResponse>;
  loadProtocolCatalogue: () => Promise<void>;
  refreshLiveTorState: () => Promise<void>;
  deployTopology: (topologyId: string, revision?: number | null) => Promise<DeploymentDetailResponse>;
  stopDeployment: (deploymentId: string) => Promise<DeploymentDetailResponse>;
  restartNode: (deploymentId: string, nodeId: string) => Promise<void>;
  sendNewnym: (nodeId: string, deploymentId?: string) => Promise<void>;
  createDirectedCircuit: (req: DirectedCircuitCreateRequest) => Promise<CircuitDetailResponse>;
  runSocksProbe: (req: SocksProbeRequest) => Promise<SocksProbeResponse>;
  applyTorEvent: (event: EventEnvelope) => void;
  clearError: () => void;
  reset: () => void;
}

let lastTorRefreshAt = 0;

export const useTorStore = create<TorStoreState>((set, get) => ({
  installation: null,
  deployments: [],
  activeDeploymentId: null,
  activeDeployment: null,
  circuits: [],
  introRelays: [],
  rendRelays: [],
  inferredRendezvousJoins: [],
  hsDescEvents: [],
  streams: [],
  consensus: null,
  tunnels: null,
  tunnelLab: null,
  transports: [],
  transportsHonestyNotice: "",
  torOptions: [],
  loading: false,
  busyAction: null,
  error: null,

  clearError: () => set({ error: null }),

  loadInstallation: async () => {
    try {
      const installation = await onyxApi.getTorInstallation();
      set({ installation, error: null });
    } catch (err) {
      set({ error: err instanceof Error ? err.message : "Failed to inspect Tor installation" });
    }
  },

  loadDeployments: async () => {
    try {
      const list = await onyxApi.listDeployments();
      set({
        deployments: list.deployments,
        activeDeploymentId: list.active_deployment_id ?? null,
      });
      if (list.active_deployment_id) {
        await get().loadActiveDeployment(list.active_deployment_id);
      } else {
        set({ activeDeployment: null });
      }
    } catch (err) {
      set({ error: err instanceof Error ? err.message : "Failed to list deployments" });
    }
  },

  loadActiveDeployment: async (deploymentId) => {
    const targetId = deploymentId ?? get().activeDeploymentId;
    if (!targetId) {
      set({ activeDeployment: null });
      useRuntimeStore.getState().syncFromDeployment(null);
      return;
    }
    try {
      const dep = await onyxApi.getDeployment(targetId);
      set({
        activeDeployment: dep,
        activeDeploymentId: dep.status === "stopped" || dep.status === "failed" ? null : dep.id,
      });
      useRuntimeStore.getState().syncFromDeployment(dep, get().circuits);
    } catch (err) {
      set({ error: err instanceof Error ? err.message : "Failed to load deployment detail" });
    }
  },

  loadCircuitsAndStreams: async (deploymentId) => {
    const depId = deploymentId ?? get().activeDeploymentId ?? undefined;
    try {
      const [circRes, strmRes] = await Promise.all([
        onyxApi.listTorCircuits(depId ? { deployment_id: depId } : undefined),
        onyxApi.listTorStreams(depId ? { deployment_id: depId } : undefined),
      ]);
      set({
        circuits: circRes.circuits ?? [],
        introRelays: circRes.intro_relays ?? [],
        rendRelays: circRes.rend_relays ?? [],
        inferredRendezvousJoins: circRes.inferred_rendezvous_joins ?? [],
        hsDescEvents: circRes.hs_desc_events ?? [],
        streams: strmRes.streams ?? [],
      });
      const activeDep = get().activeDeployment;
      if (activeDep) {
        useRuntimeStore.getState().syncFromDeployment(activeDep, circRes.circuits ?? []);
      }
    } catch (err) {
      set({ error: err instanceof Error ? err.message : "Failed to load Tor circuits/streams" });
    }
  },

  loadConsensus: async (deploymentId) => {
    const depId = deploymentId ?? get().activeDeploymentId ?? undefined;
    try {
      const consensus = await onyxApi.getTorConsensus(depId);
      set({ consensus });
    } catch (err) {
      set({ error: err instanceof Error ? err.message : "Failed to load consensus" });
    }
  },

  loadTunnels: async (deploymentId) => {
    const depId = deploymentId ?? get().activeDeploymentId ?? undefined;
    try {
      const tunnels = await onyxApi.getTunnelObservatory(depId);
      set({ tunnels });
    } catch (err) {
      set({ error: err instanceof Error ? err.message : "Failed to load Tunnel Observatory" });
    }
  },

  loadTunnelLabState: async () => {
    try {
      const tunnelLab = await onyxApi.getTunnelLabState();
      set({ tunnelLab });
    } catch {
      // Keep current state cleanly if mocked in unit tests or temporarily unreachable
    }
  },

  runTunnelAction: async (req) => {
    set({ busyAction: `tunnel:${req.transport}:${req.action}`, error: null });
    try {
      const res = await onyxApi.runTunnelLabAction(req);
      set({ tunnelLab: res.state });
      emitLabMutation({
        source: "protocol_manager",
        action: `tunnel_${req.action}`,
        target: req.transport,
        topologyId: req.topology_id ?? null,
      });
      return res;
    } catch (err) {
      set({ error: err instanceof Error ? err.message : "Tunnel action failed" });
      throw err;
    } finally {
      set({ busyAction: null });
    }
  },

  launchTunnelAttack: async (req) => {
    set({ busyAction: `tunnel_attack:${req.attack_type}`, error: null });
    try {
      const res = await onyxApi.launchTunnelAttack(req);
      set({ tunnelLab: res.state });
      emitLabMutation({
        source: "protocol_manager",
        action: `tunnel_attack:${req.attack_type}`,
        target: req.transport,
        topologyId: req.topology_id ?? null,
      });
      return res;
    } catch (err) {
      set({ error: err instanceof Error ? err.message : "Tunnel attack launch failed" });
      throw err;
    } finally {
      set({ busyAction: null });
    }
  },

  stopTunnelAttack: async (attackId, countermeasure = "none", topologyId = null) => {
    set({ busyAction: `tunnel_stop:${attackId}`, error: null });
    try {
      const res = await onyxApi.stopTunnelAttack(attackId, {
        countermeasure,
        topology_id: topologyId,
      });
      set({ tunnelLab: res.state });
      emitLabMutation({
        source: "protocol_manager",
        action: "tunnel_attack_stop",
        target: countermeasure,
        topologyId,
      });
      return res;
    } catch (err) {
      set({ error: err instanceof Error ? err.message : "Failed to stop tunnel attack" });
      throw err;
    } finally {
      set({ busyAction: null });
    }
  },

  loadProtocolCatalogue: async () => {
    try {
      const [transportsRes, optionsRes] = await Promise.all([
        onyxApi.listTransports(),
        onyxApi.listTorOptions(),
      ]);
      set({
        transports: transportsRes.transports,
        transportsHonestyNotice: transportsRes.honesty_notice,
        torOptions: optionsRes.options,
      });
    } catch (err) {
      set({ error: err instanceof Error ? err.message : "Failed to load protocol catalogue" });
    }
  },

  refreshLiveTorState: async () => {
    await get().loadDeployments();
    const depId = get().activeDeploymentId ?? undefined;
    await Promise.all([
      get().loadCircuitsAndStreams(depId),
      get().loadConsensus(depId),
      get().loadTunnels(depId),
    ]);
  },

  deployTopology: async (topologyId, revision) => {
    set({ busyAction: "deploy", error: null });
    try {
      const dep = await onyxApi.createDeployment(topologyId, revision);
      set({
        activeDeploymentId: dep.id,
        activeDeployment: dep,
      });
      useRuntimeStore.getState().syncFromDeployment(dep);
      await get().loadDeployments();
      return dep;
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Deployment failed";
      set({ error: msg });
      throw err;
    } finally {
      set({ busyAction: null });
    }
  },

  stopDeployment: async (deploymentId) => {
    set({ busyAction: "stop", error: null });
    try {
      const dep = await onyxApi.stopDeployment(deploymentId);
      set({
        activeDeploymentId: null,
        activeDeployment: dep,
        circuits: [],
        streams: [],
        introRelays: [],
        rendRelays: [],
        inferredRendezvousJoins: [],
      });
      useRuntimeStore.getState().syncFromDeployment(null);
      await get().loadDeployments();
      return dep;
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Failed to stop deployment";
      set({ error: msg });
      throw err;
    } finally {
      set({ busyAction: null });
    }
  },

  restartNode: async (deploymentId, nodeId) => {
    set({ busyAction: `restart:${nodeId}`, error: null });
    try {
      await onyxApi.restartDeploymentNode(deploymentId, nodeId);
      await get().loadActiveDeployment(deploymentId);
    } catch (err) {
      set({ error: err instanceof Error ? err.message : "Failed to restart node" });
      throw err;
    } finally {
      set({ busyAction: null });
    }
  },

  sendNewnym: async (nodeId, deploymentId) => {
    set({ busyAction: `newnym:${nodeId}`, error: null });
    try {
      await onyxApi.sendTorNewnym(nodeId, deploymentId ?? get().activeDeploymentId ?? undefined);
      await get().loadCircuitsAndStreams(deploymentId ?? get().activeDeploymentId ?? undefined);
    } catch (err) {
      set({ error: err instanceof Error ? err.message : "SIGNAL NEWNYM failed" });
      throw err;
    } finally {
      set({ busyAction: null });
    }
  },

  createDirectedCircuit: async (req) => {
    set({ busyAction: "directed-circuit", error: null });
    try {
      const created = await onyxApi.createDirectedCircuit(req);
      await get().loadCircuitsAndStreams(req.deployment_id ?? get().activeDeploymentId ?? undefined);
      return created;
    } catch (err) {
      set({ error: err instanceof Error ? err.message : "Failed to create directed circuit" });
      throw err;
    } finally {
      set({ busyAction: null });
    }
  },

  runSocksProbe: async (req) => {
    set({ busyAction: `probe:${req.target_kind}`, error: null });
    try {
      const res = await onyxApi.runSocksProbe(req);
      await Promise.all([
        get().loadCircuitsAndStreams(req.deployment_id ?? get().activeDeploymentId ?? undefined),
        get().loadTunnels(req.deployment_id ?? get().activeDeploymentId ?? undefined),
      ]);
      return res;
    } catch (err) {
      set({ error: err instanceof Error ? err.message : "SOCKS5h probe failed" });
      throw err;
    } finally {
      set({ busyAction: null });
    }
  },

  applyTorEvent: (event) => {
    const et = event.event_type;
    if (
      et === "infra.deployment_started" ||
      et === "infra.deployment_stopped" ||
      et === "infra.panic" ||
      et === "infra.cleanup_completed"
    ) {
      void get().refreshLiveTorState();
      return;
    }
    if (
      et === "geo.command_visual" &&
      typeof event.payload?.action === "string" &&
      event.payload.action.startsWith("tunnel.")
    ) {
      void get().loadTunnelLabState();
      return;
    }
    if (
      et.startsWith("tor.circuit_") ||
      et.startsWith("tor.stream_") ||
      et === "tor.consensus_updated" ||
      et === "tor.probe_completed"
    ) {
      const now = Date.now();
      if (now - lastTorRefreshAt < 1800) return;
      lastTorRefreshAt = now;
      const depId = get().activeDeploymentId ?? undefined;
      void Promise.all([
        get().loadCircuitsAndStreams(depId),
        get().loadTunnels(depId),
      ]);
    }
  },

  reset: () =>
    set({
      installation: null,
      deployments: [],
      activeDeploymentId: null,
      activeDeployment: null,
      circuits: [],
      introRelays: [],
      rendRelays: [],
      inferredRendezvousJoins: [],
      hsDescEvents: [],
      streams: [],
      consensus: null,
      tunnels: null,
      tunnelLab: null,
      transports: [],
      transportsHonestyNotice: "",
      torOptions: [],
      loading: false,
      busyAction: null,
      error: null,
    }),
}));
