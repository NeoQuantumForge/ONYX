import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { DefenceLaboratoryPage } from "../pages/DefenceLaboratoryPage";
import { onyxApi } from "../services/api";
import { useEventStore } from "../stores/eventStore";
import { useSystemStore } from "../stores/systemStore";
import { useTorStore } from "../stores/torStore";

const MOCK_CATALOGUE = {
  defences: [
    {
      id: "S24-network-isolation",
      scenario_id: "S24",
      kind: "node_isolation" as const,
      method: "network",
      origin: "network_level" as const,
      name: "Compromised-Node Isolation (Network nftables)",
      description: "Drops traffic on eth0",
      default_hypothesis: "Removes node from new circuits",
      requires_namespaced: true,
      reversible: true,
      metrics_measured: ["recovery_time_ms"],
    },
    {
      id: "S25-onyx-cover-traffic",
      scenario_id: "S25",
      kind: "cover_traffic" as const,
      method: "constant_rate",
      origin: "onyx_implemented" as const,
      name: "ONYX Constant-Rate Cover Traffic",
      description: "Fixed-rate dummy requests",
      default_hypothesis: "Injects measurable overhead",
      requires_namespaced: false,
      reversible: true,
      metrics_measured: ["overhead_bytes"],
    },
  ],
  comparison_templates: [
    {
      template_kind: "s22_selective_drop_vs_isolation" as const,
      scenario_id: "S29",
      name: "S22 Selective Packet Dropping vs. S24 Compromised-Node Isolation",
      description: "Phased comparison",
      requires_namespaced: true,
      primary_metric: "failure_rate_pct",
      cost_metrics: ["ttfb_mean_ms"],
      default_hypothesis: {
        metric: "failure_rate_pct",
        direction: "decrease",
        min_effect_delta: 15,
        alpha: 0.05,
      },
    },
  ],
  tor_pow_supported: true,
  tor_pow_reason: "Tor compiled with Equi-X PoW module (pow: yes).",
  count: 2,
  as_of_seq: 10,
};

const MOCK_DEFENCES = {
  defences: [
    {
      id: "def_001",
      deployment_id: "dep_ns1",
      run_id: null,
      phase: "defence",
      scenario_id: "S24",
      kind: "node_isolation",
      origin: "network_level" as const,
      name: "S24 Node Isolation (network) — guard-01",
      hypothesis: "Removes guard-01 from all new circuits.",
      target_node_ids: ["n_g1"],
      config: { method: "network" },
      previous_state: {},
      status: "active",
      mode: "real" as const,
      measurements: { recovery_time_ms: 1420.5, new_circuits_via_target: 0 },
      results: { removed_from_new_circuits: true },
      limitations: ["Lab network only."],
      reversal_verified: false,
      activated_at: "2026-12-10T05:00:00Z",
      deactivated_at: null,
      created_at: "2026-12-10T05:00:00Z",
      updated_at: "2026-12-10T05:00:00Z",
    },
  ],
  count: 1,
  as_of_seq: 11,
};

const MOCK_COMPARISONS = {
  comparisons: [
    {
      id: "cmp_001",
      deployment_id: "dep_ns1",
      scenario_id: "S29",
      template_kind: "s22_selective_drop_vs_isolation",
      name: "S22 Selective Packet Dropping vs. S24 Compromised-Node Isolation",
      hypothesis: { metric: "failure_rate_pct", direction: "decrease", min_effect_delta: 15, alpha: 0.05 },
      repetitions: 5,
      seed: 42,
      include_defence_only: true,
      config: {},
      status: "completed",
      mode: "inferred" as const,
      phase_samples: {},
      phase_summaries: {},
      pairwise_stats: {
        attack_defence_vs_attack: {
          failure_rate_pct: {
            delta_mean: -85.0,
            delta_mean_ci_95: [-95.0, -75.0],
            cliffs_delta: -1.0,
            cliffs_magnitude: "large",
            cohens_d: -8.5,
            mann_whitney_p: 0.0079,
            welch_p: 0.0004,
          },
        },
      },
      tradeoff_rows: [
        {
          phase: "baseline",
          repetitions: 5,
          failure_rate_pct_mean: 0.0,
          failure_rate_pct_ci_95: [0.0, 0.0],
          ttfb_mean_ms: 35.2,
          ttfb_ci_95: [30.1, 40.3],
          wire_bytes_delta_mean: 14000,
          wire_bytes_delta_ci_95: [12000, 16000],
        },
        {
          phase: "attack",
          repetitions: 5,
          failure_rate_pct_mean: 85.0,
          failure_rate_pct_ci_95: [75.0, 95.0],
          ttfb_mean_ms: 190.4,
          ttfb_ci_95: [160.0, 220.0],
          wire_bytes_delta_mean: 8500,
          wire_bytes_delta_ci_95: [7000, 10000],
        },
        {
          phase: "attack_defence",
          repetitions: 5,
          failure_rate_pct_mean: 0.0,
          failure_rate_pct_ci_95: [0.0, 0.0],
          ttfb_mean_ms: 41.0,
          ttfb_ci_95: [35.0, 47.0],
          wire_bytes_delta_mean: 15200,
          wire_bytes_delta_ci_95: [13000, 17400],
        },
      ],
      conclusion: {
        verdict: "hypothesis_supported",
        summary: "Pre-set threshold met: delta failure_rate_pct = -85.000 (p = 0.0079 < alpha = 0.05).",
      },
      warnings: [],
      limitations: ["Private lab only."],
      started_at: "2026-12-10T05:00:00Z",
      ended_at: "2026-12-10T05:01:00Z",
      created_at: "2026-12-10T05:00:00Z",
      updated_at: "2026-12-10T05:01:00Z",
    },
  ],
  count: 1,
  as_of_seq: 12,
};

describe("DefenceLaboratoryPage (Phase 10)", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    useSystemStore.setState({
      auth: {
        authenticated: true,
        actor: "operator",
        csrf_token: "tok",
        token_file_hint: "/tmp/t",
      },
    });
    useEventStore.setState({ lastSeq: 12 });
    useTorStore.setState({
      activeDeployment: {
        id: "dep_ns1",
        topology_id: "top_1",
        topology_name: "lab-min (namespaced)",
        revision: 1,
        tor_backend: "namespaced",
        isolation_level: "namespaced",
        status: "running",
        lab_cidr: "10.66.16.0/24",
        consensus_ready: true,
        bootstrap_progress_pct: 100,
        active_circuit_count: 10,
        started_at: "2026-12-10T05:00:00Z",
        stopped_at: null,
        error: null,
        as_of_seq: 12,
        nodes: [
          {
            deployment_id: "dep_ns1",
            node_id: "n_g1",
            node_name: "guard-01",
            kind: "guard_relay",
            execution: "tor_process",
            status: "running",
            netns: "onyx-abc-g1",
            addresses: ["10.66.16.11/24"],
            pid: 101,
            or_port: 9001,
            dir_port: null,
            socks_port: null,
            pt_port: null,
            tor_fingerprint: "B".repeat(40),
            tor_flags: ["Guard", "Running", "Valid"],
            bootstrap_pct: 100,
            onion_address: null,
            bridge_line_redacted: null,
            alive: true,
            control_connected: true,
            bytes_read: 0,
            bytes_written: 0,
            intro_role: false,
            rend_role: false,
            simulated_compromise: false,
          },
          {
            deployment_id: "dep_ns1",
            node_id: "n_c1",
            node_name: "client-01",
            kind: "tor_client",
            execution: "tor_process",
            status: "running",
            netns: "onyx-abc-c1",
            addresses: ["10.66.16.21/24"],
            pid: 102,
            or_port: null,
            dir_port: null,
            socks_port: 9050,
            pt_port: null,
            tor_fingerprint: null,
            tor_flags: [],
            bootstrap_pct: 100,
            onion_address: null,
            bridge_line_redacted: null,
            alive: true,
            control_connected: true,
            bytes_read: 0,
            bytes_written: 0,
            intro_role: false,
            rend_role: false,
            simulated_compromise: false,
          },
        ],
        total_circuit_count: 10,
        warnings_count: 0,
        recent_warnings: [],
      },
    });
    vi.spyOn(onyxApi, "getDefenceCatalogue").mockResolvedValue(MOCK_CATALOGUE);
    vi.spyOn(onyxApi, "listDefences").mockResolvedValue(MOCK_DEFENCES);
    vi.spyOn(onyxApi, "listDefenceComparisons").mockResolvedValue(MOCK_COMPARISONS);
    vi.spyOn(onyxApi, "getRelayHealth").mockResolvedValue({
      deployment_id: "dep_ns1",
      measured_at: "2026-12-10T05:00:00Z",
      formula: { expression: "40 * alive + 30 * control_responsive + 20 * (bootstrap_pct / 100) + 10 * penalty" },
      nodes: [
        {
          node_id: "n_g1",
          node_name: "guard-01",
          kind: "guard_relay",
          status: "running",
          isolated: false,
          health_score: 100,
          inputs: {
            process_alive: true,
            control_responsive: true,
            control_rtt_ms: 1.4,
            bootstrap_pct: 100,
            log_warnings: 0,
          },
          mode: "real",
          source: "tor.control:health",
        },
      ],
      count: 1,
      mode: "real",
      as_of_seq: 12,
    });
  });

  it("renders Defence Laboratory KPIs, origin tags, and S24 isolation controls", async () => {
    render(<DefenceLaboratoryPage />);
    await waitFor(() => {
      expect(screen.getByText("Defence Laboratory")).toBeInTheDocument();
      expect(screen.getByText("TOR HS POW: SUPPORTED")).toBeInTheDocument();
      expect(screen.getAllByText("S24 Node Isolation (network) — guard-01").length).toBeGreaterThan(0);
    });
  });

  it("shows explicit ONYX-IMPLEMENTED caveat in S25 Padding & Cover Traffic tab", async () => {
    render(<DefenceLaboratoryPage />);
    fireEvent.click(screen.getByRole("button", { name: "S25 Padding & Cover Traffic" }));
    await waitFor(() => {
      expect(screen.getByText("ONYX-IMPLEMENTED")).toBeInTheDocument();
      expect(screen.getByText(/NOT a built-in Tor feature/i)).toBeInTheDocument();
    });
  });

  it("renders Config Audit drift findings and transparent Relay Health formula", async () => {
    vi.spyOn(onyxApi, "runConfigAudit").mockResolvedValue({
      deployment_id: "dep_ns1",
      audited_at: "2026-12-10T05:05:00Z",
      passed: false,
      drift_detected: true,
      drift_count: 1,
      security_error_count: 0,
      binary_mismatch_count: 0,
      tor_pow_supported: true,
      tor_pow_reason: "pow: yes",
      node_audits: [
        {
          node_id: "n_c1",
          node_name: "client-01",
          kind: "tor_client",
          torrc_sha256_expected: "abc",
          torrc_sha256_actual: "abc",
          torrc_hash_ok: true,
          torrc_security_passed: true,
          deviation_count: 2,
          controller_checked: true,
          checked_options: [{ option: "SafeLogging", expected: "1", actual: "0", drifted: true }],
          drift_count: 1,
        },
      ],
      drift_findings: [
        {
          node_id: "n_c1",
          node_name: "client-01",
          kind: "tor_client",
          source: "tor.control:GETCONF",
          option: "SafeLogging",
          expected: "1",
          actual: "0",
          severity: "warning",
          message: "SafeLogging drifted",
        },
      ],
      security_errors: [],
      binary_integrity: [],
      downgrade_indicators: [],
      mode: "real",
      as_of_seq: 13,
    });

    render(<DefenceLaboratoryPage />);
    fireEvent.click(screen.getByRole("button", { name: "Config Audit, Drift & Health" }));
    fireEvent.click(screen.getByRole("button", { name: "Run Config Audit & Drift Check" }));

    await waitFor(() => {
      expect(screen.getByText("DRIFT / ISSUE DETECTED")).toBeInTheDocument();
      expect(screen.getByText(/SafeLogging: expected=1 actual=0/i)).toBeInTheDocument();
      expect(screen.getByText(/40 \* alive/i)).toBeInTheDocument();
    });
  });

  it("renders S29 comparison table, effect sizes, verdict, and R < 5 warning", async () => {
    render(<DefenceLaboratoryPage />);
    fireEvent.click(screen.getByRole("button", { name: "S29 Attack vs. Defence" }));

    await waitFor(() => {
      expect(screen.getByText("HYPOTHESIS SUPPORTED")).toBeInTheDocument();
      expect(screen.getByText(/-1\.000 \(large\)/)).toBeInTheDocument();
    });

    const repInput = screen.getByLabelText(/Repetitions/i);
    fireEvent.change(repInput, { target: { value: "3" } });
    await waitFor(() => {
      expect(screen.getByText(/below the recommended minimum R >= 5/i)).toBeInTheDocument();
    });
  });
});
