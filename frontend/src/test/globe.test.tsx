import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  GLOBE_RADIUS,
  NODE_STATUS_VISUALS,
  cartesianToLatLon,
  computeArcApexAltitude,
  deterministicIllustrativeGeo,
  greatCircleDistanceRad,
  hasAnyIllustrativeGeo,
  latLonToCartesian,
  sampleGreatCircleArcPoints,
} from "../network-visualization";
import { GlobeModePage } from "../pages/GlobeModePage";
import { NetworkArchitectPage } from "../pages/NetworkArchitectPage";
import { onyxApi } from "../services/api";
import { OnyxWebSocketClient, type WebSocketLike } from "../services/ws";
import { useEventStore } from "../stores/eventStore";
import { isLinkSeveredByPartitions, useRuntimeStore } from "../stores/runtimeStore";
import { useSystemStore } from "../stores/systemStore";
import { useTopologyStore } from "../stores/topologyStore";
import { useUiStore } from "../stores/uiStore";
import type { EventEnvelope, NodeModel, TopologyModel } from "../types/api";

class MockWebSocket implements WebSocketLike {
  readyState = 0;
  onopen: ((ev: Event) => void) | null = null;
  onmessage: ((ev: MessageEvent) => void) | null = null;
  onclose: ((ev: CloseEvent) => void) | null = null;
  onerror: ((ev: Event) => void) | null = null;
  sent: string[] = [];

  send(data: string): void {
    this.sent.push(data);
  }
  close(): void {
    this.readyState = 3;
    this.onclose?.(new Event("close") as CloseEvent);
  }
  simulateOpen(): void {
    this.readyState = 1;
    this.onopen?.(new Event("open"));
  }
  simulateMessage(payload: unknown): void {
    this.onmessage?.({ data: JSON.stringify(payload) } as MessageEvent);
  }
}

function makeTopology(nodes: NodeModel[], version = 1): TopologyModel {
  return {
    id: "top_globe_1",
    name: "globe-sync-lab",
    description: "Synchronized Architect & Globe test topology",
    version,
    tor_backend: "namespaced",
    lab_cidr: "10.66.5.0/24",
    nodes,
    links:
      nodes.length >= 2
        ? [
            {
              id: "link_1",
              a: nodes[0].id,
              b: nodes[1].id,
              kind: "wan",
              conditions: {
                delay_ms: 25,
                jitter_ms: 0,
                jitter_distribution: "normal",
                loss_pct: 0,
                loss_correlation_pct: 0,
                duplicate_pct: 0,
                reorder_pct: 0,
                corrupt_pct: 0,
                rate_kbit: null,
                direction: "both",
              },
            },
          ]
        : [],
    created_at: "2026-12-09T00:00:00Z",
    updated_at: "2026-12-09T00:00:00Z",
  };
}

function makeEvent(seq: number, eventType: string, overrides: Partial<EventEnvelope> = {}): EventEnvelope {
  return {
    event_id: `evt_${seq}`,
    seq,
    event_type: eventType,
    category: (eventType.split(".")[0] as EventEnvelope["category"]) ?? "infra",
    mode: "real",
    severity: "info",
    timestamp: "2026-12-09T00:00:01Z",
    mono_ns: seq * 1000,
    topology_id: "top_globe_1",
    topology_version: null,
    experiment_id: null,
    run_id: null,
    phase: null,
    subject: {},
    source: "test.phase5",
    payload: {},
    ...overrides,
  };
}

describe("ONYX Phase 5 — Globe Projection Math, Runtime Store, and Architect↔Globe Sync", () => {
  beforeEach(() => {
    useEventStore.getState().reset();
    useRuntimeStore.getState().reset();
    useTopologyStore.getState().reset();
    useSystemStore.getState().reset();
    useUiStore.getState().reset();

    useSystemStore.setState({
      auth: {
        authenticated: true,
        actor: "local-operator",
        csrf_token: "csrf_p5",
        token_file_hint: "~/.local/state/onyx/runtime/api-token",
      },
      health: {
        status: "ok",
        version: "0.1.0",
        timestamp: "2026-12-09T00:00:00Z",
        uptime_s: 12,
        runtime_fstype: "ext4",
        active_profile: "lightweight",
        database: { ok: true, dialect: "sqlite", journal_mode: "wal", latency_ms: 0.4 },
        as_of_seq: 1,
      },
    });
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("computes accurate lat/lon <-> Cartesian spherical projections, distances, and antipodal arcs", () => {
    const [nx, ny, nz] = latLonToCartesian(90, 0, 2);
    expect(nx).toBeCloseTo(0, 6);
    expect(ny).toBeCloseTo(2, 6);
    expect(nz).toBeCloseTo(0, 6);

    const [ex, ey, ez] = latLonToCartesian(0, 0, 2);
    expect(ex).toBeCloseTo(2, 6);
    expect(ey).toBeCloseTo(0, 6);
    expect(ez).toBeCloseTo(0, 6);

    const [eastX, eastY, eastZ] = latLonToCartesian(0, 90, 2);
    expect(eastX).toBeCloseTo(0, 6);
    expect(eastY).toBeCloseTo(0, 6);
    expect(eastZ).toBeCloseTo(-2, 6);

    // Round-trip accuracy across hemispheres
    for (const [lat, lon] of [
      [50.11, 8.68],
      [37.77, -122.42],
      [-33.87, 151.21],
      [35.68, 139.65],
    ]) {
      const [x, y, z] = latLonToCartesian(lat, lon, GLOBE_RADIUS);
      expect(Math.hypot(x, y, z)).toBeCloseTo(GLOBE_RADIUS, 6);
      const back = cartesianToLatLon(x, y, z);
      expect(back.lat).toBeCloseTo(lat, 4);
      expect(back.lon).toBeCloseTo(lon, 4);
    }

    // Distance and arc altitude monotonicity
    const dShort = greatCircleDistanceRad(50.1, 8.6, 48.8, 2.3);
    const dLong = greatCircleDistanceRad(40.7, -74.0, 35.68, 139.65);
    expect(dLong).toBeGreaterThan(dShort);
    expect(computeArcApexAltitude(dLong)).toBeGreaterThan(computeArcApexAltitude(dShort));

    // Antipodal arc generates valid elevated finite points
    const antiPts = sampleGreatCircleArcPoints(0, 0, 0, 180, GLOBE_RADIUS, 16);
    expect(antiPts).toHaveLength(17);
    const mid = antiPts[8];
    expect(Math.hypot(mid[0], mid[1], mid[2])).toBeGreaterThan(GLOBE_RADIUS + 0.5);

    // Deterministic illustrative fallback
    const g1 = deterministicIllustrativeGeo("node_x", "guard_relay");
    const g2 = deterministicIllustrativeGeo("node_x", "guard_relay");
    expect(g1).toEqual(g2);
    expect(g1.basis).toBe("illustrative");
  });

  it("projects WebSocket runtime events (status, compromise, isolation, partition, circuits, throughput) into runtimeStore", () => {
    const sockets: MockWebSocket[] = [];
    const client = new OnyxWebSocketClient({
      wsFactory: () => {
        const ws = new MockWebSocket();
        sockets.push(ws);
        return ws;
      },
    });
    client.start();
    sockets[0].simulateOpen();

    sockets[0].simulateMessage({
      op: "event",
      event: makeEvent(10, "infra.node_status_changed", {
        subject: { node_id: "node_g1" },
        payload: { node_id: "node_g1", status: "running", pid: 4242, tor_fingerprint: "AAAA" },
      }),
    });
    sockets[0].simulateMessage({
      op: "event",
      event: makeEvent(11, "attack.node_compromise_simulated", {
        category: "attack",
        mode: "simulated",
        subject: { node_id: "node_g1" },
        payload: { node_id: "node_g1", profile: "malicious_guard" },
      }),
    });
    sockets[0].simulateMessage({
      op: "event",
      event: makeEvent(12, "defence.node_isolated", {
        category: "defence",
        subject: { node_id: "node_e1" },
        payload: { node_id: "node_e1", method: "network" },
      }),
    });
    sockets[0].simulateMessage({
      op: "event",
      event: makeEvent(13, "emulation.partition_applied", {
        category: "emulation",
        payload: { partition_id: "part_1", link_ids: ["link_1"], set_a: ["node_g1"], set_b: ["node_e1"] },
      }),
    });
    sockets[0].simulateMessage({
      op: "event",
      event: makeEvent(14, "tor.circuit_built", {
        category: "tor",
        subject: { circuit_id: "circ_1", node_id: "node_c1" },
        payload: {
          circuit_id: "circ_1",
          purpose: "HS_SERVICE_INTRO",
          hop_node_ids: ["node_c1", "node_g1", "node_e1"],
        },
      }),
    });
    sockets[0].simulateMessage({
      op: "metrics",
      series: [
        {
          metric: "throughput_bps",
          subject: { link_id: "link_1" },
          points: [["2026-12-09T00:00:05Z", 125000]],
          unit: "bps",
          mode: "real",
        },
      ],
    });

    const rt = useRuntimeStore.getState();
    expect(rt.nodeRuntime["node_g1"].status).toBe("running");
    expect(rt.nodeRuntime["node_g1"].simulatedCompromise).toBe(true);
    expect(rt.nodeRuntime["node_e1"].status).toBe("isolated");
    expect(rt.nodeRuntime["node_e1"].introRole).toBe(true);
    expect(rt.activeCircuitCount).toBe(1);
    expect(rt.circuits["circ_1"].hopNodeIds).toEqual(["node_c1", "node_g1", "node_e1"]);
    expect(isLinkSeveredByPartitions("link_1", "node_g1", "node_e1", rt.partitions)).toBe(true);
    expect(rt.linkThroughputBps["link_1"]).toBe(125000);

    client.stop();
  });

  it("synchronizes node create/edit/delete, shared selection, and status-change events identically across Architect and Globe", async () => {
    const initialNodes: NodeModel[] = [
      {
        id: "node_g1",
        name: "guard-01",
        kind: "guard_relay",
        execution: "tor_process",
        config: { or_port: 9001, requested_role: "guard" },
        layout: {
          architect: [120, 140],
          globe: { lat: 50.1, lon: 8.6, basis: "illustrative" },
        },
        tags: [],
      },
      {
        id: "node_e1",
        name: "exit-01",
        kind: "exit_relay",
        execution: "tor_process",
        config: { or_port: 9002, requested_role: "exit" },
        layout: {
          architect: [380, 140],
          globe: { lat: 40.7, lon: -74.0, basis: "declared" },
        },
        tags: [],
      },
    ];
    const topo = makeTopology(initialNodes, 1);
    const topoNodes = topo.nodes ?? [];
    const topoLinks = topo.links ?? [];
    vi.spyOn(onyxApi, "listTopologies").mockResolvedValue({
      topologies: [
        {
          id: topo.id,
          name: topo.name,
          description: topo.description,
          version: topo.version,
          tor_backend: topo.tor_backend,
          lab_cidr: topo.lab_cidr,
          node_count: topoNodes.length,
          link_count: topoLinks.length,
          latest_revision: null,
          created_at: topo.created_at,
          updated_at: topo.updated_at,
        },
      ],
      count: 1,
      as_of_seq: 1,
    });
    vi.spyOn(onyxApi, "getTopology").mockResolvedValue({
      topology: topo,
      revisions: [],
      document_sha256: "sha_p5",
      as_of_seq: 1,
    });

    useTopologyStore.setState({
      topologies: [],
      activeTopology: topo,
      activeTopologyId: topo.id,
      activeTopologyName: topo.name,
      version: 1,
      nodes: { node_g1: initialNodes[0], node_e1: initialNodes[1] },
      links: { link_1: topoLinks[0] },
    });

    // Render Globe Mode: illustrative watermark + lightweight badge + 0 active traffic flows
    const { unmount } = render(<GlobeModePage />);
    expect(screen.getByTestId("illustrative-geo-watermark")).toBeInTheDocument();
    expect(screen.getByTestId("globe-lightweight-badge")).toBeInTheDocument();
    expect(screen.getByTestId("globe-traffic-arcs")).toHaveTextContent("Active Flows: 0");
    expect(screen.getByTestId("globe-node-item-guard-01")).toBeInTheDocument();

    // Select guard-01 in Globe -> selection persists in shared uiStore
    fireEvent.click(screen.getByTestId("globe-node-item-guard-01"));
    expect(useUiStore.getState().selectedNodeId).toBe("node_g1");
    expect(screen.getByTestId("globe-selected-node-name")).toHaveTextContent("guard-01");

    // Simulate Architect creating, renaming, and deleting a node via WebSocket events (no reload!)
    const addedNode: NodeModel = {
      id: "node_m1",
      name: "middle-01",
      kind: "middle_relay",
      execution: "tor_process",
      config: {},
      layout: { architect: [240, 220], globe: { lat: 48.8, lon: 2.3, basis: "illustrative" } },
      tags: [],
    };
    act(() => {
      useTopologyStore.getState().applyTopologyEvent(
        makeEvent(20, "topology.node_created", {
          category: "topology",
          topology_version: 2,
          payload: { node: addedNode },
        })
      );
    });
    expect(screen.getByTestId("globe-node-item-middle-01")).toBeInTheDocument();

    act(() => {
      useTopologyStore.getState().applyTopologyEvent(
        makeEvent(21, "topology.node_updated", {
          category: "topology",
          topology_version: 3,
          payload: { node: { ...addedNode, name: "middle-renamed" } },
        })
      );
    });
    expect(screen.getByTestId("globe-node-item-middle-renamed")).toBeInTheDocument();

    act(() => {
      useTopologyStore.getState().applyTopologyEvent(
        makeEvent(22, "topology.node_deleted", {
          category: "topology",
          topology_version: 4,
          payload: { node_id: "node_m1", deleted_link_ids: [] },
        })
      );
    });
    expect(screen.queryByTestId("globe-node-item-middle-renamed")).not.toBeInTheDocument();

    // Test-inject a runtime status change event -> verify identical color/status in Globe & Architect
    act(() => {
      useRuntimeStore.getState().applyRuntimeEvent(
        makeEvent(23, "infra.node_status_changed", {
          subject: { node_id: "node_g1" },
          payload: { node_id: "node_g1", status: "degraded" },
        })
      );
    });

    const expectedHex = NODE_STATUS_VISUALS.degraded.hex;
    expect(screen.getByTestId("globe-node-item-guard-01")).toHaveAttribute(
      "data-runtime-status",
      "degraded"
    );
    expect(screen.getByTestId("globe-node-item-guard-01")).toHaveAttribute(
      "data-status-color",
      expectedHex
    );
    expect(screen.getByTestId("globe-selected-status")).toHaveAttribute(
      "data-status-color",
      expectedHex
    );

    // Switch to Network Architect -> selection and runtime status color/badge match identically!
    unmount();
    render(<NetworkArchitectPage />);
    expect(useUiStore.getState().selectedNodeId).toBe("node_g1");
    await waitFor(() => {
      const archNode = screen.getByTestId("canvas-node-guard-01");
      expect(archNode).toHaveAttribute("data-runtime-status", "degraded");
      expect(archNode).toHaveAttribute("data-status-color", expectedHex);
      expect(screen.getByTestId("architect-node-status-guard-01")).toHaveTextContent("DEGRADED");
    });
  });

  it("hides illustrative watermark when all nodes are declared and preserves architect coords on globe save", async () => {
    const declaredNodes: NodeModel[] = [
      {
        id: "node_d1",
        name: "guard-declared",
        kind: "guard_relay",
        execution: "tor_process",
        config: {},
        layout: {
          architect: [145, 290],
          globe: { lat: 50.1, lon: 8.6, basis: "declared" },
        },
        tags: [],
      },
    ];
    expect(hasAnyIllustrativeGeo(declaredNodes)).toBe(false);

    const topo = makeTopology(declaredNodes, 1);
    vi.spyOn(onyxApi, "listTopologies").mockResolvedValue({
      topologies: [],
      count: 0,
      as_of_seq: 1,
    });
    const updateSpy = vi.spyOn(onyxApi, "updateNode").mockResolvedValue({
      topology_id: topo.id,
      version: 2,
      as_of_seq: 2,
      node: {
        ...declaredNodes[0],
        layout: {
          architect: [145, 290],
          globe: { lat: 35.68, lon: 139.65, basis: "declared" },
        },
      },
    });

    useSystemStore.setState({
      health: {
        status: "ok",
        version: "0.1.0",
        timestamp: "2026-12-09T00:00:00Z",
        uptime_s: 12,
        runtime_fstype: "ext4",
        active_profile: "research",
        database: { ok: true, dialect: "sqlite", journal_mode: "wal", latency_ms: 0.4 },
        as_of_seq: 1,
      },
    });
    useTopologyStore.setState({
      activeTopology: topo,
      activeTopologyId: topo.id,
      activeTopologyName: topo.name,
      version: 1,
      nodes: { node_d1: declaredNodes[0] },
      links: {},
    });
    useUiStore.getState().setSelectedNodeId("node_d1");

    render(<GlobeModePage />);
    expect(screen.queryByTestId("illustrative-geo-watermark")).not.toBeInTheDocument();
    expect(screen.queryByTestId("globe-lightweight-badge")).not.toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Globe Latitude"), { target: { value: "35.68" } });
    fireEvent.change(screen.getByLabelText("Globe Longitude"), { target: { value: "139.65" } });
    fireEvent.click(screen.getByRole("button", { name: /Save Position/i }));

    await waitFor(() => {
      expect(updateSpy).toHaveBeenCalledWith(topo.id, "node_d1", 1, {
        layout: {
          architect: [145, 290],
          globe: { lat: 35.68, lon: 139.65, basis: "declared" },
        },
      });
    });
  });
});
