import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { InspectorPanel } from "../components/InspectorPanel";
import { NetworkArchitectPage } from "../pages/NetworkArchitectPage";
import { ApiError, onyxApi } from "../services/api";
import { useSystemStore } from "../stores/systemStore";
import { useTopologyStore } from "../stores/topologyStore";
import { useUiStore } from "../stores/uiStore";
import type { EventEnvelope, LinkModel, NodeModel, TopologyModel } from "../types/api";

const NODE_DA: NodeModel = {
  id: "node_da1",
  name: "da-01",
  kind: "directory_authority",
  execution: "tor_process",
  config: { or_port: 5000, dir_port: 7000, v3_auth_voting_interval_s: 20, address: "10.66.1.11" },
  layout: { architect: [100, 80], globe: { lat: 52.5, lon: 13.4, basis: "illustrative" } },
  tags: ["authority"],
  adversary_profile_id: null,
};

const NODE_GUARD: NodeModel = {
  id: "node_g1",
  name: "guard-01",
  kind: "guard_relay",
  execution: "tor_process",
  config: { or_port: 9001, requested_role: "guard", hsdir: true, exit_policy: "reject_all" },
  layout: { architect: [320, 80], globe: null },
  tags: [],
  adversary_profile_id: null,
};

const LINK_1: LinkModel = {
  id: "link_1",
  a: "node_da1",
  b: "node_g1",
  kind: "wan",
  conditions: {
    delay_ms: 25,
    jitter_ms: 2,
    jitter_distribution: "normal",
    loss_pct: 0,
    loss_correlation_pct: 0,
    duplicate_pct: 0,
    reorder_pct: 0,
    corrupt_pct: 0,
    rate_kbit: 5000,
    direction: "both",
  },
};

const SAMPLE_TOPO: TopologyModel = {
  id: "top_001",
  name: "Lab Small",
  description: "Test topology",
  version: 2,
  tor_backend: "namespaced",
  lab_cidr: "10.66.1.0/24",
  nodes: [NODE_DA, NODE_GUARD],
  links: [LINK_1],
  created_at: "2026-12-09T00:00:00Z",
  updated_at: "2026-12-09T00:01:00Z",
};

describe("Phase 4 Network Architect Store & UI", () => {
  beforeEach(() => {
    useTopologyStore.getState().reset();
    useSystemStore.getState().reset();
    useUiStore.getState().reset();

    useSystemStore.setState({
      auth: {
        authenticated: true,
        actor: "cookie-session",
        csrf_token: "csrf_123",
        token_file_hint: "~/.local/state/onyx/runtime/api-token",
      },
    });
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("handles 409 TOPOLOGY_VERSION_CONFLICT by recording conflictNotice and refetching latest topology", async () => {
    useTopologyStore.setState({
      activeTopology: SAMPLE_TOPO,
      activeTopologyId: SAMPLE_TOPO.id,
      activeTopologyName: SAMPLE_TOPO.name,
      version: 2,
      nodes: { [NODE_DA.id]: NODE_DA, [NODE_GUARD.id]: NODE_GUARD },
      links: { [LINK_1.id]: LINK_1 },
    });

    vi.spyOn(onyxApi, "updateNode").mockRejectedValue(
      new ApiError("Topology version conflict", 409, "TOPOLOGY_VERSION_CONFLICT", {
        expected_version: 2,
        current_version: 3,
      })
    );

    const freshTopo: TopologyModel = {
      ...SAMPLE_TOPO,
      version: 3,
      nodes: [NODE_DA, { ...NODE_GUARD, name: "guard-01-from-tab-a" }],
    };
    const refetchSpy = vi.spyOn(onyxApi, "getTopology").mockResolvedValue({
      topology: freshTopo,
      revisions: [],
      document_sha256: "abc123",
      as_of_seq: 10,
    });

    const result = await useTopologyStore.getState().updateNode(NODE_GUARD.id, { name: "stale" }, 2);
    expect(result).toBeNull();
    expect(refetchSpy).toHaveBeenCalledWith(SAMPLE_TOPO.id);

    const state = useTopologyStore.getState();
    expect(state.version).toBe(3);
    expect(state.nodes[NODE_GUARD.id].name).toBe("guard-01-from-tab-a");
    expect(state.conflictNotice?.code).toBe("TOPOLOGY_VERSION_CONFLICT");
    expect(state.conflictNotice?.currentVersion).toBe(3);
  });

  it("applies live WebSocket topology.* events in version order and ignores stale versions", () => {
    useTopologyStore.setState({
      activeTopology: SAMPLE_TOPO,
      activeTopologyId: SAMPLE_TOPO.id,
      activeTopologyName: SAMPLE_TOPO.name,
      version: 2,
      nodes: { [NODE_DA.id]: NODE_DA, [NODE_GUARD.id]: NODE_GUARD },
      links: { [LINK_1.id]: LINK_1 },
    });

    const makeTopoEvent = (
      seq: number,
      eventType: string,
      topoVersion: number,
      payload: Record<string, unknown>
    ): EventEnvelope => ({
      event_id: `evt_${seq}`,
      seq,
      event_type: eventType,
      category: "topology",
      mode: "real",
      severity: "info",
      timestamp: "2026-12-09T00:02:00Z",
      mono_ns: seq * 1000,
      topology_id: SAMPLE_TOPO.id,
      topology_version: topoVersion,
      experiment_id: null,
      run_id: null,
      phase: null,
      subject: {},
      source: "network.topology",
      payload,
    });

    // Stale version 1 should be ignored
    useTopologyStore
      .getState()
      .applyTopologyEvent(
        makeTopoEvent(11, "topology.node_deleted", 1, { node_id: NODE_DA.id, deleted_link_ids: [] })
      );
    expect(useTopologyStore.getState().nodes[NODE_DA.id]).toBeDefined();

    // Newer version 3 adds a node
    const exitNode: NodeModel = {
      id: "node_e1",
      name: "exit-01",
      kind: "exit_relay",
      execution: "tor_process",
      config: { or_port: 9001, requested_role: "exit", exit_policy: "lab_only" },
      layout: { architect: [500, 80], globe: null },
      tags: [],
      adversary_profile_id: null,
    };
    useTopologyStore
      .getState()
      .applyTopologyEvent(makeTopoEvent(12, "topology.node_created", 3, { node: exitNode }));
    expect(useTopologyStore.getState().version).toBe(3);
    expect(useTopologyStore.getState().nodes.node_e1?.name).toBe("exit-01");

    // Version 4 deletes guard and its incident link
    useTopologyStore.getState().applyTopologyEvent(
      makeTopoEvent(13, "topology.node_deleted", 4, {
        node_id: NODE_GUARD.id,
        deleted_link_ids: [LINK_1.id],
      })
    );
    expect(useTopologyStore.getState().nodes[NODE_GUARD.id]).toBeUndefined();
    expect(useTopologyStore.getState().links[LINK_1.id]).toBeUndefined();
  });

  it("renders NetworkArchitectPage with palette, node/link editors, validation panel, and shared Inspector", async () => {
    vi.spyOn(onyxApi, "listTopologies").mockResolvedValue({
      topologies: [
        {
          id: SAMPLE_TOPO.id,
          name: SAMPLE_TOPO.name,
          description: SAMPLE_TOPO.description,
          version: SAMPLE_TOPO.version,
          tor_backend: SAMPLE_TOPO.tor_backend,
          lab_cidr: SAMPLE_TOPO.lab_cidr,
          node_count: 2,
          link_count: 1,
          latest_revision: null,
          created_at: SAMPLE_TOPO.created_at,
          updated_at: SAMPLE_TOPO.updated_at,
        },
      ],
      count: 1,
      as_of_seq: 5,
    });
    vi.spyOn(onyxApi, "getTopology").mockResolvedValue({
      topology: SAMPLE_TOPO,
      revisions: [],
      document_sha256: "deadbeef12345678",
      as_of_seq: 5,
    });

    const createNodeSpy = vi.spyOn(onyxApi, "createNode").mockResolvedValue({
      topology_id: SAMPLE_TOPO.id,
      version: 3,
      node: {
        id: "node_m1",
        name: "middle-01",
        kind: "middle_relay",
        execution: "tor_process",
        config: { or_port: 9001, requested_role: "middle", exit_policy: "reject_all" },
        layout: { architect: [200, 200], globe: null },
        tags: [],
        adversary_profile_id: null,
      },
      as_of_seq: 6,
    });

    const validateSpy = vi.spyOn(onyxApi, "validateTopology").mockResolvedValue({
      topology_id: SAMPLE_TOPO.id,
      topology_version: 3,
      valid: false,
      error_count: 1,
      warning_count: 1,
      issues: [
        {
          rule_id: "DIR_AUTH_QUORUM_LOW",
          level: "warning",
          message: "Only 1 directory authority defined.",
          node_id: null,
          link_id: null,
        },
        {
          rule_id: "RELAY_PATH_DIVERSITY",
          level: "error",
          message: "Need >= 3 relays with guard/middle/exit.",
          node_id: NODE_GUARD.id,
          link_id: null,
        },
      ],
      profile: "lightweight",
      tor_process_count: 3,
      tor_process_limit: 12,
      as_of_seq: 7,
    });

    render(
      <>
        <NetworkArchitectPage />
        <InspectorPanel />
      </>
    );

    await waitFor(() => {
      expect(screen.getByTestId("topology-version-pill")).toHaveTextContent("v2");
    });

    // Click palette item to add a Middle Relay
    fireEvent.click(screen.getByTestId("palette-add-middle_relay"));
    await waitFor(() => {
      expect(createNodeSpy).toHaveBeenCalledWith(
        SAMPLE_TOPO.id,
        2,
        expect.objectContaining({ name: "middle-01", kind: "middle_relay" })
      );
    });

    // Newly added node is selected and shown in the NodeConfigForm
    expect(screen.getByLabelText("Node Name")).toHaveValue("middle-01");

    // Shared Inspector displays the selected node when opened
    act(() => {
      useUiStore.getState().setInspectorOpen(true);
    });
    expect(screen.getByLabelText("Shared Inspector")).toHaveTextContent("middle-01");

    // Run Validation and click an issue targeting guard-01
    fireEvent.click(screen.getByRole("button", { name: /Run Validation/i }));
    await waitFor(() => {
      expect(validateSpy).toHaveBeenCalledWith(SAMPLE_TOPO.id);
      expect(screen.getByText("RELAY_PATH_DIVERSITY")).toBeInTheDocument();
      expect(screen.getByText("DIR_AUTH_QUORUM_LOW")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByText("RELAY_PATH_DIVERSITY"));
    await waitFor(() => {
      expect(screen.getByLabelText("Node Name")).toHaveValue("guard-01");
    });

    // Selecting a link renders LinkConfigForm with conditions inputs
    act(() => {
      useTopologyStore.getState().setSelectedLinkId(LINK_1.id);
    });
    expect(screen.getByLabelText("Delay (ms)")).toHaveValue(25);
    expect(screen.getByLabelText("Rate Limit (kbit/s)")).toHaveValue(5000);
  });
});
