import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  CircuitPaddingControls,
  LiveCommandDock,
  MiniGlobeOverlay,
  VivaShowcaseBar,
} from "../features/geo-lab";
import { ArcInspectorPopover } from "../network-visualization/ArcInspectorPopover";
import { DefenceLaboratoryPage } from "../pages/DefenceLaboratoryPage";
import { PacketIntelligencePage } from "../pages/PacketIntelligencePage";
import { ReportsPage } from "../pages/ReportsPage";
import { onyxApi } from "../services/api";
import {
  DEFAULT_BGP_HIJACK,
  DEFAULT_CIRCUIT_PADDING,
  DEFAULT_ONION_POW,
  DEFAULT_RPKI_DEFENSE,
  useGeoStore,
} from "../stores/geoStore";
import { useSystemStore } from "../stores/systemStore";
import { useTopologyStore } from "../stores/topologyStore";
import { useUiStore } from "../stores/uiStore";
import type {
  CircuitOnionXRayModel,
  CircuitPaddingStateModel,
  GeoStateResponse,
  ResearchBundleExportModel,
} from "../types/api";

const ACTIVE_CIRCUIT_PADDING: CircuitPaddingStateModel = {
  ...DEFAULT_CIRCUIT_PADDING,
  enabled: true,
  status: "active",
  current_state: "GAP_INJECTION",
  negotiated_command: "PADDING_NEGOTIATED",
  real_cells_sent: 184,
  padding_cells_sent: 54,
  padding_overhead_pct: 29.35,
  hs_intro_rend_masked_pct: 92.4,
  state_counts: { IDLE: 3, BURST_OBSERVED: 8, GAP_INJECTION: 13 },
  transitions: [
    {
      step: 1,
      t_ms: 27.4,
      from_state: "IDLE",
      to_state: "BURST_OBSERVED",
      trigger: "CIRCPAD_EVENT_NONPADDING_SENT",
      cell_command: "PADDING_NEGOTIATE",
      real_cells: 8,
      padding_cells: 1,
      inter_packet_gap_ms: 66.2,
      masked_gap_ms: 27.4,
      cumulative_overhead_pct: 12.5,
      hs_signature_masked: true,
    },
    {
      step: 2,
      t_ms: 48.1,
      from_state: "BURST_OBSERVED",
      to_state: "GAP_INJECTION",
      trigger: "CIRCPAD_EVENT_INFINITY_BIN",
      cell_command: "RELAY_DROP",
      real_cells: 7,
      padding_cells: 4,
      inter_packet_gap_ms: 74.8,
      masked_gap_ms: 20.7,
      cumulative_overhead_pct: 33.3,
      hs_signature_masked: true,
    },
  ],
  classifier_comparison: {
    before: {
      recall: 0.914,
      fpr: 0.042,
      precision: 0.938,
      f1: 0.9258,
      roc_auc: 0.962,
      mean_gap_ms: 56.4,
      mean_gap_ci_95: [48.2, 64.9],
    },
    after: {
      recall: 0.376,
      fpr: 0.102,
      precision: 0.529,
      f1: 0.4395,
      roc_auc: 0.637,
      mean_gap_ms: 22.8,
      mean_gap_ci_95: [20.1, 25.4],
    },
    delta_recall: -0.538,
    delta_fpr: 0.06,
    delta_f1: -0.4863,
    mann_whitney_u: 42.0,
    mann_whitney_p: 0.000012,
    cliffs_delta: -0.854,
    cliffs_magnitude: "large",
    gap_diff_ci_95: [-42.1, -24.8],
    statistically_significant: true,
    defense_active: true,
  },
  updated_at: "2026-12-16T01:30:00Z",
};

const SAMPLE_XRAY: CircuitOnionXRayModel = {
  circuit_id: "preview-circ-general-01",
  tor_circ_id: "101",
  purpose: "GENERAL",
  status: "BUILT",
  mode: "simulated",
  client: {
    node_id: "c1",
    name: "client-01",
    kind: "tor_client",
    country_code: "PK",
    country_name: "Pakistan",
    as_number: "AS45595",
    as_org: "PTCL",
    jurisdiction_bloc: "non_aligned",
    jurisdiction_risk_level: "low",
  },
  hop_node_ids: ["c1", "g1", "m1", "e1"],
  total_rtt_ms: 166.9,
  total_cell_rate_cps: 97.5,
  throughput_kbps: 312.0,
  padding_machine_active: true,
  layers: [
    {
      layer_index: 3,
      hop_index: 1,
      role: "Guard",
      layer_title: "Layer 3 · Outer Guard Peel",
      hop_node_id: "g1",
      hop_name: "guard-01",
      country_code: "CH",
      country_name: "Switzerland",
      as_number: "AS3303",
      as_org: "Swisscom",
      jurisdiction_bloc: "non_aligned",
      jurisdiction_risk_level: "low",
      ephemeral_circ_id: "0x8001A4F2",
      symmetric_cipher_envelope: "TLS 1.3 (ECDHE-X25519 + ChaCha20-Poly1305) + Tor ntor AES-128-CTR",
      key_agreement: "ntor-curve25519-sha256-1",
      propagation_rtt_ms: 58.2,
      cumulative_rtt_ms: 58.2,
      cell_size_bytes: 512,
      link_v4_cell_bytes: 514,
      cell_throughput_cps: 97.5,
      throughput_kbps: 399.4,
      padding_machine_active: true,
    },
    {
      layer_index: 2,
      hop_index: 2,
      role: "Middle",
      layer_title: "Layer 2 · Middle Relay Peel",
      hop_node_id: "m1",
      hop_name: "middle-01",
      country_code: "DE",
      country_name: "Germany",
      as_number: "AS3320",
      as_org: "Deutsche Telekom",
      jurisdiction_bloc: "fourteen_eyes",
      jurisdiction_risk_level: "moderate",
      ephemeral_circ_id: "0x8002B91C",
      symmetric_cipher_envelope: "Tor ntorv3 AES-128-CTR (Kf_mid/Kb_mid) + SHA3-256 Running Digest",
      key_agreement: "ntorv3-curve25519-sha3",
      propagation_rtt_ms: 14.6,
      cumulative_rtt_ms: 72.8,
      cell_size_bytes: 512,
      link_v4_cell_bytes: 514,
      cell_throughput_cps: 93.6,
      throughput_kbps: 383.4,
      padding_machine_active: true,
    },
    {
      layer_index: 1,
      hop_index: 3,
      role: "Exit",
      layer_title: "Layer 1 · Inner Exit Peel",
      hop_node_id: "e1",
      hop_name: "exit-01",
      country_code: "US",
      country_name: "United States",
      as_number: "AS7018",
      as_org: "AT&T",
      jurisdiction_bloc: "five_eyes",
      jurisdiction_risk_level: "high",
      ephemeral_circ_id: "0x8003C804",
      symmetric_cipher_envelope: "Tor ntorv3 AES-128-CTR (Kf_exit/Kb_exit) + Inner App TLS 1.3",
      key_agreement: "ntorv3-curve25519-sha3",
      propagation_rtt_ms: 94.1,
      cumulative_rtt_ms: 166.9,
      cell_size_bytes: 512,
      link_v4_cell_bytes: 514,
      cell_throughput_cps: 89.7,
      throughput_kbps: 367.4,
      padding_machine_active: true,
    },
  ],
};

const SAMPLE_BUNDLE: ResearchBundleExportModel = {
  bundle_id: "bundle-20261216-013000-abcdef",
  filename: "onyx_research_bundle-20261216-013000-abcdef.zip",
  download_url: "/api/v1/geo/research-bundle/bundle-20261216-013000-abcdef/download",
  sha256: "a1b2c3d4e5f6a1b2c3d4e5f6a1b2c3d4e5f6a1b2c3d4e5f6a1b2c3d4e5f6a1b2",
  size_bytes: 28640,
  namespaces: ["client", "bridge", "guard", "middle", "exit", "onion"],
  pcapng_files: [
    {
      namespace: "client",
      filename: "captures/client.pcapng",
      ip_address: "10.66.1.10",
      peer_ip: "10.66.1.20",
      packet_count: 18,
      total_bytes: 8200,
      size_bytes: 8900,
      provenance: "simulated",
      sha256: "1111",
    },
  ],
  wireshark_files: ["wireshark/dfilters", "wireshark/colorfilters", "wireshark/WIRESHARK_GUIDE.md"],
  telemetry_file: "telemetry/experiment_telemetry.json",
  notebook_file: "reproduce_onyxs_results.ipynb",
  manifest_file: "MANIFEST.json",
  stats_summary: {},
  provenance: "simulated",
  created_at: "2026-12-16T01:30:00Z",
};

const GEO_STATE: GeoStateResponse = {
  topology_id: "topo-17",
  deployment_id: null,
  namespaced_active: false,
  countries: [],
  cables: [],
  satellites: [],
  satellite_shells: {
    LEO: { shell: "LEO", total: 6, operational: 6, status: "operational" },
    MEO: { shell: "MEO", total: 4, operational: 4, status: "operational" },
    GEO: { shell: "GEO", total: 3, operational: 3, status: "operational" },
  },
  censorship: {},
  nodes: {},
  link_physics: {},
  jurisdiction_risks: [],
  conflux: { enabled: false },
  active_commands: [],
  recent_failovers: [],
  bgp_hijack: DEFAULT_BGP_HIJACK as unknown as Record<string, unknown>,
  rpki_defense: DEFAULT_RPKI_DEFENSE as unknown as Record<string, unknown>,
  onion_pow: DEFAULT_ONION_POW as unknown as Record<string, unknown>,
  circuit_padding: ACTIVE_CIRCUIT_PADDING as unknown as Record<string, unknown>,
  circuit_xrays: [SAMPLE_XRAY as unknown as Record<string, unknown>],
  live_world: {},
  agency_tradecraft: {},
  as_of_seq: 55,
};

describe("Phase 17 Final Capstone UI", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    useSystemStore.setState({
      auth: { authenticated: true, actor: "operator", token_file_hint: "/tmp/token" },
    });
    useTopologyStore.setState({ activeTopologyId: "topo-17" });
    useUiStore.setState({
      activeSection: "attack-laboratory",
      miniGlobeOpen: true,
      globeSplitView: false,
    });
    useGeoStore.getState().hydrateFromResponse(GEO_STATE);
    useGeoStore.setState({ lastResearchBundle: null, exportingBundle: false });
    vi.spyOn(onyxApi, "getGeoState").mockResolvedValue(GEO_STATE);
  });

  afterEach(() => {
    cleanup();
  });

  it("toggles Adaptive Circuit Padding Machine and exports Research Bundle in Globe Command Dock and Mini-Globe HUD", async () => {
    const padSpy = vi.spyOn(onyxApi, "setCircuitPadding").mockResolvedValue({ as_of_seq: 56 });
    const bundleSpy = vi
      .spyOn(onyxApi, "exportResearchBundle")
      .mockResolvedValue({ bundle: SAMPLE_BUNDLE, as_of_seq: 57 });
    const anchorClickSpy = vi
      .spyOn(HTMLAnchorElement.prototype, "click")
      .mockImplementation(() => undefined);

    render(
      <>
        <LiveCommandDock
          activeCommands={[]}
          mutating={false}
          onTrigger={vi.fn()}
          onClear={vi.fn()}
        />
        <MiniGlobeOverlay />
      </>
    );

    expect(screen.getByTestId("circpad-state-pill-dock")).toHaveTextContent("GAP_INJECTION");
    expect(screen.getByTestId("circpad-state-pill-mini")).toHaveTextContent("GAP_INJECTION");

    fireEvent.click(screen.getByTestId("toggle-circuit-padding-dock"));
    await waitFor(() => expect(padSpy).toHaveBeenCalledTimes(1));

    fireEvent.click(screen.getByTestId("export-research-bundle-btn-dock"));
    await waitFor(() => expect(bundleSpy).toHaveBeenCalledTimes(1));
    expect(screen.getByTestId("research-bundle-status-dock")).toHaveTextContent(
      "reproduce_onyxs_results.ipynb"
    );

    fireEvent.click(screen.getByTestId("export-research-bundle-btn-mini-hud"));
    await waitFor(() => expect(bundleSpy).toHaveBeenCalledTimes(2));
    expect(anchorClickSpy).toHaveBeenCalledTimes(2);
  });

  it("renders interactive 3-Layer Cryptographic Onion-Peel X-Ray with CircID, cipher, RTT, risk & 512B cell rate", () => {
    render(
      <ArcInspectorPopover
        entity={{ kind: "circuit", xray: SAMPLE_XRAY }}
        mutating={false}
        onClose={vi.fn()}
        onFocus={vi.fn()}
        onToggleCable={vi.fn()}
        onToggleSatellite={vi.fn()}
      />
    );

    expect(screen.getByTestId("onion-peel-xray")).toBeInTheDocument();
    expect(screen.getByTestId("onion-peel-layer-3")).toHaveTextContent("0x8001A4F2");
    expect(screen.getByTestId("onion-peel-layer-2")).toHaveTextContent("0x8002B91C");
    expect(screen.getByTestId("onion-peel-layer-1")).toHaveTextContent("0x8003C804");

    // Click Layer 1 (Exit) to peel down to inner cipher envelope & Five Eyes high risk
    fireEvent.click(screen.getByTestId("onion-peel-layer-1"));
    const detail = screen.getByTestId("onion-peel-active-layer-detail");
    expect(detail).toHaveTextContent("Layer 1 · Inner Exit Peel");
    expect(detail).toHaveTextContent("0x8003C804");
    expect(detail).toHaveTextContent("Inner App TLS 1.3");
    expect(detail).toHaveTextContent("89.7 cells/s");
  });

  it("mounts Circuit Padding controls in Defence Laboratory and Research Bundle Export in Packet Intelligence & Reports", async () => {
    vi.spyOn(onyxApi, "getDefenceCatalogue").mockResolvedValue({
      defences: [],
      count: 0,
      comparison_templates: [],
      tor_pow_supported: true,
      tor_pow_reason: "pow: yes",
      as_of_seq: 55,
    });
    vi.spyOn(onyxApi, "listDefences").mockResolvedValue({ defences: [], count: 0, as_of_seq: 55 });
    vi.spyOn(onyxApi, "listDefenceComparisons").mockResolvedValue({
      comparisons: [],
      count: 0,
      as_of_seq: 55,
    });
    vi.spyOn(onyxApi, "listDeployments").mockResolvedValue({
      deployments: [],
      count: 0,
      as_of_seq: 55,
    });
    vi.spyOn(onyxApi, "listCaptures").mockResolvedValue({
      captures: [],
      count: 0,
      total_stored_bytes: 0,
      quota_cap_bytes: 1024 * 1024 * 512,
      as_of_seq: 55,
    });
    vi.spyOn(onyxApi, "listReports").mockResolvedValue({ reports: [], count: 0, as_of_seq: 55 });
    vi.spyOn(onyxApi, "listRuns").mockResolvedValue({
      runs: [],
      count: 0,
      scheduler: {
        active_count: 0,
        max_concurrent: 1,
        profile: "lightweight",
        queued_count: 0,
        queued_run_ids: [],
        running_run_ids: [],
      },
      as_of_seq: 55,
    });
    vi.spyOn(onyxApi, "listRunComparisons").mockResolvedValue({
      comparisons: [],
      count: 0,
      as_of_seq: 55,
    });

    const { unmount } = render(<DefenceLaboratoryPage />);
    expect(screen.getByTestId("defence-lab-circuit-padding-panel")).toBeInTheDocument();
    expect(screen.getByTestId("toggle-circuit-padding-defence-lab")).toBeInTheDocument();
    unmount();

    const r2 = render(<PacketIntelligencePage />);
    expect(screen.getByTestId("export-research-bundle-btn-packet-intelligence")).toBeInTheDocument();
    r2.unmount();

    render(<ReportsPage />);
    expect(screen.getByTestId("export-research-bundle-btn-reports")).toBeInTheDocument();
  });

  it("executes all 6 steps of the Knockout 5-Minute Viva Showcase preset deterministically", async () => {
    const execSpy = vi.fn(async (stepId: number, preset: string) => `${preset}:step-${stepId}`);
    const resetSpy = vi.fn(async () => undefined);

    render(
      <VivaShowcaseBar mutating={false} onExecuteStep={execSpy} onResetShowcase={resetSpy} />
    );

    expect(screen.getByTestId("viva-showcase-bar")).toHaveTextContent("Knockout Viva Mode");
    expect(screen.getByTestId("viva-step-1")).toHaveTextContent("1. Fiber RTT");
    expect(screen.getByTestId("viva-step-4")).toHaveTextContent("4. BGP→RPKI");
    expect(screen.getByTestId("viva-step-5")).toHaveTextContent("5. Flood→Equi-X");
    expect(screen.getByTestId("viva-step-6")).toHaveTextContent("6. Research ZIP");

    fireEvent.click(screen.getByTestId("viva-step-6"));
    await waitFor(() => expect(execSpy).toHaveBeenCalledWith(6, "knockout"));

    // Verify CircuitPaddingControls standalone works cleanly too
    render(<CircuitPaddingControls variant="defence-lab" />);
    expect(screen.getByTestId("toggle-circuit-padding-defence-lab")).toBeInTheDocument();
  });
});
