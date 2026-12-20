import { create } from "zustand";
import { ApiError, onyxApi, type TopologyExportResult } from "../services/api";
import type {
  EventEnvelope,
  LinkCreateRequest,
  LinkModel,
  LinkUpdateRequest,
  NodeCreateRequest,
  NodeModel,
  NodeUpdateRequest,
  TopologyCreateRequest,
  TopologyModel,
  TopologyRevisionSummary,
  TopologySummaryResponse,
  TopologyUpdateRequest,
  TopologyValidationResponse,
} from "../types/api";
import { emitLabMutation } from "./labMutationBus";
import { useUiStore } from "./uiStore";

const STORAGE_ACTIVE_TOPOLOGY_KEY = "onyx.activeTopologyId";

function persistActiveTopologyId(id: string | null): void {
  try {
    if (typeof window === "undefined" || !window.localStorage) return;
    if (id) {
      window.localStorage.setItem(STORAGE_ACTIVE_TOPOLOGY_KEY, id);
    } else {
      window.localStorage.removeItem(STORAGE_ACTIVE_TOPOLOGY_KEY);
    }
  } catch {
    // ignore storage failures in restricted test environments
  }
}

export function readPersistedTopologyId(): string | null {
  try {
    if (typeof window === "undefined" || !window.localStorage) return null;
    const params = new URLSearchParams(window.location.search);
    const fromUrl = params.get("topology");
    if (fromUrl) return fromUrl;
    return window.localStorage.getItem(STORAGE_ACTIVE_TOPOLOGY_KEY);
  } catch {
    return null;
  }
}

function indexById<T extends { id: string }>(items: T[]): Record<string, T> {
  const map: Record<string, T> = {};
  for (const item of items) {
    map[item.id] = item;
  }
  return map;
}

export interface TopologyConflictNotice {
  code: string;
  detail: string;
  expectedVersion: number | null;
  currentVersion: number | null;
  at: string;
}

export interface TopologyStoreState {
  topologies: TopologySummaryResponse[];
  activeTopology: TopologyModel | null;
  activeTopologyId: string | null;
  activeTopologyName: string | null;
  version: number | null;
  documentSha256: string | null;
  nodes: Record<string, NodeModel>;
  links: Record<string, LinkModel>;
  revisions: TopologyRevisionSummary[];
  validation: TopologyValidationResponse | null;
  selectedLinkId: string | null;
  includeVerificationTopologies: boolean;
  loading: boolean;
  mutating: boolean;
  conflictNotice: TopologyConflictNotice | null;
  lastError: string | null;

  setSelectedLinkId: (linkId: string | null) => void;
  setIncludeVerificationTopologies: (include: boolean) => Promise<void>;
  clearConflictNotice: () => void;
  clearError: () => void;

  loadTopologyList: (autoSelectPersisted?: boolean, includeVerification?: boolean) => Promise<void>;
  loadTopology: (topologyId: string) => Promise<TopologyModel | null>;
  createTopology: (body: TopologyCreateRequest) => Promise<TopologyModel>;
  updateTopology: (
    body: TopologyUpdateRequest,
    baseVersionOverride?: number
  ) => Promise<TopologyModel | null>;
  deleteActiveTopology: () => Promise<boolean>;
  addNode: (
    body: NodeCreateRequest,
    baseVersionOverride?: number
  ) => Promise<NodeModel | null>;
  updateNode: (
    nodeId: string,
    body: NodeUpdateRequest,
    baseVersionOverride?: number
  ) => Promise<NodeModel | null>;
  deleteNode: (nodeId: string, baseVersionOverride?: number) => Promise<boolean>;
  addLink: (
    body: LinkCreateRequest,
    baseVersionOverride?: number
  ) => Promise<LinkModel | null>;
  updateLink: (
    linkId: string,
    body: LinkUpdateRequest,
    baseVersionOverride?: number
  ) => Promise<LinkModel | null>;
  deleteLink: (linkId: string, baseVersionOverride?: number) => Promise<boolean>;
  validateActiveTopology: () => Promise<TopologyValidationResponse | null>;
  saveRevision: (label?: string, baseVersionOverride?: number) => Promise<number | null>;
  duplicateActiveTopology: (name?: string) => Promise<TopologyModel | null>;
  exportActiveTopology: (format: "json" | "yaml") => Promise<TopologyExportResult | null>;
  importTopology: (
    format: "json" | "yaml",
    content: string,
    name?: string
  ) => Promise<TopologyModel>;
  applyTopologyEvent: (event: EventEnvelope) => void;
  reset: () => void;
}

function hydrateTopologyState(
  topo: TopologyModel,
  revisions: TopologyRevisionSummary[],
  documentSha256: string
) {
  persistActiveTopologyId(topo.id);
  return {
    activeTopology: topo,
    activeTopologyId: topo.id,
    activeTopologyName: topo.name,
    version: topo.version,
    documentSha256,
    nodes: indexById(topo.nodes ?? []),
    links: indexById(topo.links ?? []),
    revisions,
    lastError: null,
  };
}

export const useTopologyStore = create<TopologyStoreState>((set, get) => {
  async function handleMutationError(err: unknown, topologyId: string): Promise<never | null> {
    if (err instanceof ApiError && err.status === 409) {
      const expected =
        typeof err.extra.expected_version === "number" ? err.extra.expected_version : null;
      const current =
        typeof err.extra.current_version === "number" ? err.extra.current_version : null;
      set({
        conflictNotice: {
          code: err.code ?? "TOPOLOGY_VERSION_CONFLICT",
          detail: err.message,
          expectedVersion: expected,
          currentVersion: current,
          at: new Date().toISOString(),
        },
        lastError: null,
      });
      await get().loadTopology(topologyId);
      return null;
    }
    const msg = err instanceof Error ? err.message : "Topology operation failed";
    set({ lastError: msg });
    throw err;
  }

  return {
    topologies: [],
    activeTopology: null,
    activeTopologyId: null,
    activeTopologyName: null,
    version: null,
    documentSha256: null,
    nodes: {},
    links: {},
    revisions: [],
    validation: null,
    selectedLinkId: null,
    includeVerificationTopologies: false,
    loading: false,
    mutating: false,
    conflictNotice: null,
    lastError: null,

    setSelectedLinkId: (linkId) => {
      if (linkId) {
        useUiStore.getState().setSelectedNodeId(null);
      }
      set({ selectedLinkId: linkId });
    },

    setIncludeVerificationTopologies: async (include) => {
      set({ includeVerificationTopologies: include });
      await get().loadTopologyList(false, include);
    },

    clearConflictNotice: () => set({ conflictNotice: null }),
    clearError: () => set({ lastError: null }),

    loadTopologyList: async (autoSelectPersisted = false, includeVerification?: boolean) => {
      set({ loading: true, lastError: null });
      const inc = includeVerification ?? get().includeVerificationTopologies;
      try {
        const res = await onyxApi.listTopologies(inc);
        set({ topologies: res.topologies, loading: false });
        if (autoSelectPersisted && !get().activeTopologyId && res.topologies.length > 0) {
          const preferredId = readPersistedTopologyId();
          const match = res.topologies.find((t) => t.id === preferredId) ?? res.topologies[0];
          if (match) {
            await get().loadTopology(match.id);
          }
        }
      } catch (err) {
        set({
          loading: false,
          lastError: err instanceof Error ? err.message : "Failed to load topologies",
        });
      }
    },

    loadTopology: async (topologyId: string) => {
      set({ loading: true, lastError: null });
      try {
        const res = await onyxApi.getTopology(topologyId);
        set({
          ...hydrateTopologyState(res.topology, res.revisions ?? [], res.document_sha256),
          validation: null,
          selectedLinkId: null,
          loading: false,
        });
        return res.topology;
      } catch (err) {
        set({
          loading: false,
          lastError: err instanceof Error ? err.message : "Failed to load topology",
        });
        return null;
      }
    },

    createTopology: async (body) => {
      set({ mutating: true, lastError: null, conflictNotice: null });
      try {
        const res = await onyxApi.createTopology(body);
        set({
          ...hydrateTopologyState(res.topology, res.revisions ?? [], res.document_sha256),
          validation: null,
          selectedLinkId: null,
          mutating: false,
        });
        useUiStore.getState().setSelectedNodeId(null);
        await get().loadTopologyList(false);
        return res.topology;
      } catch (err) {
        set({
          mutating: false,
          lastError: err instanceof Error ? err.message : "Failed to create topology",
        });
        throw err;
      }
    },

    updateTopology: async (body, baseVersionOverride) => {
      const state = get();
      if (!state.activeTopologyId || state.version === null) return null;
      const topologyId = state.activeTopologyId;
      const expectedVersion = baseVersionOverride ?? state.version;
      set({ mutating: true, lastError: null });
      try {
        const res = await onyxApi.updateTopology(topologyId, expectedVersion, body);
        set({
          ...hydrateTopologyState(res.topology, res.revisions ?? [], res.document_sha256),
          validation: null,
          mutating: false,
        });
        await get().loadTopologyList(false);
        return res.topology;
      } catch (err) {
        set({ mutating: false });
        return handleMutationError(err, topologyId);
      }
    },

    deleteActiveTopology: async () => {
      const state = get();
      if (!state.activeTopologyId || state.version === null) return false;
      const topologyId = state.activeTopologyId;
      set({ mutating: true, lastError: null });
      try {
        await onyxApi.deleteTopology(topologyId, state.version);
        persistActiveTopologyId(null);
        set({
          activeTopology: null,
          activeTopologyId: null,
          activeTopologyName: null,
          version: null,
          documentSha256: null,
          nodes: {},
          links: {},
          revisions: [],
          validation: null,
          selectedLinkId: null,
          mutating: false,
        });
        useUiStore.getState().setSelectedNodeId(null);
        await get().loadTopologyList(true);
        return true;
      } catch (err) {
        set({ mutating: false });
        await handleMutationError(err, topologyId);
        return false;
      }
    },

    addNode: async (body, baseVersionOverride) => {
      const state = get();
      if (!state.activeTopologyId || state.version === null) return null;
      const topologyId = state.activeTopologyId;
      const expectedVersion = baseVersionOverride ?? state.version;
      set({ mutating: true, lastError: null });
      try {
        const res = await onyxApi.createNode(topologyId, expectedVersion, body);
        set((prev) => {
          const nextNodes = { ...prev.nodes, [res.node.id]: res.node };
          const nextActive = prev.activeTopology
            ? { ...prev.activeTopology, version: res.version, nodes: Object.values(nextNodes) }
            : null;
          return {
            activeTopology: nextActive,
            version: res.version,
            nodes: nextNodes,
            validation: null,
            selectedLinkId: null,
            mutating: false,
          };
        });
        useUiStore.getState().setSelectedNodeId(res.node.id);
        emitLabMutation({
          source: "network_architect",
          action: "add_node",
          target: res.node.name,
          topologyId,
        });
        return res.node;
      } catch (err) {
        set({ mutating: false });
        return handleMutationError(err, topologyId);
      }
    },

    updateNode: async (nodeId, body, baseVersionOverride) => {
      const state = get();
      if (!state.activeTopologyId || state.version === null) return null;
      const topologyId = state.activeTopologyId;
      const expectedVersion = baseVersionOverride ?? state.version;
      set({ mutating: true, lastError: null });
      try {
        const res = await onyxApi.updateNode(topologyId, nodeId, expectedVersion, body);
        set((prev) => {
          const nextNodes = { ...prev.nodes, [res.node.id]: res.node };
          const nextActive = prev.activeTopology
            ? { ...prev.activeTopology, version: res.version, nodes: Object.values(nextNodes) }
            : null;
          return {
            activeTopology: nextActive,
            version: res.version,
            nodes: nextNodes,
            validation: null,
            mutating: false,
          };
        });
        emitLabMutation({
          source: "network_architect",
          action: "update_node",
          target: res.node.name,
          topologyId,
        });
        return res.node;
      } catch (err) {
        set({ mutating: false });
        return handleMutationError(err, topologyId);
      }
    },

    deleteNode: async (nodeId, baseVersionOverride) => {
      const state = get();
      if (!state.activeTopologyId || state.version === null) return false;
      const topologyId = state.activeTopologyId;
      const expectedVersion = baseVersionOverride ?? state.version;
      set({ mutating: true, lastError: null });
      try {
        const res = await onyxApi.deleteNode(topologyId, nodeId, expectedVersion);
        set((prev) => {
          const nextNodes = { ...prev.nodes };
          delete nextNodes[nodeId];
          const nextLinks = { ...prev.links };
          for (const lid of res.deleted_link_ids) {
            delete nextLinks[lid];
          }
          const nextActive = prev.activeTopology
            ? {
                ...prev.activeTopology,
                version: res.version,
                nodes: Object.values(nextNodes),
                links: Object.values(nextLinks),
              }
            : null;
          return {
            activeTopology: nextActive,
            version: res.version,
            nodes: nextNodes,
            links: nextLinks,
            validation: null,
            selectedLinkId: res.deleted_link_ids.includes(prev.selectedLinkId ?? "")
              ? null
              : prev.selectedLinkId,
            mutating: false,
          };
        });
        if (useUiStore.getState().selectedNodeId === nodeId) {
          useUiStore.getState().setSelectedNodeId(null);
        }
        emitLabMutation({
          source: "network_architect",
          action: "delete_node",
          target: nodeId,
          topologyId,
        });
        return true;
      } catch (err) {
        set({ mutating: false });
        await handleMutationError(err, topologyId);
        return false;
      }
    },

    addLink: async (body, baseVersionOverride) => {
      const state = get();
      if (!state.activeTopologyId || state.version === null) return null;
      const topologyId = state.activeTopologyId;
      const expectedVersion = baseVersionOverride ?? state.version;
      set({ mutating: true, lastError: null });
      try {
        const res = await onyxApi.createLink(topologyId, expectedVersion, body);
        set((prev) => {
          const nextLinks = { ...prev.links, [res.link.id]: res.link };
          const nextActive = prev.activeTopology
            ? { ...prev.activeTopology, version: res.version, links: Object.values(nextLinks) }
            : null;
          return {
            activeTopology: nextActive,
            version: res.version,
            links: nextLinks,
            validation: null,
            selectedLinkId: res.link.id,
            mutating: false,
          };
        });
        useUiStore.getState().setSelectedNodeId(null);
        emitLabMutation({
          source: "network_architect",
          action: "add_link",
          target: res.link.id,
          topologyId,
        });
        return res.link;
      } catch (err) {
        set({ mutating: false });
        return handleMutationError(err, topologyId);
      }
    },

    updateLink: async (linkId, body, baseVersionOverride) => {
      const state = get();
      if (!state.activeTopologyId || state.version === null) return null;
      const topologyId = state.activeTopologyId;
      const expectedVersion = baseVersionOverride ?? state.version;
      set({ mutating: true, lastError: null });
      try {
        const res = await onyxApi.updateLink(topologyId, linkId, expectedVersion, body);
        set((prev) => {
          const nextLinks = { ...prev.links, [res.link.id]: res.link };
          const nextActive = prev.activeTopology
            ? { ...prev.activeTopology, version: res.version, links: Object.values(nextLinks) }
            : null;
          return {
            activeTopology: nextActive,
            version: res.version,
            links: nextLinks,
            validation: null,
            mutating: false,
          };
        });
        emitLabMutation({
          source: "network_architect",
          action: "update_link",
          target: res.link.id,
          topologyId,
        });
        return res.link;
      } catch (err) {
        set({ mutating: false });
        return handleMutationError(err, topologyId);
      }
    },

    deleteLink: async (linkId, baseVersionOverride) => {
      const state = get();
      if (!state.activeTopologyId || state.version === null) return false;
      const topologyId = state.activeTopologyId;
      const expectedVersion = baseVersionOverride ?? state.version;
      set({ mutating: true, lastError: null });
      try {
        const res = await onyxApi.deleteLink(topologyId, linkId, expectedVersion);
        set((prev) => {
          const nextLinks = { ...prev.links };
          delete nextLinks[linkId];
          const nextActive = prev.activeTopology
            ? { ...prev.activeTopology, version: res.version, links: Object.values(nextLinks) }
            : null;
          return {
            activeTopology: nextActive,
            version: res.version,
            links: nextLinks,
            validation: null,
            selectedLinkId: prev.selectedLinkId === linkId ? null : prev.selectedLinkId,
            mutating: false,
          };
        });
        emitLabMutation({
          source: "network_architect",
          action: "delete_link",
          target: linkId,
          topologyId,
        });
        return true;
      } catch (err) {
        set({ mutating: false });
        await handleMutationError(err, topologyId);
        return false;
      }
    },

    validateActiveTopology: async () => {
      const topologyId = get().activeTopologyId;
      if (!topologyId) return null;
      set({ mutating: true, lastError: null });
      try {
        const report = await onyxApi.validateTopology(topologyId);
        set({ validation: report, mutating: false });
        return report;
      } catch (err) {
        set({
          mutating: false,
          lastError: err instanceof Error ? err.message : "Validation request failed",
        });
        throw err;
      }
    },

    saveRevision: async (label, baseVersionOverride) => {
      const state = get();
      if (!state.activeTopologyId || state.version === null) return null;
      const topologyId = state.activeTopologyId;
      const expectedVersion = baseVersionOverride ?? state.version;
      set({ mutating: true, lastError: null });
      try {
        const res = await onyxApi.saveTopologyRevision(topologyId, expectedVersion, label);
        set((prev) => ({
          revisions: [
            {
              revision: res.revision,
              label: res.label ?? null,
              sha256: res.sha256,
              created_at: res.created_at,
            },
            ...prev.revisions.filter((r) => r.revision !== res.revision),
          ],
          documentSha256: res.sha256,
          mutating: false,
        }));
        await get().loadTopologyList(false);
        return res.revision;
      } catch (err) {
        set({ mutating: false });
        await handleMutationError(err, topologyId);
        return null;
      }
    },

    duplicateActiveTopology: async (name) => {
      const topologyId = get().activeTopologyId;
      if (!topologyId) return null;
      set({ mutating: true, lastError: null });
      try {
        const res = await onyxApi.duplicateTopology(topologyId, name);
        set({
          ...hydrateTopologyState(res.topology, res.revisions ?? [], res.document_sha256),
          validation: null,
          selectedLinkId: null,
          mutating: false,
        });
        await get().loadTopologyList(false);
        return res.topology;
      } catch (err) {
        set({
          mutating: false,
          lastError: err instanceof Error ? err.message : "Duplicate failed",
        });
        throw err;
      }
    },

    exportActiveTopology: async (format) => {
      const topologyId = get().activeTopologyId;
      if (!topologyId) return null;
      try {
        const res = await onyxApi.exportTopology(topologyId, format);
        if (res.sha256) {
          set({ documentSha256: res.sha256 });
        }
        return res;
      } catch (err) {
        set({ lastError: err instanceof Error ? err.message : "Export failed" });
        throw err;
      }
    },

    importTopology: async (format, content, name) => {
      set({ mutating: true, lastError: null, conflictNotice: null });
      try {
        const res = await onyxApi.importTopology(format, content, name);
        set({
          ...hydrateTopologyState(res.topology, [], res.document_sha256),
          validation: null,
          selectedLinkId: null,
          mutating: false,
        });
        useUiStore.getState().setSelectedNodeId(null);
        await get().loadTopologyList(false);
        return res.topology;
      } catch (err) {
        set({
          mutating: false,
          lastError: err instanceof Error ? err.message : "Import failed",
        });
        throw err;
      }
    },

    applyTopologyEvent: (event) => {
      if (event.category !== "topology") return;
      const state = get();
      if (event.event_type === "topology.created" || event.event_type === "topology.deleted") {
        void get().loadTopologyList(false);
      }
      if (!state.activeTopologyId || event.topology_id !== state.activeTopologyId) {
        return;
      }
      if (
        event.topology_version !== null &&
        event.topology_version !== undefined &&
        state.version !== null &&
        event.topology_version < state.version
      ) {
        return;
      }

      const nextVersion = event.topology_version ?? state.version;
      const payload = event.payload as Record<string, unknown>;

      if (event.event_type === "topology.deleted") {
        persistActiveTopologyId(null);
        set({
          activeTopology: null,
          activeTopologyId: null,
          activeTopologyName: null,
          version: null,
          documentSha256: null,
          nodes: {},
          links: {},
          revisions: [],
          validation: null,
          selectedLinkId: null,
        });
        return;
      }

      if (event.event_type === "topology.updated") {
        set((prev) => {
          if (!prev.activeTopology) return {};
          const nextName =
            typeof payload.name === "string" ? payload.name : prev.activeTopology.name;
          const nextDesc =
            typeof payload.description === "string"
              ? payload.description
              : prev.activeTopology.description;
          const nextBackend =
            payload.tor_backend === "loopback" || payload.tor_backend === "namespaced"
              ? payload.tor_backend
              : prev.activeTopology.tor_backend;
          const nextCidr =
            typeof payload.lab_cidr === "string" ? payload.lab_cidr : prev.activeTopology.lab_cidr;
          return {
            activeTopologyName: nextName,
            version: nextVersion,
            activeTopology: {
              ...prev.activeTopology,
              name: nextName,
              description: nextDesc,
              tor_backend: nextBackend,
              lab_cidr: nextCidr,
              version: nextVersion ?? prev.activeTopology.version,
            },
          };
        });
        return;
      }

      if (
        (event.event_type === "topology.node_created" ||
          event.event_type === "topology.node_updated") &&
        payload.node &&
        typeof payload.node === "object"
      ) {
        const node = payload.node as NodeModel;
        set((prev) => {
          const nextNodes = { ...prev.nodes, [node.id]: node };
          return {
            version: nextVersion,
            nodes: nextNodes,
            activeTopology: prev.activeTopology
              ? {
                  ...prev.activeTopology,
                  version: nextVersion ?? prev.activeTopology.version,
                  nodes: Object.values(nextNodes),
                }
              : null,
          };
        });
        return;
      }

      if (event.event_type === "topology.node_deleted" && typeof payload.node_id === "string") {
        const nodeId = payload.node_id;
        const deletedLinks = Array.isArray(payload.deleted_link_ids)
          ? (payload.deleted_link_ids as string[])
          : [];
        set((prev) => {
          const nextNodes = { ...prev.nodes };
          delete nextNodes[nodeId];
          const nextLinks = { ...prev.links };
          for (const lid of deletedLinks) {
            delete nextLinks[lid];
          }
          return {
            version: nextVersion,
            nodes: nextNodes,
            links: nextLinks,
            activeTopology: prev.activeTopology
              ? {
                  ...prev.activeTopology,
                  version: nextVersion ?? prev.activeTopology.version,
                  nodes: Object.values(nextNodes),
                  links: Object.values(nextLinks),
                }
              : null,
          };
        });
        return;
      }

      if (
        (event.event_type === "topology.link_created" ||
          event.event_type === "topology.link_updated") &&
        payload.link &&
        typeof payload.link === "object"
      ) {
        const link = payload.link as LinkModel;
        set((prev) => {
          const nextLinks = { ...prev.links, [link.id]: link };
          return {
            version: nextVersion,
            links: nextLinks,
            activeTopology: prev.activeTopology
              ? {
                  ...prev.activeTopology,
                  version: nextVersion ?? prev.activeTopology.version,
                  links: Object.values(nextLinks),
                }
              : null,
          };
        });
        return;
      }

      if (event.event_type === "topology.link_deleted" && typeof payload.link_id === "string") {
        const linkId = payload.link_id;
        set((prev) => {
          const nextLinks = { ...prev.links };
          delete nextLinks[linkId];
          return {
            version: nextVersion,
            links: nextLinks,
            activeTopology: prev.activeTopology
              ? {
                  ...prev.activeTopology,
                  version: nextVersion ?? prev.activeTopology.version,
                  links: Object.values(nextLinks),
                }
              : null,
          };
        });
        return;
      }

      if (event.event_type === "topology.revision_saved" && typeof payload.revision === "number") {
        const revNum = payload.revision;
        const sha = typeof payload.sha256 === "string" ? payload.sha256 : "";
        const label = typeof payload.label === "string" ? payload.label : null;
        set((prev) => ({
          revisions: [
            { revision: revNum, label, sha256: sha, created_at: event.timestamp },
            ...prev.revisions.filter((r) => r.revision !== revNum),
          ],
          documentSha256: sha || prev.documentSha256,
        }));
      }
    },

    reset: () => {
      persistActiveTopologyId(null);
      set({
        topologies: [],
        activeTopology: null,
        activeTopologyId: null,
        activeTopologyName: null,
        version: null,
        documentSha256: null,
        nodes: {},
        links: {},
        revisions: [],
        validation: null,
        selectedLinkId: null,
        loading: false,
        mutating: false,
        conflictNotice: null,
        lastError: null,
      });
    },
  };
});
