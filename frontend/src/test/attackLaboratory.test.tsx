import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AdversaryConsolePage } from "../pages/AdversaryConsolePage";
import { AttackLaboratoryPage } from "../pages/AttackLaboratoryPage";
import { ApiError, onyxApi } from "../services/api";
import { useEventStore } from "../stores/eventStore";
import { useSystemStore } from "../stores/systemStore";
import { useTorStore } from "../stores/torStore";
import { useUiStore } from "../stores/uiStore";
import type {
  AdversaryProfileResponse,
  AttackCatalogueItem,
  AttackRecordResponse,
  AttackWatchdogStatusResponse,
  DeploymentDetailResponse,
  SybilModelResponse,
} from "../types/api";

const MOCK_PROFILES: AdversaryProfileResponse[] = [
  {
    id: "adv_passive_observer",
    name: "Passive network observer",
    description: "Observes client uplink metadata only.",
    builtin: true,
    controlled_nodes: [],
    observation_points: [
      {
        node: "client-01",
        vantage: "client_uplink",
        data_sources: ["pcap_metadata", "interface_counters"],
      },
    ],
    metadata_available: ["packet_timestamps", "packet_sizes_ip"],
    network_knowledge: "none",
    computational_resources: "commodity",
    observation_duration_s: 1800,
    capabilities: ["observe"],
    assumptions: ["Client uplink vantage only."],
    limitations: ["Cannot see destination or content."],
    expected_observations: ["Client <-> Guard TLS metadata."],
    can_see: ["Endpoints of TLS connections"],
    cannot_see: ["Circuit path beyond first hop"],
  },
  {
    id: "adv_malicious_guard",
    name: "Malicious guard relay",
    description: "Designated guard relay.",
    builtin: true,
    controlled_nodes: ["guard-01"],
    observation_points: [
      {
        node: "guard-01",
        vantage: "relay_interfaces",
        data_sources: ["pcap_metadata", "own_control_events"],
      },
    ],
    metadata_available: ["packet_timestamps", "circuit_hop_neighbors"],
    network_knowledge: "consensus",
    computational_resources: "commodity",
    observation_duration_s: 1800,
    capabilities: ["observe", "drop_selective"],
    assumptions: ["Guard selected by client."],
    limitations: ["Laboratory designation only."],
    expected_observations: ["Client <-> guard volume."],
    can_see: ["Client IP"],
    cannot_see: ["Final destination"],
  },
];

const MOCK_CATALOGUE: AttackCatalogueItem[] = [
  {
    scenario_id: "S13",
    slug: "S13-simulated-malicious-guard",
    name: "Simulated malicious guard",
    category: "relay_compromise",
    kind: "relay_compromise",
    objective: "Measure fraction of client circuits traversing designated guard.",
    description: "Marks guard simulated_compromise=true.",
    default_profile_id: "adv_malicious_guard",
    prerequisites: ["L", "C"],
    required_backend: "any",
    mode: "real",
    measurements: ["% client circuits via guard"],
    limitations: ["This is a laboratory designation."],
    default_config: {},
  },
];

const MOCK_WATCHDOG: AttackWatchdogStatusResponse = {
  active_profile: "lightweight",
  limits: {
    max_connections: 500,
    max_rate_per_s: 50,
    max_duration_s: 120,
    watchdog_cpu_pct: 90,
    watchdog_cpu_sustain_s: 30,
    watchdog_min_ram_bytes: 1073741824,
  },
  host_telemetry: {
    cpu_percent: 12.4,
    ram_available_bytes: 8 * 1024 ** 3,
    ram_available_mib: 8192,
    timing_experiment_safe: true,
  },
  active_attack_ids: [],
  as_of_seq: 10,
};

const MOCK_DEPLOYMENT: DeploymentDetailResponse = {
  id: "dep_p9ui",
  topology_id: "top_1",
  topology_name: "lab-min-ns",
  revision: 1,
  tor_backend: "namespaced",
  isolation_level: "namespaced",
  status: "running",
  lab_cidr: "10.66.16.0/24",
  consensus_ready: true,
  bootstrap_progress_pct: 100,
  started_at: "2026-12-10T04:00:00Z",
  stopped_at: null,
  error: null,
  nodes: [
    {
      deployment_id: "dep_p9ui",
      node_id: "n_g1",
      node_name: "guard-01",
      kind: "guard_relay",
      execution: "tor_process",
      status: "running",
      netns: "onyx-abc-n01",
      addresses: ["10.66.16.11/24"],
      pid: 101,
      alive: true,
      control_connected: true,
      bytes_read: 1024,
      bytes_written: 1024,
      or_port: 9001,
      dir_port: null,
      socks_port: null,
      pt_port: null,
      tor_fingerprint: "A".repeat(40),
      tor_flags: ["Guard", "Running", "Valid"],
      bootstrap_pct: 100,
      onion_address: null,
      bridge_line_redacted: null,
      simulated_compromise: false,
      intro_role: false,
      rend_role: false,
    },
    {
      deployment_id: "dep_p9ui",
      node_id: "n_e1",
      node_name: "exit-01",
      kind: "exit_relay",
      execution: "tor_process",
      status: "running",
      netns: "onyx-abc-n02",
      addresses: ["10.66.16.12/24"],
      pid: 102,
      alive: true,
      control_connected: true,
      bytes_read: 1024,
      bytes_written: 1024,
      or_port: 9001,
      dir_port: null,
      socks_port: null,
      pt_port: null,
      tor_fingerprint: "B".repeat(40),
      tor_flags: ["Exit", "Running", "Valid"],
      bootstrap_pct: 100,
      onion_address: null,
      bridge_line_redacted: null,
      simulated_compromise: false,
      intro_role: false,
      rend_role: false,
    },
  ],
  active_circuit_count: 10,
  total_circuit_count: 10,
  warnings_count: 0,
  recent_warnings: [],
  as_of_seq: 10,
};

describe("Phase 9 Attack Laboratory & Adversary Console UI", () => {
  beforeEach(() => {
    useEventStore.getState().reset();
    useSystemStore.getState().reset();
    useUiStore.getState().reset();
    useSystemStore.setState({
      auth: {
        authenticated: true,
        actor: "local-operator",
        csrf_token: "csrf_123",
        token_file_hint: "/run/onyx/api-token",
      },
    });
    useTorStore.setState({
      activeDeployment: MOCK_DEPLOYMENT,
      loadDeployments: vi.fn().mockResolvedValue(undefined),
    });
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("enforces and displays VisibilityContext violations in AdversaryConsolePage", async () => {
    vi.spyOn(onyxApi, "listAdversaryProfiles").mockResolvedValue({
      profiles: MOCK_PROFILES,
      count: MOCK_PROFILES.length,
      as_of_seq: 10,
    });
    vi.spyOn(onyxApi, "getAdversaryObservations").mockResolvedValue({
      profile_id: "adv_passive_observer",
      deployment_id: "dep_p9ui",
      permitted_observation_points: MOCK_PROFILES[0].observation_points ?? [],
      visible_captures: [],
      excluded_capture_count: 2,
      visible_events: [],
      excluded_event_count: 15,
      as_of_seq: 10,
    });
    vi.spyOn(onyxApi, "checkAdversaryVisibility").mockRejectedValue(
      new ApiError(
        "Adversary profile 'adv_passive_observer' is not permitted to consume server-01:server_uplink.",
        403,
        "ADVERSARY_VISIBILITY_VIOLATION"
      )
    );

    render(<AdversaryConsolePage />);

    await waitFor(() => {
      expect(screen.getAllByText("Passive network observer").length).toBeGreaterThanOrEqual(1);
    });

    fireEvent.click(screen.getByRole("button", { name: /Test Visibility Enforcement/i }));

    await waitFor(() => {
      expect(screen.getByTestId("visibility-check-result")).toHaveTextContent(
        /BLOCKED \(ADVERSARY_VISIBILITY_VIOLATION\)/i
      );
    });
  });

  it("launches S13 compromise designation and runs S21 Sybil Monte Carlo in AttackLaboratoryPage", async () => {
    const s13Record: AttackRecordResponse = {
      id: "atk_s13_001",
      deployment_id: "dep_p9ui",
      run_id: null,
      phase: "attack",
      scenario_id: "S13",
      kind: "relay_compromise",
      name: "Simulated malicious guard",
      objective: "Measure guard exposure.",
      adversary_profile_id: "adv_malicious_guard",
      config: { target_node_ids: ["n_g1"] },
      safety_validation: {
        passed: true,
        checks: [{ check: "target_in_active_deployment", passed: true, detail: "Verified." }],
      },
      status: "running",
      mode: "real",
      observations: {},
      measurements: {
        total_client_circuits: 10,
        circuits_via_compromised_guard: 4,
        fraction_via_compromised_guard: 0.4,
        fraction_via_compromised_any: 0.4,
        fraction_end_to_end_compromised: 0.0,
      },
      results: {
        circ_event_crosscheck: {
          total_circuits_from_events: 10,
          guard_compromised_from_events: 4,
          fraction_guard_from_events: 0.4,
          consistent_with_circuit_table: true,
        },
      },
      limitations: ["This is a laboratory designation. No Tor software was modified."],
      watchdog_tripped: false,
      watchdog_reason: null,
      started_at: "2026-12-10T04:10:00Z",
      ended_at: null,
      created_at: "2026-12-10T04:10:00Z",
      updated_at: "2026-12-10T04:10:00Z",
    };

    const mcResp: SybilModelResponse = {
      attack_id: "atk_mc_001",
      provenance: { mode: "simulated", source: "model:sybil_mc" },
      mode: "simulated",
      parameters: { seed: 212121 },
      per_circuit: {
        simulated_guard_prob: 0.151,
        simulated_guard_ci_95: [0.135, 0.168],
        analytic_guard_prob: 0.15,
        guard_matches_analytic_within_ci: true,
        simulated_exit_prob: 0.149,
        simulated_exit_ci_95: [0.134, 0.165],
        analytic_exit_prob: 0.15,
        simulated_e2e_prob: 0.023,
        simulated_e2e_ci_95: [0.017, 0.031],
        analytic_e2e_prob: 0.0225,
        analytic_e2e_effective_prob: 0.0225,
        e2e_matches_analytic_within_ci: true,
      },
      over_time: [
        {
          rotation: 1,
          day: 60,
          simulated_guard_compromise_prob: 0.151,
          simulated_guard_ci_low: 0.135,
          simulated_guard_ci_high: 0.168,
          analytic_guard_compromise_prob: 0.15,
          simulated_e2e_compromise_prob: 0.08,
          simulated_e2e_ci_low: 0.068,
          simulated_e2e_ci_high: 0.093,
        },
      ],
      final_rotation_matches_analytic_within_ci: true,
      assumptions: ["Synthetic population of 500 relays."],
      limitations: ["Strictly mode=simulated."],
      as_of_seq: 12,
    };

    vi.spyOn(onyxApi, "getAttackCatalogue").mockResolvedValue({
      scenarios: MOCK_CATALOGUE,
      count: 1,
      as_of_seq: 10,
    });
    vi.spyOn(onyxApi, "listAdversaryProfiles").mockResolvedValue({
      profiles: MOCK_PROFILES,
      count: 2,
      as_of_seq: 10,
    });
    vi.spyOn(onyxApi, "getAttackWatchdogStatus").mockResolvedValue(MOCK_WATCHDOG);
    const listSpy = vi
      .spyOn(onyxApi, "listAttacks")
      .mockResolvedValueOnce({ attacks: [], count: 0, as_of_seq: 10 })
      .mockResolvedValue({ attacks: [s13Record], count: 1, as_of_seq: 11 });
    vi.spyOn(onyxApi, "startAttack").mockResolvedValue(s13Record);
    vi.spyOn(onyxApi, "runSybilModel").mockResolvedValue(mcResp);

    render(<AttackLaboratoryPage />);

    await waitFor(() => {
      expect(screen.getByText("LIGHTWEIGHT")).toBeInTheDocument();
      expect(screen.getByText("12.4%")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /Launch S13 Designation/i }));

    await waitFor(() => {
      expect(listSpy).toHaveBeenCalledTimes(2);
      expect(screen.getByText(/CIRC Event Direct Cross-Check/i)).toBeInTheDocument();
      expect(screen.getByText(/This is a laboratory designation/i)).toBeInTheDocument();
    });

    // Switch to Sybil tab and run Monte Carlo model
    fireEvent.click(screen.getByRole("button", { name: /Sybil: Deployed & MC/i }));
    fireEvent.click(screen.getByRole("button", { name: /Run Sybil Monte Carlo/i }));

    await waitFor(() => {
      expect(screen.getByText("WITHIN 95% CI")).toBeInTheDocument();
    });
  });
});
