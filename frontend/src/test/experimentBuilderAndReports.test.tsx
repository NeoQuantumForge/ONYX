import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ExperimentBuilderPage } from "../pages/ExperimentBuilderPage";
import { ReportsPage } from "../pages/ReportsPage";
import { onyxApi } from "../services/api";
import { useEventStore } from "../stores/eventStore";
import { useExperimentStore } from "../stores/experimentStore";
import { useTopologyStore } from "../stores/topologyStore";
import type {
  CatalogueScenarioResponse,
  ExperimentResponse,
  ReportResponse,
  RunComparisonResponse,
  RunPlaybackResponse,
  RunResponse,
} from "../types/api";

const SAMPLE_SCENARIO: CatalogueScenarioResponse = {
  scenario_id: "S02",
  catalogue_ref: "S02-circuit-construction",
  category: "normal_operation",
  name: "Circuit construction",
  objective: "Measure natural Tor circuit build latency and failure rate.",
  description: "Triggers repeated natural circuit builds.",
  methodology: "Clients build M circuits and record CIRC events.",
  prerequisites: ["L"],
  topology: { template: "lab-min", tor_backend: "loopback", clients: 1 },
  infrastructure: { tor_backend: "loopback", resource_profile: "lightweight", auto_cleanup: true },
  adversary_profile: null,
  seed: 20202,
  repetitions: 2,
  phases: [{ name: "circuit_build_baseline", duration_s: 10, warmup_s: 1 }],
  analysis: [],
  measurements: ["circ_build_ms"],
  limitations: ["Small lab relay set limits path diversity."],
  ready: true,
  missing_prerequisites: [],
  readiness_reasons: [],
  yaml: null,
};

const SAMPLE_EXPERIMENT: ExperimentResponse = {
  id: "exp_test01",
  name: "S02 — Circuit construction",
  objective: "Measure natural Tor circuit build latency.",
  description: "Phase 12 test experiment",
  version: 2,
  catalogue_ref: "S02-circuit-construction",
  topology_id: "top_01",
  topology_revision: 1,
  adversary_profile_id: null,
  resource_profile: "lightweight",
  seed: 20202,
  repetitions: 2,
  status: "validated",
  definition: {
    name: "S02 — Circuit construction",
    objective: "Measure natural Tor circuit build latency.",
    topology_id: "top_01",
    topology_revision: 1,
    infrastructure: { tor_backend: "loopback", resource_profile: "lightweight", auto_cleanup: true },
    phases: [{ name: "baseline", duration_s: 10, warmup_s: 1, conditions: {}, traffic: [] }],
  },
  definition_sha256: "a".repeat(64),
  created_at: "2026-12-15T06:00:00Z",
  updated_at: "2026-12-15T06:05:00Z",
};

const SAMPLE_RUN: RunResponse = {
  id: "run_test01",
  experiment_id: "exp_test01",
  experiment_version: 2,
  batch_id: "rbatch_01",
  parent_run_id: null,
  repetition: 1,
  total_repetitions: 2,
  seed: 123456,
  status: "completed",
  current_phase: null,
  deployment_id: "dep_01",
  environment: { tor_version: "0.4.9.11", git_commit: "abc123", profile: "lightweight" },
  preflight: { passed: true },
  phase_windows: [{ name: "baseline", conditions_emulated: false }],
  artifacts: { capture_ids: [], torrc_hashes: {} },
  summary: { measurement_count: 10 },
  cleanup_status: "ok",
  error: null,
  scheduled_for: null,
  started_at: "2026-12-15T06:05:00Z",
  ended_at: "2026-12-15T06:05:20Z",
  created_at: "2026-12-15T06:05:00Z",
  updated_at: "2026-12-15T06:05:20Z",
};

const SAMPLE_PLAYBACK: RunPlaybackResponse = {
  run_id: "run_test01",
  experiment_id: "exp_test01",
  experiment_name: "S02 — Circuit construction",
  experiment_version: 2,
  repetition: 1,
  seed: 123456,
  status: "completed",
  origin_mono_ns: 1000,
  duration_ms: 5000,
  event_count: 2,
  measurement_count: 2,
  phase_markers: [{ name: "baseline", start_t_ms: 0, end_t_ms: 5000 }],
  keyframes: [{ seq: 1, t_ms: 0, phase: "baseline", event_type: "experiment.run_started", active_conditions: {} }],
  events: [
    { seq: 1, t_ms: 0, event_type: "experiment.run_started" },
    { seq: 2, t_ms: 2500, event_type: "experiment.phase_completed" },
  ],
  measurements: [],
  series_by_metric: {
    circ_build_ms: [
      { t_ms: 500, value: 120.5, phase: "baseline" },
      { t_ms: 2000, value: 135.2, phase: "baseline" },
    ],
  },
  topology_snapshot: null,
  as_of_seq: 10,
};

const SAMPLE_COMPARISON: RunComparisonResponse = {
  id: "cmp_test01",
  name: "S02 Rep 1 vs Rep 2",
  run_ids: ["run_test01", "run_test02"],
  experiment_ids: ["exp_test01"],
  metrics: ["circ_build_ms"],
  seed: 424242,
  mode: "inferred",
  result: {
    pairwise: [
      {
        run_a: "run_test01",
        run_b: "run_test02",
        metric: "circ_build_ms",
        mean_a: 125.0,
        mean_b: 130.5,
        delta_mean: 5.5,
        cliffs_delta: 0.12,
        cohens_d: 0.25,
        holm_adjusted_p: 0.42,
      },
    ],
  },
  created_at: "2026-12-15T06:10:00Z",
};

const SAMPLE_REPORT: ReportResponse = {
  id: "rep_test01",
  title: "S02 Circuit Construction Study",
  run_ids: ["run_test01"],
  comparison_id: "cmp_test01",
  format: "pdf",
  status: "completed",
  path: "/reports/rep_test01.pdf",
  size_bytes: 48120,
  sha256: "b".repeat(64),
  schema_version: "1.0.0",
  sections_included: [
    { number: 1, id: "title", title: "1. Title & Executive Provenance Summary", mode_group: "METADATA" },
    { number: 4, id: "topology", title: "4. Topology (Diagram & Table)", mode_group: "REAL" },
    { number: 8, id: "adversary_model", title: "8. Adversary Model & Visibility Scope", mode_group: "SIMULATED" },
    { number: 15, id: "statistical_results", title: "15. Statistical Results (CIs, Effect Sizes, n)", mode_group: "INFERRED" },
  ],
  pcap_bundle: [
    {
      capture_id: "cap_01",
      vantage: "client_uplink",
      format: "pcapng",
      size_bytes: 12000,
      sha256: "c".repeat(64),
      verified: true,
    },
  ],
  metadata: { schema_validated: true, section_count: 18 },
  error: null,
  created_at: "2026-12-15T06:15:00Z",
  completed_at: "2026-12-15T06:15:02Z",
};

describe("Phase 12 ExperimentBuilderPage and ReportsPage", () => {
  beforeEach(() => {
    useEventStore.getState().reset();
    useExperimentStore.getState().reset();
    useTopologyStore.setState({ topologies: [] });
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders ExperimentBuilderPage catalogue, instantiates a template, and loads recorded playback", async () => {
    vi.spyOn(onyxApi, "listCatalogueScenarios").mockResolvedValue({
      scenarios: [SAMPLE_SCENARIO],
      count: 1,
      as_of_seq: 10,
    });
    vi.spyOn(onyxApi, "listExperiments").mockResolvedValue({
      experiments: [SAMPLE_EXPERIMENT],
      count: 1,
      as_of_seq: 10,
    });
    vi.spyOn(onyxApi, "listExperimentVersions").mockResolvedValue({
      experiment_id: "exp_test01",
      versions: [
        {
          experiment_id: "exp_test01",
          version: 2,
          sha256: "a".repeat(64),
          change_note: "Updated seed",
          definition: SAMPLE_EXPERIMENT.definition,
          created_at: "2026-12-15T06:05:00Z",
        },
      ],
      count: 1,
      as_of_seq: 10,
    });
    vi.spyOn(onyxApi, "listRuns").mockResolvedValue({
      runs: [SAMPLE_RUN],
      count: 1,
      scheduler: {
        running_run_ids: [],
        queued_run_ids: [],
        active_count: 0,
        queued_count: 0,
        max_concurrent: 1,
        profile: "lightweight",
      },
      as_of_seq: 10,
    });
    vi.spyOn(onyxApi, "listRunComparisons").mockResolvedValue({
      comparisons: [SAMPLE_COMPARISON],
      count: 1,
      as_of_seq: 10,
    });
    const instSpy = vi
      .spyOn(onyxApi, "createExperimentFromTemplate")
      .mockResolvedValue(SAMPLE_EXPERIMENT);
    const pbSpy = vi.spyOn(onyxApi, "getRunPlayback").mockResolvedValue(SAMPLE_PLAYBACK);

    render(<ExperimentBuilderPage />);

    await waitFor(() => {
      expect(screen.getAllByText("Circuit construction").length).toBeGreaterThanOrEqual(1);
      expect(screen.getByText("S02")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /Instantiate S02 Experiment/i }));
    await waitFor(() => {
      expect(instSpy).toHaveBeenCalledWith({ scenario_ref: "S02" });
    });

    // Switch to Runs tab and open Recorded Playback
    fireEvent.click(screen.getByRole("button", { name: /Runs & Scheduler/i }));
    await waitFor(() => {
      expect(screen.getByText("run_test01")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /^Playback$/i }));
    await waitFor(() => {
      expect(pbSpy).toHaveBeenCalledWith("run_test01");
      expect(screen.getByLabelText("Playback timeline scrubber")).toBeInTheDocument();
    });
  });

  it("renders ReportsPage, triggers PDF report generation, and displays provenance sections & PCAP hashes", async () => {
    vi.spyOn(onyxApi, "listReports").mockResolvedValue({
      reports: [SAMPLE_REPORT],
      count: 1,
      as_of_seq: 12,
    });
    vi.spyOn(onyxApi, "listRuns").mockResolvedValue({
      runs: [SAMPLE_RUN],
      count: 1,
      scheduler: {
        running_run_ids: [],
        queued_run_ids: [],
        active_count: 0,
        queued_count: 0,
        max_concurrent: 1,
        profile: "lightweight",
      },
      as_of_seq: 12,
    });
    vi.spyOn(onyxApi, "listRunComparisons").mockResolvedValue({
      comparisons: [SAMPLE_COMPARISON],
      count: 1,
      as_of_seq: 12,
    });
    const createReportSpy = vi.spyOn(onyxApi, "createReport").mockResolvedValue(SAMPLE_REPORT);

    render(<ReportsPage />);

    await waitFor(() => {
      expect(screen.getByText("S02 Circuit Construction Study")).toBeInTheDocument();
      expect(screen.getByText("SCHEMA VALIDATED")).toBeInTheDocument();
      expect(screen.getByText(/cap_01/)).toBeInTheDocument();
    });

    // Select run and generate report
    fireEvent.click(screen.getByRole("button", { name: /Select All/i }));
    fireEvent.click(screen.getByRole("button", { name: /Generate PDF Report/i }));

    await waitFor(() => {
      expect(createReportSpy).toHaveBeenCalledWith(
        expect.objectContaining({ run_ids: ["run_test01"], format: "pdf" }),
        true
      );
    });
  });

  it("renders Run Comparisons plain-English summary, grouped run checkboxes by scenario/rep, and Hide Stats Columns toggle", async () => {
    const secondRun: RunResponse = {
      ...SAMPLE_RUN,
      id: "run_test02",
      repetition: 2,
    };
    const multiMetricComparison: RunComparisonResponse = {
      ...SAMPLE_COMPARISON,
      metrics: ["circ_build_ms", "goodput_bps"],
      result: {
        pairwise: [
          {
            run_a: "run_test01",
            run_b: "run_test02",
            metric: "circ_build_ms",
            mean_a: 620.0,
            mean_b: 683.0,
            delta_mean: 63.0,
            cliffs_delta: 0.14,
            cohens_d: 0.28,
            holm_adjusted_p: 0.34,
          },
          {
            run_a: "run_test01",
            run_b: "run_test02",
            metric: "goodput_bps",
            mean_a: 2500000.0,
            mean_b: 2500142.0,
            delta_mean: 142.0,
            cliffs_delta: 0.05,
            cohens_d: 0.09,
            holm_adjusted_p: 0.72,
          },
        ],
      },
    };

    vi.spyOn(onyxApi, "listCatalogueScenarios").mockResolvedValue({
      scenarios: [SAMPLE_SCENARIO],
      count: 1,
      as_of_seq: 10,
    });
    vi.spyOn(onyxApi, "listExperiments").mockResolvedValue({
      experiments: [SAMPLE_EXPERIMENT],
      count: 1,
      as_of_seq: 10,
    });
    vi.spyOn(onyxApi, "listExperimentVersions").mockResolvedValue({
      experiment_id: "exp_test01",
      versions: [],
      count: 0,
      as_of_seq: 10,
    });
    vi.spyOn(onyxApi, "listRuns").mockResolvedValue({
      runs: [secondRun, SAMPLE_RUN],
      count: 2,
      scheduler: {
        running_run_ids: [],
        queued_run_ids: [],
        active_count: 0,
        queued_count: 0,
        max_concurrent: 1,
        profile: "lightweight",
      },
      as_of_seq: 10,
    });
    vi.spyOn(onyxApi, "listRunComparisons").mockResolvedValue({
      comparisons: [multiMetricComparison],
      count: 1,
      as_of_seq: 10,
    });

    render(<ExperimentBuilderPage />);
    await waitFor(() => {
      expect(screen.getByRole("button", { name: /Run Comparisons/i })).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /Run Comparisons/i }));

    await waitFor(() => {
      expect(screen.getByTestId("comparison-plain-summary")).toHaveTextContent(
        "Run A vs B: circuit build +63ms, goodput +142 bps; NS = no significant shift"
      );
      const groupEl = screen.getByTestId("comparison-group-exp_test01");
      expect(groupEl).toHaveTextContent("S02 — Circuit construction");
      expect(groupEl).toHaveTextContent("Rep 1/2");
      expect(groupEl).toHaveTextContent("Rep 2/2");
      expect(screen.getByText("Cliff's d")).toBeInTheDocument();
      expect(screen.getByText("Cohen's d")).toBeInTheDocument();
      expect(screen.getByText("Holm Adj. p")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByTestId("toggle-hide-stats-columns"));
    await waitFor(() => {
      expect(screen.queryByText("Cliff's d")).not.toBeInTheDocument();
      expect(screen.queryByText("Cohen's d")).not.toBeInTheDocument();
      expect(screen.queryByText("Holm Adj. p")).not.toBeInTheDocument();
      expect(screen.getByText("Delta Mean")).toBeInTheDocument();
      expect(screen.getByText("Verdict")).toBeInTheDocument();
    });
  });
});
