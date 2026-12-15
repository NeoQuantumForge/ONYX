import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { TrafficResearchPage } from "../pages/TrafficResearchPage";
import { onyxApi } from "../services/api";
import { useEventStore } from "../stores/eventStore";
import { useSystemStore } from "../stores/systemStore";
import { useTorStore } from "../stores/torStore";
import { useUiStore } from "../stores/uiStore";
import type {
  AnalysisDatasetsResponse,
  AnalysisJobResponse,
  AnalysisReproduceResponse,
  AnalysisResultResponse,
} from "../types/api";

const DATASETS_FIXTURE: AnalysisDatasetsResponse = {
  datasets: [
    {
      attack_id: "atk_s20_01",
      scenario_id: "S20",
      name: "Website Fingerprinting Dataset",
      deployment_id: "dep_01",
      adversary_profile_id: "adv_passive_observer",
      manifest_path: "/data/datasets/s20_atk_s20_01.json",
      manifest_sha256: "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
      manifest_exists: true,
      captures_count: 1,
      sessions_count: 18,
      successful_sessions: 18,
      total_packets: 940,
      created_at: "2026-12-15T06:00:00Z",
    },
  ],
  captures: [
    {
      capture_id: "cap_01",
      deployment_id: "dep_01",
      node_id: "node_client_1",
      node_name: "client-01",
      vantage: "client_uplink",
      source: "live",
      packets: 420,
      wire_bytes: 310000,
      sha256: "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
      has_parquet: true,
      created_at: "2026-12-15T06:00:00Z",
    },
  ],
  datasets_count: 1,
  captures_count: 1,
  as_of_seq: 10,
};

const WF_RESULT: AnalysisResultResponse = {
  id: "ares_wf_01",
  job_id: "ajob_wf_01",
  kind: "fingerprinting",
  mode: "inferred",
  inputs: [
    {
      kind: "dataset_manifest",
      ref_id: "atk_s20_01",
      label: "S20 dataset (atk_s20_01)",
      sha256: "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
    },
  ],
  input_manifest_sha256: "cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc",
  params: { dataset_attack_id: "atk_s20_01", feature_set: "combined", model_kind: "random_forest" },
  seed: 42,
  environment: { python: "3.12.16", numpy: "2.5.5", scipy: "1.18.1", scikit_learn: "1.10.0" },
  result: {
    mode: "inferred",
    world: "closed_world",
    model_kind: "random_forest",
    feature_set: "combined",
    dataset_summary: {
      total_sessions: 18,
      train_sessions: 12,
      test_sessions: 6,
      num_classes: 3,
      train_split_sha256: "1111111111111111111111111111111111111111111111111111111111111111",
      test_split_sha256: "2222222222222222222222222222222222222222222222222222222222222222",
    },
    leakage_check: {
      passed: true,
      split_unit: "visit_session",
      overlapping_sessions: 0,
      scaler_fit_scope: "train_only",
      scaler_samples_seen: 12,
      train_samples: 12,
      test_evaluated_once: true,
    },
    cross_validation: { folds: 3, mean_accuracy: 0.9167 },
    metrics: {
      accuracy: 0.8333,
      macro_f1: 0.8333,
      macro_fpr: 0.0833,
      chance_baseline: 0.3333,
      labels: ["site_1", "site_2", "site_3"],
      confusion_matrix: [
        [2, 0, 0],
        [0, 2, 0],
        [1, 0, 1],
      ],
      per_class: [
        { label: "site_1", precision: 0.67, recall: 1.0, f1: 0.8, fpr: 0.25, support: 2 },
        { label: "site_2", precision: 1.0, recall: 1.0, f1: 1.0, fpr: 0.0, support: 2 },
        { label: "site_3", precision: 1.0, recall: 0.5, f1: 0.67, fpr: 0.0, support: 2 },
      ],
    },
    baselines: {
      chance_accuracy: 0.3333,
      majority_class: { label: "site_1", accuracy: 0.3333, macro_f1: 0.1667 },
      simple_total_bytes_centroid: { accuracy: 0.6667, macro_f1: 0.6667, macro_fpr: 0.1667 },
    },
    feature_importance: {
      method: "permutation_importance_test_set",
      caveat: "Descriptive only; NOT causal.",
      top_features: [{ feature: "bytes_total", importance_mean: 0.25, importance_std: 0.04 }],
    },
  },
  limitations: [
    "Laboratory dataset uses synthetic pages and overstates real-world website fingerprinting feasibility.",
  ],
  created_at: "2026-12-15T06:01:00Z",
};

describe("Phase 11 TrafficResearchPage", () => {
  beforeEach(() => {
    useEventStore.getState().reset();
    useSystemStore.getState().reset();
    useTorStore.getState().reset();
    useUiStore.getState().reset();
    useSystemStore.setState({
      auth: {
        authenticated: true,
        actor: "local-operator",
        csrf_token: "csrf_test",
        token_file_hint: "~/.local/state/onyx/runtime/api-token",
      },
    });

    vi.spyOn(onyxApi, "listResearchDatasets").mockResolvedValue(DATASETS_FIXTURE);
    vi.spyOn(onyxApi, "listAdversaryProfiles").mockResolvedValue({
      profiles: [],
      count: 0,
      as_of_seq: 10,
    });
    vi.spyOn(onyxApi, "listAnalysisJobs").mockResolvedValue({
      jobs: [],
      count: 0,
      as_of_seq: 10,
    });
    vi.spyOn(onyxApi, "listAnalysisResults").mockResolvedValue({
      results: [WF_RESULT],
      count: 1,
      as_of_seq: 10,
    });
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders Website Fingerprinting zero-leakage proof, chance baseline, and reproduces from ledger", async () => {
    const reproRes: AnalysisReproduceResponse = {
      original_result_id: "ares_wf_01",
      reproduced_job_id: "ajob_wf_02",
      reproduced_result_id: "ares_wf_02",
      input_manifest_match: true,
      result_exact_match: true,
      original_input_manifest_sha256: WF_RESULT.input_manifest_sha256,
      reproduced_input_manifest_sha256: WF_RESULT.input_manifest_sha256,
      original_result_sha256: "dddd",
      reproduced_result_sha256: "dddd",
      reproduced_result: { ...WF_RESULT, id: "ares_wf_02", job_id: "ajob_wf_02" },
      as_of_seq: 12,
    };
    const reproSpy = vi.spyOn(onyxApi, "reproduceAnalysisResult").mockResolvedValue(reproRes);

    render(<TrafficResearchPage />);
    await waitFor(() => {
      expect(screen.getByText("Traffic Research Engine")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /2\. Website Fingerprinting/i }));
    await waitFor(() => {
      expect(screen.getByText("ZERO LEAKAGE VERIFIED")).toBeInTheDocument();
      expect(screen.getByText("Chance Baseline")).toBeInTheDocument();
      expect(screen.getByText("Bytes-Centroid Baseline")).toBeInTheDocument();
      expect(screen.getByText("33.3%")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /5\. Reproducibility Ledger/i }));
    await waitFor(() => {
      expect(screen.getByText("ares_wf_01")).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole("button", { name: /^Reproduce$/i }));
    await waitFor(() => {
      expect(reproSpy).toHaveBeenCalledWith("ares_wf_01");
      expect(screen.getByText("EXACT REPRODUCTION VERIFIED")).toBeInTheDocument();
    });
  });

  it("submits synthetic known-lag correlation job via API", async () => {
    const corrJob: AnalysisJobResponse = {
      id: "ajob_corr_01",
      kind: "correlation",
      status: "completed",
      inputs: [],
      input_manifest_sha256: "eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee",
      params: { synthetic_benchmark: true },
      seed: 42,
      result_id: "ares_corr_01",
      created_at: "2026-12-15T06:02:00Z",
    };
    const corrRes: AnalysisResultResponse = {
      id: "ares_corr_01",
      job_id: "ajob_corr_01",
      kind: "correlation",
      mode: "inferred",
      inputs: [{ kind: "synthetic_benchmark", ref_id: "synth_42", label: "Synthetic", sha256: "ffff" }],
      input_manifest_sha256: corrJob.input_manifest_sha256,
      params: { synthetic_benchmark: true },
      seed: 42,
      environment: { python: "3.12.16", numpy: "2.5.5", scipy: "1.18.1", scikit_learn: "1.10.0" },
      result: {
        mode: "inferred",
        input_source: "synthetic_validation",
        bin_ms: 100,
        lag_window_ms: 2000,
        evaluation: {
          has_ground_truth: true,
          top1_accuracy: 1.0,
          chance_top1_baseline: 0.2,
          roc_auc: 1.0,
          pr_auc: 1.0,
          mean_true_pair_lag_ms: 300.0,
          mean_true_pair_xcorr_r: 0.94,
          concurrent_flows_assumed: 5,
          base_rate_adjusted_precision: 1.0,
          base_rate_precisions: [{ base_rate: 0.2, precision: 1.0 }],
          roc_curve: [
            { fpr: 0, tpr: 0 },
            { fpr: 0, tpr: 1 },
            { fpr: 1, tpr: 1 },
          ],
        },
        representative_xcorr: {
          lags_ms: [-100, 0, 300],
          values: [0.1, 0.2, 0.94],
        },
        pair_details: [],
      },
      limitations: ["Synthetic benchmark series for known-lag validation."],
      created_at: "2026-12-15T06:02:01Z",
    };
    const submitSpy = vi.spyOn(onyxApi, "submitAnalysisJob").mockResolvedValue(corrJob);
    vi.spyOn(onyxApi, "getAnalysisResult").mockResolvedValue(corrRes);

    render(<TrafficResearchPage />);
    await waitFor(() => {
      expect(screen.getByRole("button", { name: /Run Correlation Analysis/i })).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole("button", { name: /Run Correlation Analysis/i }));
    await waitFor(() => {
      expect(submitSpy).toHaveBeenCalledWith(
        expect.objectContaining({
          kind: "correlation",
          params: expect.objectContaining({ synthetic_benchmark: true }),
        }),
        true
      );
    });
  });
});
