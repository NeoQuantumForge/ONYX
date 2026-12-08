import { render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { CircuitExplorerPage } from "../pages/CircuitExplorerPage";
import { ProtocolLaboratoryPage } from "../pages/ProtocolLaboratoryPage";
import { TorInfrastructurePage } from "../pages/TorInfrastructurePage";
import { TunnelObservatoryPage } from "../pages/TunnelObservatoryPage";
import { onyxApi } from "../services/api";
import { useRuntimeStore } from "../stores/runtimeStore";
import { useSystemStore } from "../stores/systemStore";
import { useTopologyStore } from "../stores/topologyStore";
import { useTorStore } from "../stores/torStore";
import { useUiStore } from "../stores/uiStore";
import type {
  CircuitListResponse,
  ConsensusResponse,
  DeploymentDetailResponse,
  DeploymentListResponse,
  StreamListResponse,
  TorInstallationResponse,
  TorOptionAllowlistResponse,
  TransportCatalogueResponse,
  TunnelObservatoryResponse,
} from "../types/api";

const SAMPLE_DEPLOYMENT: DeploymentDetailResponse = {
  id: "dep_p6_001",
  topology_id: "top_p6_001",
  topology_name: "lab-min (loopback)",
  revision: 1,
  tor_backend: "loopback",
  isolation_level: "process_only",
  status: "running",
  lab_cidr: "10.66.6.0/24",
  consensus_ready: true,
  consensus_ready_elapsed_s: 14.2,
  bootstrap_progress_pct: 100,
  started_at: "2026-12-09T03:00:00Z",
  stopped_at: null,
  error: null,
  server_ports: { n_srv1: 18080 },
  active_circuit_count: 2,
  total_circuit_count: 2,
  warnings_count: 0,
  recent_warnings: [],
  nodes: [
    {
      deployment_id: "dep_p6_001",
      node_id: "n_g1",
      node_name: "guard-01",
      kind: "guard_relay",
      execution: "tor_process",
      status: "running",
      alive: true,
      pid: 41001,
      addresses: ["127.0.0.1"],
      or_port: 19001,
      dir_port: 22001,
      socks_port: null,
      pt_port: null,
      http_port: null,
      control_connected: true,
      tor_fingerprint: "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA",
      tor_flags: ["Fast", "Guard", "HSDir", "Running", "Stable", "Valid"],
      bootstrap_pct: 100,
      intro_role: true,
      rend_role: false,
      onion_address: null,
      bridge_line_redacted: null,
      rss_mb: 34.5,
      cpu_percent: 0.4,
      bytes_read: 4096,
      bytes_written: 8192,
      simulated_compromise: false,
    },
    {
      deployment_id: "dep_p6_001",
      node_id: "n_c1",
      node_name: "client-01",
      kind: "tor_client",
      execution: "tor_process",
      status: "running",
      alive: true,
      pid: 41002,
      addresses: ["127.0.0.1"],
      or_port: null,
      dir_port: null,
      socks_port: 27001,
      pt_port: null,
      http_port: null,
      control_connected: true,
      tor_fingerprint: null,
      tor_flags: [],
      bootstrap_pct: 100,
      intro_role: false,
      rend_role: false,
      onion_address: null,
      bridge_line_redacted: null,
      rss_mb: 28.2,
      cpu_percent: 0.2,
      bytes_read: 2048,
      bytes_written: 1024,
      simulated_compromise: false,
    },
  ],
  as_of_seq: 42,
};

const SAMPLE_CIRCUITS: CircuitListResponse = {
  deployment_id: "dep_p6_001",
  circuits: [
    {
      id: "circ_p6_001",
      deployment_id: "dep_p6_001",
      controller_node_id: "n_c1",
      controller_node_name: "client-01",
      tor_circ_id: "7",
      status: "BUILT",
      purpose: "GENERAL",
      hs_state: null,
      rend_query: null,
      path: [
        {
          fingerprint: "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA",
          node_id: "n_g1",
          node_name: "guard-01",
          nickname: "OnyxGuard01",
          kind: "guard_relay",
          configured_role: "guard",
          flags: ["Fast", "Guard", "Running", "Valid"],
          unknown_relay: false,
        },
      ],
      build_flags: ["IS_INTERNAL"],
      path_selection: "directed",
      build_time_ms: 88.4,
      bytes_read: 1024,
      bytes_written: 512,
      status_history: [{ status: "BUILT", ts: "2026-12-09T03:00:10Z", reason: null }],
      hop_link_conditions: [],
      streams: [],
      created_at: "2026-12-09T03:00:09Z",
      built_at: "2026-12-09T03:00:10Z",
      closed_at: null,
      reason: null,
      remote_reason: null,
      unavailable_fields: ["Encrypted Tor cell payloads (never decrypted by ONYX)"],
      mode: "real",
    },
  ],
  count: 1,
  intro_relays: [{ node_id: "n_g1", node_name: "guard-01", fingerprint: "AAAA" }],
  rend_relays: [{ node_id: "n_m1", node_name: "middle-01", fingerprint: "BBBB" }],
  inferred_rendezvous_joins: [
    {
      client_circuit_id: "circ_p6_c_rend",
      service_circuit_id: "circ_p6_s_rend",
      client_node_id: "n_c1",
      client_node_name: "client-01",
      service_node_id: "n_hs1",
      service_node_name: "onion-01",
      rendezvous_fingerprint: "BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB",
      rendezvous_node_id: "n_m1",
      rendezvous_node_name: "middle-01",
      timestamp_delta_ms: 140.5,
      onion_query: "exampleonionaddress",
      mode: "inferred",
      method: "Matched client HS_CLIENT_REND and service HS_SERVICE_REND terminal relay fingerprint",
    },
  ],
  hs_desc_events: [],
  as_of_seq: 42,
};

describe("Phase 6 Tor Infrastructure, Circuit Explorer, Protocol Lab & Tunnel Observatory UI", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    useTorStore.getState().reset();
    useRuntimeStore.getState().reset();
    useTopologyStore.getState().reset();
    useSystemStore.getState().reset();
    useUiStore.getState().reset();

    const inst: TorInstallationResponse = {
      tor: { name: "tor", binary: "tor", found: true, path: "/usr/sbin/tor", version: "Tor 0.4.9.11" },
      tor_gencert: { name: "tor-gencert", binary: "tor-gencert", found: true, path: "/usr/bin/tor-gencert", version: null },
      obfs4proxy: { name: "obfs4proxy", binary: "obfs4proxy", found: true, path: "/usr/bin/obfs4proxy", version: "obfs4proxy-0.0.14" },
      lyrebird: { name: "lyrebird", binary: "lyrebird", found: false, path: null, version: null },
      webtunnel: { name: "webtunnel", binary: "webtunnel", found: false, path: null, version: null },
      snowflake_client: { name: "snowflake-client", binary: "snowflake-client", found: false, path: null, version: null },
      chutney: {
        configured: false,
        valid: false,
        path: null,
        commit: null,
        pinned_commit: "e5a16a9f08643a9d63f1cf557f7f7d3a685b3a66",
        commit_matches_pinned: null,
        mode: "onyx_native_generator",
        note: "Using native TestingTorNetwork generator.",
      },
      control_client: "onyx-async-control-v1",
      stem_installed: false,
      stem_version: null,
      runtime_posix_ok: true,
      as_of_seq: 42,
    };

    const depList: DeploymentListResponse = {
      deployments: [
        {
          id: SAMPLE_DEPLOYMENT.id,
          topology_id: SAMPLE_DEPLOYMENT.topology_id,
          topology_name: SAMPLE_DEPLOYMENT.topology_name,
          revision: 1,
          tor_backend: "loopback",
          isolation_level: "process_only",
          status: "running",
          consensus_ready: true,
          bootstrap_progress_pct: 100,
          started_at: SAMPLE_DEPLOYMENT.started_at,
          stopped_at: null,
          error: null,
        },
      ],
      active_deployment_id: SAMPLE_DEPLOYMENT.id,
      count: 1,
      as_of_seq: 42,
    };

    const streams: StreamListResponse = {
      deployment_id: "dep_p6_001",
      streams: [],
      count: 0,
      as_of_seq: 42,
    };
    const consensus: ConsensusResponse = {
      deployment_id: "dep_p6_001",
      consensus_ready: true,
      relay_count: 1,
      routers: [
        {
          nickname: "OnyxGuard01",
          fingerprint: "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA",
          node_id: "n_g1",
          node_name: "guard-01",
          configured_role: "guard",
          address: "127.0.0.1",
          or_port: 19001,
          dir_port: 22001,
          flags: ["Fast", "Guard", "Running", "Valid"],
          bandwidth: 1000,
          published: "2026-12-09T03:00:00Z",
        },
      ],
      as_of_seq: 42,
    };
    const tunnels: TunnelObservatoryResponse = {
      deployment_id: "dep_p6_001",
      bridges: [
        {
          node_id: "n_br1",
          node_name: "bridge-obfs4-01",
          transport: "obfs4",
          status: "running",
          or_port: 19015,
          pt_port: 25001,
          fingerprint: "CCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCC",
          iat_mode: "0",
          bridge_line_redacted: "Bridge obfs4 127.0.0.1:25001 CCCC cert=<REDACTED_LAB_CERT> iat-mode=0",
          bytes_read: 5120,
          bytes_written: 6144,
        },
      ],
      bridge_clients: [],
      orconn_channels: [
        {
          node_id: "n_c1",
          node_name: "client-01",
          target: "$AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA~OnyxGuard01",
          peer_fingerprint: "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA",
          peer_node_id: "n_g1",
          peer_node_name: "guard-01",
          status: "CONNECTED",
          ncircs: 3,
          reason: null,
          updated_at: "2026-12-09T03:00:10Z",
        },
      ],
      daemon_bandwidth: [
        {
          node_id: "n_c1",
          node_name: "client-01",
          kind: "tor_client",
          bytes_read: 2048,
          bytes_written: 1024,
          last_read_bps: 0,
          last_written_bps: 0,
        },
      ],
      recent_probes: [],
      packet_capture_available: false,
      packet_capture_note: "Phase 8 capture required for wire histograms.",
      honesty_notice: "Obfuscation alters observable traffic features; it does not make traffic invisible.",
      as_of_seq: 42,
    };
    const transports: TransportCatalogueResponse = {
      transports: [
        {
          id: "obfs4",
          name: "obfs4 (obfs4proxy / lyrebird)",
          feasibility: "full",
          deployable_in_lab: true,
          available: true,
          binary_name: "obfs4proxy",
          binary_path: "/usr/bin/obfs4proxy",
          binary_version: "obfs4proxy-0.0.14",
          wire_protocol: "Elligator2 / ntor handshake",
          server_requirements: ["obfs4proxy binary"],
          client_requirements: ["ClientTransportPlugin obfs4"],
          external_requirements_public: ["None"],
          limitations: ["Does not stop end-to-end correlation."],
          honesty_notice: "Obfuscation does not guarantee anonymity.",
        },
      ],
      honesty_notice: "Obfuscation alters observable wire features; it does not guarantee anonymity.",
      as_of_seq: 42,
    };
    const optionsRes: TorOptionAllowlistResponse = {
      options: [
        {
          option: "EnforceDistinctSubnets",
          scope: "client",
          value_type: "bool",
          default_value: "0",
          allowed_values: ["0", "1"],
          min_value: null,
          max_value: null,
          public_network_deviation: true,
          description: "Allows shared /16 lab relays.",
          safety_note: "Lab only.",
        },
      ],
      count: 1,
      as_of_seq: 42,
    };

    vi.spyOn(onyxApi, "getTorInstallation").mockResolvedValue(inst);
    vi.spyOn(onyxApi, "listDeployments").mockResolvedValue(depList);
    vi.spyOn(onyxApi, "getDeployment").mockResolvedValue(SAMPLE_DEPLOYMENT);
    vi.spyOn(onyxApi, "listTorCircuits").mockResolvedValue(SAMPLE_CIRCUITS);
    vi.spyOn(onyxApi, "listTorStreams").mockResolvedValue(streams);
    vi.spyOn(onyxApi, "getTorConsensus").mockResolvedValue(consensus);
    vi.spyOn(onyxApi, "getTunnelObservatory").mockResolvedValue(tunnels);
    vi.spyOn(onyxApi, "listTransports").mockResolvedValue(transports);
    vi.spyOn(onyxApi, "listTorOptions").mockResolvedValue(optionsRes);
    vi.spyOn(onyxApi, "listTopologies").mockResolvedValue({ topologies: [], count: 0, as_of_seq: 42 });
  });

  it("renders TorInfrastructurePage with live deployment daemons, consensus, and runtimeStore sync", async () => {
    render(<TorInfrastructurePage />);
    await waitFor(() => {
      expect(screen.getAllByText("guard-01").length).toBeGreaterThan(0);
    });
    expect(screen.getByText(/PROCESS-LEVEL ISOLATION ONLY/i)).toBeInTheDocument();
    expect(screen.getByText(/OnyxGuard01/)).toBeInTheDocument();
    expect(useRuntimeStore.getState().nodeRuntime.n_g1?.status).toBe("running");
    expect(useRuntimeStore.getState().nodeRuntime.n_g1?.introRole).toBe(true);
  });

  it("renders CircuitExplorerPage with directed flag, unavailable-field notice, and INFERRED rendezvous join", async () => {
    render(<CircuitExplorerPage />);
    await waitFor(() => {
      expect(screen.getByText(/Path Selection Overridden/i)).toBeInTheDocument();
    });
    expect(screen.getByText(/Unavailable from Tor Control Protocol/i)).toBeInTheDocument();
    expect(screen.getByText(/client-01 ↔ middle-01 ↔ onion-01/)).toBeInTheDocument();
  });

  it("renders ProtocolLaboratoryPage with transport feasibility, honesty notice, and option allow-list", async () => {
    render(<ProtocolLaboratoryPage />);
    await waitFor(() => {
      expect(screen.getByText(/obfs4 \(obfs4proxy \/ lyrebird\)/i)).toBeInTheDocument();
    });
    expect(screen.getByText(/EnforceDistinctSubnets/)).toBeInTheDocument();
    expect(screen.getByText(/Transport Obfuscation Scope/i)).toBeInTheDocument();
  });

  it("renders TunnelObservatoryPage with live bridge PT state, ORCONN channels, and honest Phase 8 slot", async () => {
    render(<TunnelObservatoryPage />);
    await waitFor(() => {
      expect(screen.getByText("bridge-obfs4-01")).toBeInTheDocument();
    });
    expect(screen.getAllByText(/iat-mode=0/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/CONNECTED/).length).toBeGreaterThan(0);
    expect(screen.getByText(/PHASE 8 CAPTURE ENGINE/i)).toBeInTheDocument();
  });
});
