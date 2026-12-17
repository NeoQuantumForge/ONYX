import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { ProvenanceBadge } from "../components/ProvenanceBadge";
import { DataTable, MetricTile, Panel, StatusBadge, type Column, type StatusVariant } from "../components/ui";
import { useOperatorAuth } from "../hooks/useOperatorAuth";
import { onyxApi } from "../services/api";
import { useEventStore } from "../stores/eventStore";
import { useTorStore } from "../stores/torStore";
import { useUiStore } from "../stores/uiStore";
import type {
  AdversaryProfileResponse,
  AnalysisCaptureOption,
  AnalysisDatasetItem,
  AnalysisJobResponse,
  AnalysisReproduceResponse,
  AnalysisResultResponse,
} from "../types/api";

type ResearchTab = "correlation" | "fingerprinting" | "anomaly" | "comparison" | "ledger";

function statusVariant(status: string): StatusVariant {
  if (status === "completed") return "ok";
  if (status === "running" || status === "queued") return "info";
  if (status === "failed") return "failed";
  return "stopped";
}

function fmtNum(val: unknown, digits = 3): string {
  if (typeof val !== "number" || !Number.isFinite(val)) return "—";
  return val.toFixed(digits);
}

function fmtPct(val: unknown, digits = 1): string {
  if (typeof val !== "number" || !Number.isFinite(val)) return "—";
  return `${(val * 100).toFixed(digits)}%`;
}

function fmtCi(ci: unknown, digits = 3): string {
  if (!Array.isArray(ci) || ci.length !== 2) return "—";
  const lo = ci[0];
  const hi = ci[1];
  if (typeof lo !== "number" || typeof hi !== "number") return "—";
  return `[${lo.toFixed(digits)}, ${hi.toFixed(digits)}]`;
}

function shortHash(hash: string | null | undefined): string {
  if (!hash) return "—";
  return hash.length > 16 ? `${hash.slice(0, 12)}…${hash.slice(-4)}` : hash;
}

function asRec(val: unknown): Record<string, unknown> {
  return val && typeof val === "object" && !Array.isArray(val)
    ? (val as Record<string, unknown>)
    : {};
}

function asList(val: unknown): Record<string, unknown>[] {
  return Array.isArray(val) ? (val as Record<string, unknown>[]) : [];
}

const DARK_RESEARCH_TOOLTIP = {
  backgroundColor: "#0b1120",
  borderColor: "#334155",
  borderRadius: "6px",
  color: "#e2e8f0",
  fontSize: "11px",
  fontFamily: "monospace",
};

export function TrafficResearchPage() {
  const { isAuthenticated, ensureAuthorized: ensureAuth } = useOperatorAuth();
  const navigateWithContext = useUiStore((s) => s.navigateWithContext);
  const activeDeployment = useTorStore((s) => s.activeDeployment);
  const events = useEventStore((s) => s.events);

  const lastResearchSeq = useMemo(() => {
    for (let i = events.length - 1; i >= 0; i -= 1) {
      const et = events[i].event_type;
      if (et.startsWith("research.") || et === "defence.anomaly_detected") {
        return events[i].seq;
      }
    }
    return 0;
  }, [events]);

  const loadInFlightRef = useRef(false);

  const [tab, setTab] = useState<ResearchTab>("correlation");
  const [datasets, setDatasets] = useState<AnalysisDatasetItem[]>([]);
  const [captures, setCaptures] = useState<AnalysisCaptureOption[]>([]);
  const [profiles, setProfiles] = useState<AdversaryProfileResponse[]>([]);
  const [jobs, setJobs] = useState<AnalysisJobResponse[]>([]);
  const [results, setResults] = useState<AnalysisResultResponse[]>([]);
  const [selectedResultId, setSelectedResultId] = useState<string>("");
  const [reproReport, setReproReport] = useState<AnalysisReproduceResponse | null>(null);

  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Tab 1: Correlation (S17)
  const [corrSource, setCorrSource] = useState<"dataset" | "captures" | "synthetic">("synthetic");
  const [corrDatasetId, setCorrDatasetId] = useState("");
  const [corrEntryCapId, setCorrEntryCapId] = useState("");
  const [corrExitCapId, setCorrExitCapId] = useState("");
  const [corrProfileId, setCorrProfileId] = useState("");
  const [corrBinMs, setCorrBinMs] = useState("100");
  const [corrLagWindowMs, setCorrLagWindowMs] = useState("2000");
  const [corrSeed, setCorrSeed] = useState("42");
  const [corrIncludeDtw, setCorrIncludeDtw] = useState(false);
  const [corrSynthFlows, setCorrSynthFlows] = useState("5");
  const [corrSynthLagMs, setCorrSynthLagMs] = useState("300");
  const [corrSynthNoise, setCorrSynthNoise] = useState("0.2");

  // Tab 2: Website Fingerprinting (S20)
  const [wfDatasetId, setWfDatasetId] = useState("");
  const [wfProfileId, setWfProfileId] = useState("");
  const [wfFeatureSet, setWfFeatureSet] = useState<"combined" | "kfp" | "cumul">("combined");
  const [wfModelKind, setWfModelKind] = useState<"random_forest" | "knn">("random_forest");
  const [wfTestSize, setWfTestSize] = useState("0.3");
  const [wfCvFolds, setWfCvFolds] = useState("3");
  const [wfSeed, setWfSeed] = useState("42");
  const [wfUnmonitored, setWfUnmonitored] = useState("");

  // Tab 3: Anomaly Detection (S28)
  const [anomSource, setAnomSource] = useState<"deployment" | "synthetic">("synthetic");
  const [anomNodeId, setAnomNodeId] = useState("");
  const [anomWindowS, setAnomWindowS] = useState("5");
  const [anomZThresh, setAnomZThresh] = useState("3.0");
  const [anomRollingWin, setAnomRollingWin] = useState("5");
  const [anomEwmaAlpha, setAnomEwmaAlpha] = useState("0.3");
  const [anomEwmaL, setAnomEwmaL] = useState("3.0");
  const [anomEnableIf, setAnomEnableIf] = useState(true);
  const [anomSeed, setAnomSeed] = useState("42");

  // Tab 4: Statistics & Capture Comparisons (S18/S19/S25-S27)
  const [cmpMode, setCmpMode] = useState<"captures" | "series">("captures");
  const [cmpCapA, setCmpCapA] = useState("");
  const [cmpCapB, setCmpCapB] = useState("");
  const [cmpProfileId, setCmpProfileId] = useState("");
  const [cmpAlpha, setCmpAlpha] = useState("0.05");
  const [cmpSeed, setCmpSeed] = useState("42");
  const [statSeriesCsv, setStatSeriesCsv] = useState("");
  const [statCaptureId, setStatCaptureId] = useState("");
  const [statCaptureField, setStatCaptureField] = useState("ip_len_bytes");

  const s17Datasets = useMemo(
    () => datasets.filter((d) => d.scenario_id === "S17" && d.manifest_exists),
    [datasets]
  );
  const s20Datasets = useMemo(
    () => datasets.filter((d) => d.scenario_id === "S20" && d.manifest_exists),
    [datasets]
  );

  const loadAll = useCallback(async () => {
    if (loadInFlightRef.current) return;
    loadInFlightRef.current = true;
    try {
      const [dsRes, profRes, jobRes, resList] = await Promise.all([
        onyxApi.listResearchDatasets(),
        onyxApi.listAdversaryProfiles(),
        onyxApi.listAnalysisJobs({ limit: 50 }),
        onyxApi.listAnalysisResults({ limit: 50 }),
      ]);
      setDatasets(dsRes.datasets);
      setCaptures(dsRes.captures);
      setProfiles(profRes.profiles);
      setJobs(jobRes.jobs);
      setResults(resList.results);
      if (resList.results.length > 0) {
        setSelectedResultId((prev) => prev || resList.results[0].id);
      }
      const firstS17 = dsRes.datasets.find((d) => d.scenario_id === "S17" && d.manifest_exists);
      if (firstS17) {
        setCorrDatasetId((prev) => prev || firstS17.attack_id);
        setCorrSource((prev) => (prev === "synthetic" ? "dataset" : prev));
      }
      const firstS20 = dsRes.datasets.find((d) => d.scenario_id === "S20" && d.manifest_exists);
      if (firstS20) {
        setWfDatasetId((prev) => prev || firstS20.attack_id);
      }
      if (dsRes.captures.length > 0) {
        setCorrEntryCapId((prev) => prev || dsRes.captures[0].capture_id);
        setCmpCapA((prev) => prev || dsRes.captures[0].capture_id);
        setStatCaptureId((prev) => prev || dsRes.captures[0].capture_id);
      }
      if (dsRes.captures.length > 1) {
        setCorrExitCapId((prev) => prev || dsRes.captures[1].capture_id);
        setCmpCapB((prev) => prev || dsRes.captures[1].capture_id);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      loadInFlightRef.current = false;
    }
  }, []);

  useEffect(() => {
    let active = true;
    const delayMs = lastResearchSeq > 0 ? 400 : 0;
    const timer = window.setTimeout(() => {
      if (active) {
        void loadAll();
      }
    }, delayMs);
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [loadAll, lastResearchSeq]);

  const runAndLoadJob = async (
    kind: "statistics" | "correlation" | "fingerprinting" | "anomaly" | "comparison",
    params: Record<string, unknown>,
    seedVal: number,
    adversaryProfileId?: string
  ) => {
    if (!ensureAuth()) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    setReproReport(null);
    try {
      const job = await onyxApi.submitAnalysisJob(
        {
          kind,
          params,
          seed: seedVal,
          deployment_id: activeDeployment?.id ?? null,
          adversary_profile_id: adversaryProfileId || null,
        },
        true
      );
      if (job.status === "failed") {
        setError(job.error ?? `Analysis job ${job.id} failed.`);
      } else if (job.result_id) {
        const resObj = await onyxApi.getAnalysisResult(job.result_id);
        setSelectedResultId(resObj.id);
        setNotice(
          `Completed ${kind} analysis (${resObj.id}) — input manifest ${shortHash(resObj.input_manifest_sha256)}.`
        );
      }
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const handleRunCorrelation = async () => {
    const methods = corrIncludeDtw
      ? ["pearson", "spearman", "xcorr", "dtw"]
      : ["pearson", "spearman", "xcorr"];
    const baseParams: Record<string, unknown> = {
      bin_ms: Number(corrBinMs) || 100,
      lag_window_ms: Number(corrLagWindowMs) || 2000,
      methods,
    };
    if (corrSource === "dataset") {
      if (!corrDatasetId) {
        setError("Select a Phase 9 S17 dataset manifest (or switch to Captures / Synthetic Benchmark).");
        return;
      }
      baseParams.dataset_attack_id = corrDatasetId;
    } else if (corrSource === "captures") {
      if (!corrEntryCapId || !corrExitCapId) {
        setError("Select both an entry capture and an exit capture.");
        return;
      }
      baseParams.entry_capture_id = corrEntryCapId;
      baseParams.exit_capture_id = corrExitCapId;
    } else {
      baseParams.synthetic_benchmark = true;
      baseParams.num_flows = Number(corrSynthFlows) || 5;
      baseParams.true_lag_ms = Number(corrSynthLagMs) || 300;
      baseParams.noise_std = Number(corrSynthNoise) || 0.2;
    }
    await runAndLoadJob("correlation", baseParams, Number(corrSeed) || 42, corrProfileId || undefined);
  };

  const handleRunFingerprinting = async () => {
    if (!wfDatasetId) {
      setError("Select a collected S20 Website Fingerprinting dataset manifest first (from Attack Laboratory).");
      return;
    }
    const unmon = wfUnmonitored
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
    const params: Record<string, unknown> = {
      dataset_attack_id: wfDatasetId,
      feature_set: wfFeatureSet,
      model_kind: wfModelKind,
      test_size: Number(wfTestSize) || 0.3,
      cv_folds: Number(wfCvFolds) || 3,
      unmonitored_site_ids: unmon.length > 0 ? unmon : undefined,
    };
    await runAndLoadJob("fingerprinting", params, Number(wfSeed) || 42, wfProfileId || undefined);
  };

  const handleRunAnomaly = async () => {
    const params: Record<string, unknown> = {
      window_s: Number(anomWindowS) || 5,
      z_threshold: Number(anomZThresh) || 3.0,
      rolling_window: Number(anomRollingWin) || 5,
      ewma_alpha: Number(anomEwmaAlpha) || 0.3,
      ewma_sigma_L: Number(anomEwmaL) || 3.0,
      enable_isolation_forest: anomEnableIf,
    };
    if (anomSource === "synthetic") {
      params.synthetic_benchmark = true;
    } else {
      if (anomNodeId) params.node_id = anomNodeId;
    }
    await runAndLoadJob("anomaly", params, Number(anomSeed) || 42);
  };

  const handleRunComparisonOrStats = async () => {
    if (cmpMode === "captures") {
      if (!cmpCapA || !cmpCapB) {
        setError("Select two captures to compare their IP/TCP/TLS/IAT/burst distributions.");
        return;
      }
      await runAndLoadJob(
        "comparison",
        {
          capture_a_id: cmpCapA,
          capture_b_id: cmpCapB,
          alpha: Number(cmpAlpha) || 0.05,
        },
        Number(cmpSeed) || 42,
        cmpProfileId || undefined
      );
    } else {
      const params: Record<string, unknown> = {};
      if (statSeriesCsv.trim()) {
        const parsed = statSeriesCsv
          .split(/[\s,]+/)
          .map((tok) => Number(tok.trim()))
          .filter((n) => Number.isFinite(n));
        if (parsed.length < 3) {
          setError("Provide at least 3 comma-separated numbers, or select a capture.");
          return;
        }
        params.values = parsed;
      } else if (statCaptureId) {
        params.capture_id = statCaptureId;
        params.capture_field = statCaptureField;
      } else {
        setError("Enter comma-separated numeric values or select a capture.");
        return;
      }
      await runAndLoadJob("statistics", params, Number(cmpSeed) || 42, cmpProfileId || undefined);
    }
  };

  const handleReproduce = async (resultId: string) => {
    if (!ensureAuth()) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const rep = await onyxApi.reproduceAnalysisResult(resultId);
      setReproReport(rep);
      setSelectedResultId(rep.reproduced_result_id);
      setNotice(
        `Reproduction complete: input_manifest_match=${String(rep.input_manifest_match)}, ` +
          `result_exact_match=${String(rep.result_exact_match)}.`
      );
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const latestByKind = useMemo(() => {
    const map: Record<string, AnalysisResultResponse | undefined> = {};
    for (const r of results) {
      if (!map[r.kind]) map[r.kind] = r;
    }
    return map;
  }, [results]);

  const activeResult = useMemo(() => {
    const selected = results.find((r) => r.id === selectedResultId);
    if (tab === "ledger") return selected ?? results[0] ?? null;
    if (tab === "comparison") {
      if (selected && (selected.kind === "comparison" || selected.kind === "statistics")) {
        return selected;
      }
      return latestByKind.comparison ?? latestByKind.statistics ?? null;
    }
    if (selected && selected.kind === tab) return selected;
    return latestByKind[tab] ?? null;
  }, [results, selectedResultId, tab, latestByKind]);

  // Derived charting arrays
  const xcorrChartData = useMemo(() => {
    if (!activeResult || activeResult.kind !== "correlation") return [];
    const rep = asRec(asRec(activeResult.result).representative_xcorr);
    const lags = Array.isArray(rep.lags_ms) ? (rep.lags_ms as number[]) : [];
    const vals = Array.isArray(rep.values) ? (rep.values as number[]) : [];
    return lags.map((lagMs, idx) => ({
      lag_ms: lagMs,
      xcorr: vals[idx] ?? 0,
    }));
  }, [activeResult]);

  const rocChartData = useMemo(() => {
    if (!activeResult || activeResult.kind !== "correlation") return [];
    const ev = asRec(asRec(activeResult.result).evaluation);
    return asList(ev.roc_curve).map((pt) => ({
      fpr: Number(pt.fpr ?? 0),
      tpr: Number(pt.tpr ?? 0),
    }));
  }, [activeResult]);

  const wfImportanceData = useMemo(() => {
    if (!activeResult || activeResult.kind !== "fingerprinting") return [];
    const fi = asRec(asRec(activeResult.result).feature_importance);
    return asList(fi.top_features).map((f) => ({
      feature: String(f.feature ?? ""),
      importance: Number(f.importance_mean ?? 0),
    }));
  }, [activeResult]);

  const anomTimelineData = useMemo(() => {
    if (!activeResult || activeResult.kind !== "anomaly") return [];
    return asList(asRec(activeResult.result).timeline).map((row) => ({
      window: Number(row.window_index ?? 0),
      ts_s: Number(row.ts_s ?? 0),
      z_score: Number(row.z_score ?? 0),
      ewma_score: Number(row.ewma_score ?? 0),
      is_attack: row.is_attack ? 1 : 0,
    }));
  }, [activeResult]);

  const cmpChartData = useMemo(() => {
    if (!activeResult || activeResult.kind !== "comparison") return [];
    const rows = asList(asRec(activeResult.result).metrics);
    return rows.map((r) => ({
      metric: String(r.metric ?? ""),
      group_a: Number(asRec(r.group_a).mean ?? 0),
      group_b: Number(asRec(r.group_b).mean ?? 0),
    }));
  }, [activeResult]);

  const completedJobsCount = useMemo(
    () => jobs.filter((j) => j.status === "completed").length,
    [jobs]
  );

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-lg font-semibold text-onyx-text">Traffic Research Engine</h1>
            <ProvenanceBadge mode="inferred" />
            <StatusBadge
              label={isAuthenticated ? "OPERATOR AUTHENTICATED" : "READ-ONLY"}
              variant={isAuthenticated ? "ok" : "warning"}
            />
          </div>
          <p className="text-xs text-onyx-muted mt-0.5">
            Phase 11 statistical analysis, S17 traffic correlation, S20 website fingerprinting (strict
            session-split), S28 anomaly detection, and SHA-256 input-traceable reproducibility.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => void loadAll()}
            className="rounded border border-onyx-border bg-onyx-surface px-3 py-1.5 text-xs text-onyx-text hover:border-onyx-cyan"
          >
            Refresh Ledger
          </button>
        </div>
      </div>

      {/* KPI Summary Tiles */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        <MetricTile
          label="Analysis Results"
          value={String(results.length)}
          subtitle={`${completedJobsCount} completed jobs`}
          mode="inferred"
          source="api:/analysis/results"
        />
        <MetricTile
          label="S17–S20 Datasets"
          value={String(datasets.length)}
          subtitle={`${s17Datasets.length} S17 · ${s20Datasets.length} S20`}
          mode="real"
          source="api:/analysis/datasets"
        />
        <MetricTile
          label="Stored Captures"
          value={String(captures.length)}
          subtitle="PCAPNG / Parquet ready"
          mode="real"
          source="api:/analysis/datasets"
        />
        <MetricTile
          label="Adversary Profiles"
          value={String(profiles.length)}
          subtitle="VisibilityContext guard"
          mode="simulated"
          source="api:/adversary-profiles"
        />
      </div>

      {error && (
        <div className="rounded border border-onyx-danger/60 bg-onyx-danger/10 px-3 py-2 text-xs text-onyx-danger">
          {error}
        </div>
      )}
      {notice && (
        <div className="rounded border border-onyx-cyan/50 bg-onyx-cyan/10 px-3 py-2 text-xs text-onyx-cyan">
          {notice}
        </div>
      )}

      {/* Pre-Loaded Dataset & Manifest Explorer (S17 / S20 / S28) */}
      <Panel
        title="Pre-Loaded Research Datasets & PCAPNG Manifests (S17 / S20 / S28)"
        subtitle="Click any dataset row to run immediate cross-correlation, website fingerprinting, or anomaly analysis."
        mode="real"
        source="api:/analysis/datasets"
        actions={
          <div className="flex flex-wrap gap-1.5">
            {s17Datasets[0] && (
              <button
                type="button"
                disabled={busy}
                data-testid="quick-run-s17-btn"
                onClick={() => {
                  setTab("correlation");
                  setCorrSource("dataset");
                  setCorrDatasetId(s17Datasets[0].attack_id);
                  void runAndLoadJob(
                    "correlation",
                    { dataset_attack_id: s17Datasets[0].attack_id, bin_ms: 100, lag_window_ms: 500 },
                    42
                  );
                }}
                className="rounded border border-cyan-500/70 bg-cyan-950/60 px-2 py-1 font-mono text-[10px] font-semibold text-cyan-200 hover:bg-cyan-900/70 disabled:opacity-50"
              >
                Run S17 Correlation
              </button>
            )}
            {s20Datasets[0] && (
              <button
                type="button"
                disabled={busy}
                data-testid="quick-run-s20-btn"
                onClick={() => {
                  setTab("fingerprinting");
                  setWfDatasetId(s20Datasets[0].attack_id);
                  void runAndLoadJob(
                    "fingerprinting",
                    { dataset_attack_id: s20Datasets[0].attack_id },
                    42
                  );
                }}
                className="rounded border border-indigo-500/70 bg-indigo-950/60 px-2 py-1 font-mono text-[10px] font-semibold text-indigo-200 hover:bg-indigo-900/70 disabled:opacity-50"
              >
                Run S20 Fingerprinting
              </button>
            )}
            <button
              type="button"
              disabled={busy}
              data-testid="quick-run-s28-btn"
              onClick={() => {
                setTab("anomaly");
                void runAndLoadJob(
                  "anomaly",
                  { synthetic_benchmark: true, baseline_windows: 24, anomalous_windows: 8 },
                  42
                );
              }}
              className="rounded border border-emerald-500/70 bg-emerald-950/60 px-2 py-1 font-mono text-[10px] font-semibold text-emerald-200 hover:bg-emerald-900/70 disabled:opacity-50"
            >
              Run S28 Anomaly
            </button>
            <button
              type="button"
              onClick={() => navigateWithContext("packet-intelligence")}
              className="rounded border border-slate-700 bg-onyx-bg px-2 py-1 font-mono text-[10px] text-slate-300 hover:border-cyan-500"
            >
              Inspect Captures →
            </button>
          </div>
        }
      >
        <DataTable
          rows={datasets}
          rowKey={(r) => r.attack_id}
          maxHeightClass="max-h-48"
          searchPlaceholder="Filter S17/S20 manifests…"
          searchFilter={(r, q) =>
            `${r.scenario_id} ${r.name} ${r.attack_id}`.toLowerCase().includes(q)
          }
          columns={
            [
              {
                key: "scenario_id",
                header: "Scenario",
                sortValue: (r) => r.scenario_id,
                render: (r) => <span className="font-mono font-semibold text-cyan-300">{r.scenario_id}</span>,
              },
              {
                key: "name",
                header: "Dataset Manifest",
                sortValue: (r) => r.name,
                render: (r) => (
                  <div>
                    <div className="font-medium text-slate-100">{r.name}</div>
                    <div className="font-mono text-[10px] text-slate-400">
                      sha256: {shortHash(r.manifest_sha256)}
                    </div>
                  </div>
                ),
              },
              {
                key: "captures_count",
                header: "Captures / Sessions",
                align: "right",
                sortValue: (r) => r.sessions_count,
                render: (r) => (
                  <span className="font-mono">
                    {r.captures_count} cap · {r.sessions_count} sess
                  </span>
                ),
              },
              {
                key: "total_packets",
                header: "Packets",
                align: "right",
                sortValue: (r) => r.total_packets,
                render: (r) => <span className="font-mono text-emerald-300">{r.total_packets.toLocaleString()}</span>,
              },
              {
                key: "manifest_exists",
                header: "Manifest",
                sortValue: (r) => (r.manifest_exists ? 1 : 0),
                render: (r) => (
                  <StatusBadge
                    variant={r.manifest_exists ? "ok" : "failed"}
                    label={r.manifest_exists ? "READY" : "MISSING"}
                  />
                ),
              },
            ] as Column<AnalysisDatasetItem>[]
          }
        />
      </Panel>

      {/* Tabs */}
      <div className="flex flex-wrap gap-2 border-b border-onyx-border pb-2">
        {(
          [
            ["correlation", "1. Correlation Suite (S17)"],
            ["fingerprinting", "2. Website Fingerprinting (S20)"],
            ["anomaly", "3. Anomaly Detection (S28)"],
            ["comparison", "4. Statistics & Comparisons"],
            ["ledger", "5. Reproducibility Ledger"],
          ] as [ResearchTab, string][]
        ).map(([id, label]) => (
          <button
            key={id}
            type="button"
            onClick={() => setTab(id)}
            className={`rounded px-3 py-1.5 text-xs font-medium transition ${
              tab === id
                ? "bg-onyx-cyan/20 text-onyx-cyan border border-onyx-cyan/60"
                : "bg-onyx-surface text-onyx-muted border border-onyx-border hover:text-onyx-text"
            }`}
          >
            {label}
          </button>
        ))}
      </div>

      {/* TAB 1: CORRELATION SUITE (S17) */}
      {tab === "correlation" && (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
          <Panel
            title="S17 Traffic Correlation Parameters"
            subtitle="Pearson + Fisher-z/block-bootstrap CI, Spearman, Normalized Cross-Correlation & Base-Rate Precision"
            actions={<ProvenanceBadge mode="inferred" />}
          >
            <div className="space-y-3 text-xs">
              <div>
                <label className="block text-onyx-muted mb-1">Input Source</label>
                <select
                  aria-label="Correlation Input Source"
                  value={corrSource}
                  onChange={(e) =>
                    setCorrSource(e.target.value as "dataset" | "captures" | "synthetic")
                  }
                  className="w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1.5 text-onyx-text"
                >
                  <option value="synthetic">Synthetic Known-Lag Benchmark (Validation)</option>
                  <option value="dataset">Collected S17 Dataset Manifest ({s17Datasets.length})</option>
                  <option value="captures">Entry + Exit Stored Captures ({captures.length})</option>
                </select>
              </div>

              {corrSource === "dataset" && (
                <div>
                  <label className="block text-onyx-muted mb-1">S17 Dataset Manifest</label>
                  <select
                    aria-label="S17 Dataset Manifest"
                    value={corrDatasetId}
                    onChange={(e) => setCorrDatasetId(e.target.value)}
                    className="w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1.5 text-onyx-text"
                  >
                    <option value="">— select S17 dataset —</option>
                    {s17Datasets.map((d) => (
                      <option key={d.attack_id} value={d.attack_id}>
                        {d.attack_id} ({d.captures_count} caps, {d.total_packets} pkts)
                      </option>
                    ))}
                  </select>
                </div>
              )}

              {corrSource === "captures" && (
                <div className="grid grid-cols-2 gap-2">
                  <div>
                    <label className="block text-onyx-muted mb-1">Entry Capture</label>
                    <select
                      aria-label="Entry Capture"
                      value={corrEntryCapId}
                      onChange={(e) => setCorrEntryCapId(e.target.value)}
                      className="w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1.5 text-onyx-text"
                    >
                      <option value="">— select —</option>
                      {captures.map((c) => (
                        <option key={c.capture_id} value={c.capture_id}>
                          {c.node_name ?? c.capture_id} ({c.vantage})
                        </option>
                      ))}
                    </select>
                  </div>
                  <div>
                    <label className="block text-onyx-muted mb-1">Exit Capture</label>
                    <select
                      aria-label="Exit Capture"
                      value={corrExitCapId}
                      onChange={(e) => setCorrExitCapId(e.target.value)}
                      className="w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1.5 text-onyx-text"
                    >
                      <option value="">— select —</option>
                      {captures.map((c) => (
                        <option key={c.capture_id} value={c.capture_id}>
                          {c.node_name ?? c.capture_id} ({c.vantage})
                        </option>
                      ))}
                    </select>
                  </div>
                </div>
              )}

              {corrSource === "synthetic" && (
                <div className="grid grid-cols-3 gap-2">
                  <div>
                    <label className="block text-onyx-muted mb-1">Flows (N)</label>
                    <input
                      aria-label="Synthetic Flow Count"
                      type="number"
                      min={2}
                      max={15}
                      value={corrSynthFlows}
                      onChange={(e) => setCorrSynthFlows(e.target.value)}
                      className="w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1 text-onyx-text"
                    />
                  </div>
                  <div>
                    <label className="block text-onyx-muted mb-1">True Lag (ms)</label>
                    <input
                      aria-label="True Lag ms"
                      type="number"
                      value={corrSynthLagMs}
                      onChange={(e) => setCorrSynthLagMs(e.target.value)}
                      className="w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1 text-onyx-text"
                    />
                  </div>
                  <div>
                    <label className="block text-onyx-muted mb-1">Noise Std</label>
                    <input
                      aria-label="Noise Std"
                      type="number"
                      step="0.05"
                      value={corrSynthNoise}
                      onChange={(e) => setCorrSynthNoise(e.target.value)}
                      className="w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1 text-onyx-text"
                    />
                  </div>
                </div>
              )}

              {corrSource !== "synthetic" && (
                <div>
                  <label className="block text-onyx-muted mb-1">
                    Adversary Profile (VisibilityContext Guard, Optional)
                  </label>
                  <select
                    aria-label="Correlation Adversary Profile"
                    value={corrProfileId}
                    onChange={(e) => setCorrProfileId(e.target.value)}
                    className="w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1.5 text-onyx-text"
                  >
                    <option value="">None (researcher full-lab view)</option>
                    {profiles.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.name} ({p.id})
                      </option>
                    ))}
                  </select>
                </div>
              )}

              <div className="grid grid-cols-3 gap-2">
                <div>
                  <label className="block text-onyx-muted mb-1">Bin Δ (ms)</label>
                  <input
                    aria-label="Bin Width ms"
                    type="number"
                    min={10}
                    max={1000}
                    value={corrBinMs}
                    onChange={(e) => setCorrBinMs(e.target.value)}
                    className="w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1 text-onyx-text"
                  />
                </div>
                <div>
                  <label className="block text-onyx-muted mb-1">Lag ±L (ms)</label>
                  <input
                    aria-label="Lag Window ms"
                    type="number"
                    min={100}
                    max={10000}
                    value={corrLagWindowMs}
                    onChange={(e) => setCorrLagWindowMs(e.target.value)}
                    className="w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1 text-onyx-text"
                  />
                </div>
                <div>
                  <label className="block text-onyx-muted mb-1">Seed</label>
                  <input
                    aria-label="Correlation Seed"
                    type="number"
                    value={corrSeed}
                    onChange={(e) => setCorrSeed(e.target.value)}
                    className="w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1 text-onyx-text"
                  />
                </div>
              </div>

              <label className="flex items-center gap-2 text-onyx-muted">
                <input
                  type="checkbox"
                  checked={corrIncludeDtw}
                  onChange={(e) => setCorrIncludeDtw(e.target.checked)}
                />
                Include optional banded DTW distance
              </label>

              <button
                type="button"
                disabled={busy}
                onClick={() => void handleRunCorrelation()}
                className="w-full rounded bg-onyx-cyan px-3 py-2 text-xs font-semibold text-onyx-bg hover:opacity-90 disabled:opacity-50"
              >
                {busy ? "Running Correlation Suite…" : "Run Correlation Analysis"}
              </button>
            </div>
          </Panel>

          <div className="lg:col-span-2 space-y-4">
            {activeResult && activeResult.kind === "correlation" ? (
              <CorrelationResultsView
                res={activeResult}
                xcorrData={xcorrChartData}
                rocData={rocChartData}
                onReproduce={handleReproduce}
                busy={busy}
              />
            ) : (
              <Panel
                title="Correlation Results"
                subtitle="Run an S17 dataset, capture pair, or known-lag benchmark to inspect lag curves, ROC/AUC, and base-rate precision."
              >
                <p className="text-xs text-onyx-muted">
                  No correlation analysis selected yet. Every result is tagged{" "}
                  <code className="text-onyx-cyan">INFERRED</code> and traced to input SHA-256 hashes.
                </p>
              </Panel>
            )}
          </div>
        </div>
      )}

      {/* TAB 2: WEBSITE FINGERPRINTING (S20) */}
      {tab === "fingerprinting" && (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
          <Panel
            title="S20 Website Fingerprinting Pipeline"
            subtitle="Strict visit-session split, train-only scaler, frozen SHA-256 splits & mandatory baselines"
            actions={<ProvenanceBadge mode="inferred" />}
          >
            <div className="space-y-3 text-xs">
              <div>
                <label className="block text-onyx-muted mb-1">S20 Collected Dataset Manifest</label>
                <select
                  aria-label="S20 Dataset Manifest"
                  value={wfDatasetId}
                  onChange={(e) => setWfDatasetId(e.target.value)}
                  className="w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1.5 text-onyx-text"
                >
                  <option value="">— select S20 dataset —</option>
                  {s20Datasets.map((d) => (
                    <option key={d.attack_id} value={d.attack_id}>
                      {d.attack_id} ({d.sessions_count} visits, {d.total_packets} pkts)
                    </option>
                  ))}
                </select>
                {s20Datasets.length === 0 && (
                  <p className="text-[11px] text-onyx-warning mt-1">
                    No S20 datasets found yet. Collect one in Attack Laboratory → Traffic Analysis
                    Collection (S20).
                  </p>
                )}
              </div>

              <div>
                <label className="block text-onyx-muted mb-1">
                  Adversary Profile (VisibilityContext Guard)
                </label>
                <select
                  aria-label="Fingerprinting Adversary Profile"
                  value={wfProfileId}
                  onChange={(e) => setWfProfileId(e.target.value)}
                  className="w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1.5 text-onyx-text"
                >
                  <option value="">None (researcher full-lab view)</option>
                  {profiles.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name} ({p.id})
                    </option>
                  ))}
                </select>
              </div>

              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="block text-onyx-muted mb-1">Feature Set</label>
                  <select
                    aria-label="Feature Set"
                    value={wfFeatureSet}
                    onChange={(e) =>
                      setWfFeatureSet(e.target.value as "combined" | "kfp" | "cumul")
                    }
                    className="w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1.5 text-onyx-text"
                  >
                    <option value="combined">k-FP + CUMUL (Combined)</option>
                    <option value="kfp">k-FP Statistical Only</option>
                    <option value="cumul">CUMUL Cumulative Size Only</option>
                  </select>
                </div>
                <div>
                  <label className="block text-onyx-muted mb-1">Classifier</label>
                  <select
                    aria-label="Classifier Model"
                    value={wfModelKind}
                    onChange={(e) =>
                      setWfModelKind(e.target.value as "random_forest" | "knn")
                    }
                    className="w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1.5 text-onyx-text"
                  >
                    <option value="random_forest">Random Forest</option>
                    <option value="knn">k-NN (Distance-Weighted)</option>
                  </select>
                </div>
              </div>

              <div className="grid grid-cols-3 gap-2">
                <div>
                  <label className="block text-onyx-muted mb-1">Test Split</label>
                  <input
                    aria-label="Test Split Fraction"
                    type="number"
                    step="0.05"
                    min="0.1"
                    max="0.5"
                    value={wfTestSize}
                    onChange={(e) => setWfTestSize(e.target.value)}
                    className="w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1 text-onyx-text"
                  />
                </div>
                <div>
                  <label className="block text-onyx-muted mb-1">CV Folds</label>
                  <input
                    aria-label="CV Folds"
                    type="number"
                    min="2"
                    max="10"
                    value={wfCvFolds}
                    onChange={(e) => setWfCvFolds(e.target.value)}
                    className="w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1 text-onyx-text"
                  />
                </div>
                <div>
                  <label className="block text-onyx-muted mb-1">Seed</label>
                  <input
                    aria-label="WF Seed"
                    type="number"
                    value={wfSeed}
                    onChange={(e) => setWfSeed(e.target.value)}
                    className="w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1 text-onyx-text"
                  />
                </div>
              </div>

              <div>
                <label className="block text-onyx-muted mb-1">
                  Open-World Unmonitored Site IDs (optional, e.g. site_3)
                </label>
                <input
                  aria-label="Unmonitored Site IDs"
                  type="text"
                  value={wfUnmonitored}
                  onChange={(e) => setWfUnmonitored(e.target.value)}
                  className="w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1 text-onyx-text"
                />
              </div>

              <button
                type="button"
                disabled={busy}
                onClick={() => void handleRunFingerprinting()}
                className="w-full rounded bg-onyx-cyan px-3 py-2 text-xs font-semibold text-onyx-bg hover:opacity-90 disabled:opacity-50"
              >
                {busy ? "Training & Evaluating Pipeline…" : "Run Website Fingerprinting (S20)"}
              </button>
            </div>
          </Panel>

          <div className="lg:col-span-2 space-y-4">
            {activeResult && activeResult.kind === "fingerprinting" ? (
              <FingerprintingResultsView
                res={activeResult}
                importanceData={wfImportanceData}
                onReproduce={handleReproduce}
                busy={busy}
              />
            ) : (
              <Panel
                title="Website Fingerprinting Results"
                subtitle="Session-isolated ML & non-ML baseline comparison"
              >
                <p className="text-xs text-onyx-muted">
                  Select a real S20 dataset manifest and run the pipeline to verify zero session
                  leakage, chance/majority/byte-centroid baselines, confusion matrix, and descriptive
                  permutation importances.
                </p>
              </Panel>
            )}
          </div>
        </div>
      )}

      {/* TAB 3: ANOMALY DETECTION (S28) */}
      {tab === "anomaly" && (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
          <Panel
            title="S28 Anomaly Detection Parameters"
            subtitle="Rolling Z-Score, EWMA Control Charts & Optional Baseline-Only Isolation Forest"
            actions={<ProvenanceBadge mode="inferred" />}
          >
            <div className="space-y-3 text-xs">
              <div>
                <label className="block text-onyx-muted mb-1">Telemetry Source</label>
                <select
                  aria-label="Anomaly Telemetry Source"
                  value={anomSource}
                  onChange={(e) => setAnomSource(e.target.value as "deployment" | "synthetic")}
                  className="w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1.5 text-onyx-text"
                >
                  <option value="synthetic">Synthetic Ground-Truth Benchmark (S28 Validation)</option>
                  <option value="deployment">
                    Active Deployment Telemetry ({activeDeployment?.id ?? "none active"})
                  </option>
                </select>
              </div>

              {anomSource === "deployment" && (
                <div>
                  <label className="block text-onyx-muted mb-1">Filter Node (Optional)</label>
                  <select
                    aria-label="Anomaly Target Node"
                    value={anomNodeId}
                    onChange={(e) => setAnomNodeId(e.target.value)}
                    className="w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1.5 text-onyx-text"
                  >
                    <option value="">All deployment nodes</option>
                    {(activeDeployment?.nodes ?? []).map((n) => (
                      <option key={n.node_id} value={n.node_id}>
                        {n.node_name} ({n.kind})
                      </option>
                    ))}
                  </select>
                </div>
              )}

              <div className="grid grid-cols-3 gap-2">
                <div>
                  <label className="block text-onyx-muted mb-1">Window (s)</label>
                  <input
                    aria-label="Window Seconds"
                    type="number"
                    min={1}
                    max={60}
                    value={anomWindowS}
                    onChange={(e) => setAnomWindowS(e.target.value)}
                    className="w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1 text-onyx-text"
                  />
                </div>
                <div>
                  <label className="block text-onyx-muted mb-1">Z Threshold</label>
                  <input
                    aria-label="Z-Score Threshold"
                    type="number"
                    step="0.5"
                    value={anomZThresh}
                    onChange={(e) => setAnomZThresh(e.target.value)}
                    className="w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1 text-onyx-text"
                  />
                </div>
                <div>
                  <label className="block text-onyx-muted mb-1">Rolling N</label>
                  <input
                    aria-label="Rolling Window Size"
                    type="number"
                    min={1}
                    max={20}
                    value={anomRollingWin}
                    onChange={(e) => setAnomRollingWin(e.target.value)}
                    className="w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1 text-onyx-text"
                  />
                </div>
              </div>

              <div className="grid grid-cols-3 gap-2">
                <div>
                  <label className="block text-onyx-muted mb-1">EWMA α</label>
                  <input
                    aria-label="EWMA Alpha"
                    type="number"
                    step="0.05"
                    value={anomEwmaAlpha}
                    onChange={(e) => setAnomEwmaAlpha(e.target.value)}
                    className="w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1 text-onyx-text"
                  />
                </div>
                <div>
                  <label className="block text-onyx-muted mb-1">EWMA Lσ</label>
                  <input
                    aria-label="EWMA Sigma Multiplier"
                    type="number"
                    step="0.5"
                    value={anomEwmaL}
                    onChange={(e) => setAnomEwmaL(e.target.value)}
                    className="w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1 text-onyx-text"
                  />
                </div>
                <div>
                  <label className="block text-onyx-muted mb-1">Seed</label>
                  <input
                    aria-label="Anomaly Seed"
                    type="number"
                    value={anomSeed}
                    onChange={(e) => setAnomSeed(e.target.value)}
                    className="w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1 text-onyx-text"
                  />
                </div>
              </div>

              <label className="flex items-center gap-2 text-onyx-muted">
                <input
                  type="checkbox"
                  checked={anomEnableIf}
                  onChange={(e) => setAnomEnableIf(e.target.checked)}
                />
                Enable optional Isolation Forest (trained strictly on baseline windows)
              </label>

              <button
                type="button"
                disabled={busy}
                onClick={() => void handleRunAnomaly()}
                className="w-full rounded bg-onyx-cyan px-3 py-2 text-xs font-semibold text-onyx-bg hover:opacity-90 disabled:opacity-50"
              >
                {busy ? "Evaluating Detectors…" : "Run Anomaly Detection (S28)"}
              </button>
            </div>
          </Panel>

          <div className="lg:col-span-2 space-y-4">
            {activeResult && activeResult.kind === "anomaly" ? (
              <AnomalyResultsView
                res={activeResult}
                timelineData={anomTimelineData}
                zThreshold={Number(anomZThresh) || 3.0}
                onReproduce={handleReproduce}
                busy={busy}
              />
            ) : (
              <Panel
                title="Anomaly Detection Results"
                subtitle="Compare non-ML control charts against baseline-only Isolation Forest"
              >
                <p className="text-xs text-onyx-muted">
                  Run S28 anomaly detection to view per-window z-score/EWMA curves, TP/FP/TN/FN,
                  F1, ROC-AUC, and detection latency.
                </p>
              </Panel>
            )}
          </div>
        </div>
      )}

      {/* TAB 4: STATISTICS & CAPTURE COMPARISONS */}
      {tab === "comparison" && (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
          <Panel
            title="Statistical Analysis & Distribution Comparison"
            subtitle="KS, Mann-Whitney U, Welch's t, Cliff's δ, Cohen's d, Holm-Bonferroni & CUSUM"
            actions={<ProvenanceBadge mode="inferred" />}
          >
            <div className="space-y-3 text-xs">
              <div>
                <label className="block text-onyx-muted mb-1">Analysis Mode</label>
                <select
                  aria-label="Comparison Mode"
                  value={cmpMode}
                  onChange={(e) => setCmpMode(e.target.value as "captures" | "series")}
                  className="w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1.5 text-onyx-text"
                >
                  <option value="captures">
                    Capture-to-Capture Distribution Comparison (S18/S19/S25–S27)
                  </option>
                  <option value="series">Descriptive Stats, Bootstrap CIs & CUSUM</option>
                </select>
              </div>

              {cmpMode === "captures" ? (
                <>
                  <div>
                    <label className="block text-onyx-muted mb-1">Baseline Capture (Group A)</label>
                    <select
                      aria-label="Capture A"
                      value={cmpCapA}
                      onChange={(e) => setCmpCapA(e.target.value)}
                      className="w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1.5 text-onyx-text"
                    >
                      <option value="">— select capture A —</option>
                      {captures.map((c) => (
                        <option key={c.capture_id} value={c.capture_id}>
                          {c.node_name ?? c.capture_id} ({c.vantage}, {c.packets} pkts)
                        </option>
                      ))}
                    </select>
                  </div>
                  <div>
                    <label className="block text-onyx-muted mb-1">Treatment Capture (Group B)</label>
                    <select
                      aria-label="Capture B"
                      value={cmpCapB}
                      onChange={(e) => setCmpCapB(e.target.value)}
                      className="w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1.5 text-onyx-text"
                    >
                      <option value="">— select capture B —</option>
                      {captures.map((c) => (
                        <option key={c.capture_id} value={c.capture_id}>
                          {c.node_name ?? c.capture_id} ({c.vantage}, {c.packets} pkts)
                        </option>
                      ))}
                    </select>
                  </div>
                </>
              ) : (
                <>
                  <div>
                    <label className="block text-onyx-muted mb-1">
                      Capture Field (or enter custom CSV below)
                    </label>
                    <div className="grid grid-cols-2 gap-2">
                      <select
                        aria-label="Statistics Capture"
                        value={statCaptureId}
                        onChange={(e) => setStatCaptureId(e.target.value)}
                        className="w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1.5 text-onyx-text"
                      >
                        <option value="">— none —</option>
                        {captures.map((c) => (
                          <option key={c.capture_id} value={c.capture_id}>
                            {c.node_name ?? c.capture_id} ({c.vantage})
                          </option>
                        ))}
                      </select>
                      <select
                        aria-label="Capture Field"
                        value={statCaptureField}
                        onChange={(e) => setStatCaptureField(e.target.value)}
                        className="w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1.5 text-onyx-text"
                      >
                        <option value="ip_len_bytes">ip.len (bytes)</option>
                        <option value="tcp_len_bytes">tcp.len (bytes)</option>
                        <option value="tls_record_length_bytes">tls.record.length</option>
                        <option value="iat_ms">Inter-arrival time (ms)</option>
                        <option value="burst_bytes">Burst size (bytes)</option>
                      </select>
                    </div>
                  </div>
                  <div>
                    <label className="block text-onyx-muted mb-1">
                      Custom Numeric Series (comma-separated, overrides capture)
                    </label>
                    <textarea
                      aria-label="Custom Numeric Series"
                      rows={3}
                      value={statSeriesCsv}
                      onChange={(e) => setStatSeriesCsv(e.target.value)}
                      className="w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1.5 font-mono text-onyx-text"
                    />
                  </div>
                </>
              )}

              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="block text-onyx-muted mb-1">Significance α</label>
                  <input
                    aria-label="Significance Alpha"
                    type="number"
                    step="0.01"
                    value={cmpAlpha}
                    onChange={(e) => setCmpAlpha(e.target.value)}
                    className="w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1 text-onyx-text"
                  />
                </div>
                <div>
                  <label className="block text-onyx-muted mb-1">Seed</label>
                  <input
                    aria-label="Comparison Seed"
                    type="number"
                    value={cmpSeed}
                    onChange={(e) => setCmpSeed(e.target.value)}
                    className="w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1 text-onyx-text"
                  />
                </div>
              </div>

              <div>
                <label className="block text-onyx-muted mb-1">Adversary Profile (Optional)</label>
                <select
                  aria-label="Comparison Adversary Profile"
                  value={cmpProfileId}
                  onChange={(e) => setCmpProfileId(e.target.value)}
                  className="w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1.5 text-onyx-text"
                >
                  <option value="">None (researcher full-lab view)</option>
                  {profiles.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name} ({p.id})
                    </option>
                  ))}
                </select>
              </div>

              <button
                type="button"
                disabled={busy}
                onClick={() => void handleRunComparisonOrStats()}
                className="w-full rounded bg-onyx-cyan px-3 py-2 text-xs font-semibold text-onyx-bg hover:opacity-90 disabled:opacity-50"
              >
                {busy
                  ? "Computing Statistics…"
                  : cmpMode === "captures"
                    ? "Compare Capture Distributions"
                    : "Run Descriptive & CUSUM Statistics"}
              </button>
            </div>
          </Panel>

          <div className="lg:col-span-2 space-y-4">
            {activeResult &&
            (activeResult.kind === "comparison" || activeResult.kind === "statistics") ? (
              <ComparisonOrStatsView
                res={activeResult}
                cmpChartData={cmpChartData}
                onReproduce={handleReproduce}
                busy={busy}
              />
            ) : (
              <Panel
                title="Statistical Results"
                subtitle="Compare packet/timing distributions with Holm-Bonferroni correction or inspect descriptive CIs & CUSUM."
              >
                <p className="text-xs text-onyx-muted">
                  Run a capture comparison or descriptive statistics job to inspect results here.
                </p>
              </Panel>
            )}
          </div>
        </div>
      )}

      {/* TAB 5: REPRODUCIBILITY LEDGER */}
      {tab === "ledger" && (
        <div className="space-y-4">
          {reproReport && (
            <Panel
              title="Deterministic Reproduction Verification"
              subtitle={`Original ${reproReport.original_result_id} vs Reproduced ${reproReport.reproduced_result_id}`}
              actions={
                <StatusBadge
                  label={
                    reproReport.input_manifest_match && reproReport.result_exact_match
                      ? "EXACT REPRODUCTION VERIFIED"
                      : "MISMATCH DETECTED"
                  }
                  variant={
                    reproReport.input_manifest_match && reproReport.result_exact_match
                      ? "ok"
                      : "failed"
                  }
                />
              }
            >
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs font-mono">
                <div className="rounded border border-onyx-border bg-onyx-bg p-2">
                  <div className="text-onyx-muted">Input Manifest SHA-256</div>
                  <div className="text-onyx-text break-all">
                    {reproReport.original_input_manifest_sha256}
                  </div>
                </div>
                <div className="rounded border border-onyx-border bg-onyx-bg p-2">
                  <div className="text-onyx-muted">Result Payload SHA-256</div>
                  <div className="text-onyx-text break-all">
                    {reproReport.reproduced_result_sha256}
                  </div>
                </div>
              </div>
            </Panel>
          )}

          <Panel
            title="Persisted Analysis Jobs & Input-Hash Traceability Ledger"
            subtitle="Every result links to exact SHA-256 hashes of inputs, seed, and Python/NumPy/SciPy/scikit-learn versions"
          >
            {results.length === 0 ? (
              <p className="text-xs text-onyx-muted">No analysis results recorded yet.</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-onyx-border text-onyx-muted">
                      <th className="py-2 pr-3">Result ID</th>
                      <th className="py-2 pr-3">Kind</th>
                      <th className="py-2 pr-3">Mode</th>
                      <th className="py-2 pr-3">Seed</th>
                      <th className="py-2 pr-3">Input Manifest SHA-256</th>
                      <th className="py-2 pr-3">Runtime Stack</th>
                      <th className="py-2 text-right">Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {results.map((r) => {
                      const env = asRec(r.environment);
                      return (
                        <tr key={r.id} className="border-b border-onyx-border/50">
                          <td className="py-2 pr-3 font-mono text-onyx-cyan">{r.id}</td>
                          <td className="py-2 pr-3 uppercase">{r.kind}</td>
                          <td className="py-2 pr-3">
                            <ProvenanceBadge mode={r.mode} />
                          </td>
                          <td className="py-2 pr-3 font-mono">{r.seed}</td>
                          <td className="py-2 pr-3 font-mono text-onyx-muted">
                            {shortHash(r.input_manifest_sha256)}
                          </td>
                          <td className="py-2 pr-3 font-mono text-[11px] text-onyx-muted">
                            py {String(env.python ?? "?")} · np {String(env.numpy ?? "?")} · sk{" "}
                            {String(env.scikit_learn ?? "?")}
                          </td>
                          <td className="py-2 text-right space-x-2">
                            <button
                              type="button"
                              onClick={() => {
                                setSelectedResultId(r.id);
                                if (
                                  r.kind === "correlation" ||
                                  r.kind === "fingerprinting" ||
                                  r.kind === "anomaly"
                                ) {
                                  setTab(r.kind);
                                } else {
                                  setTab("comparison");
                                }
                              }}
                              className="rounded border border-onyx-border px-2 py-1 text-[11px] text-onyx-text hover:border-onyx-cyan"
                            >
                              Inspect
                            </button>
                            <button
                              type="button"
                              disabled={busy}
                              onClick={() => void handleReproduce(r.id)}
                              className="rounded border border-onyx-cyan/60 bg-onyx-cyan/10 px-2 py-1 text-[11px] text-onyx-cyan hover:bg-onyx-cyan/20 disabled:opacity-50"
                            >
                              Reproduce
                            </button>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </Panel>

          <Panel title="Recent Analysis Jobs" subtitle="Asynchronous job queue history">
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-onyx-border text-onyx-muted">
                    <th className="py-1.5 pr-3">Job ID</th>
                    <th className="py-1.5 pr-3">Kind</th>
                    <th className="py-1.5 pr-3">Status</th>
                    <th className="py-1.5 pr-3">Seed</th>
                    <th className="py-1.5 pr-3">Result ID</th>
                    <th className="py-1.5">Error</th>
                  </tr>
                </thead>
                <tbody>
                  {jobs.slice(0, 20).map((j) => (
                    <tr key={j.id} className="border-b border-onyx-border/40">
                      <td className="py-1.5 pr-3 font-mono">{j.id}</td>
                      <td className="py-1.5 pr-3 uppercase">{j.kind}</td>
                      <td className="py-1.5 pr-3">
                        <StatusBadge label={j.status.toUpperCase()} variant={statusVariant(j.status)} />
                      </td>
                      <td className="py-1.5 pr-3 font-mono">{j.seed}</td>
                      <td className="py-1.5 pr-3 font-mono text-onyx-cyan">{j.result_id ?? "—"}</td>
                      <td className="py-1.5 text-onyx-danger">{j.error ?? "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Panel>
        </div>
      )}
    </div>
  );
}

/* --------------------------------------------------------------------------
 * Sub-views for each analysis kind (zero fabricated values; strictly bound)
 * -------------------------------------------------------------------------- */

function InputProvenanceFooter({
  res,
  onReproduce,
  busy,
}: {
  res: AnalysisResultResponse;
  onReproduce: (id: string) => Promise<void>;
  busy: boolean;
}) {
  return (
    <div className="space-y-3">
      <Panel
        title="Input-Hash Traceability & Reproducibility"
        subtitle={`Result ${res.id} · Seed ${res.seed} · Manifest ${shortHash(res.input_manifest_sha256)}`}
        actions={
          <button
            type="button"
            disabled={busy}
            onClick={() => void onReproduce(res.id)}
            className="rounded border border-onyx-cyan/60 bg-onyx-cyan/10 px-2.5 py-1 text-[11px] text-onyx-cyan hover:bg-onyx-cyan/20 disabled:opacity-50"
          >
            Reproduce Result
          </button>
        }
      >
        <div className="space-y-1.5 text-xs">
          {(res.inputs ?? []).map((inp, idx) => {
            const rec = asRec(inp);
            return (
              <div
                key={`${String(rec.ref_id)}-${idx}`}
                className="flex flex-wrap items-center justify-between gap-2 rounded border border-onyx-border/60 bg-onyx-bg px-2.5 py-1.5"
              >
                <div>
                  <span className="font-semibold text-onyx-text">{String(rec.label ?? rec.ref_id)}</span>{" "}
                  <span className="text-onyx-muted">[{String(rec.kind ?? "")}]</span>
                </div>
                <span className="font-mono text-[11px] text-onyx-cyan">
                  sha256:{shortHash(String(rec.sha256 ?? ""))}
                </span>
              </div>
            );
          })}
        </div>
      </Panel>

      <Panel title="Mandatory Laboratory Limitations" subtitle="Methodological validity caveats">
        <ul className="list-disc pl-5 space-y-1 text-xs text-onyx-muted">
          {(res.limitations ?? []).map((lim, i) => (
            <li key={i}>{lim}</li>
          ))}
        </ul>
      </Panel>
    </div>
  );
}

function CorrelationResultsView({
  res,
  xcorrData,
  rocData,
  onReproduce,
  busy,
}: {
  res: AnalysisResultResponse;
  xcorrData: { lag_ms: number; xcorr: number }[];
  rocData: { fpr: number; tpr: number }[];
  onReproduce: (id: string) => Promise<void>;
  busy: boolean;
}) {
  const body = asRec(res.result);
  const ev = asRec(body.evaluation);
  const pairs = asList(body.pair_details);
  const baseRates = asList(ev.base_rate_precisions);

  return (
    <>
      <Panel
        title={`Correlation Evaluation (${String(body.input_source ?? "unknown")})`}
        subtitle={`Bin Δ = ${String(body.bin_ms ?? "—")} ms · Lag Window = ±${String(body.lag_window_ms ?? "—")} ms`}
        actions={<ProvenanceBadge mode={res.mode} />}
      >
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3 mb-4">
          <MetricTile
            label="Top-1 Accuracy"
            value={fmtPct(ev.top1_accuracy)}
            subtitle={`Chance: ${fmtPct(ev.chance_top1_baseline)}`}
            source="research:correlation"
            mode="inferred"
          />
          <MetricTile
            label="ROC-AUC"
            value={fmtNum(ev.roc_auc, 4)}
            subtitle={`PR-AUC: ${fmtNum(ev.pr_auc, 4)}`}
            source="research:correlation"
            mode="inferred"
          />
          <MetricTile
            label="Mean Recovered Lag"
            value={
              typeof ev.mean_true_pair_lag_ms === "number"
                ? `${ev.mean_true_pair_lag_ms.toFixed(1)} ms`
                : "—"
            }
            subtitle={`Mean xcorr r: ${fmtNum(ev.mean_true_pair_xcorr_r, 3)}`}
            source="research:correlation"
            mode="inferred"
          />
          <MetricTile
            label="Base-Rate Precision"
            value={fmtPct(ev.base_rate_adjusted_precision)}
            subtitle={`Assumed N=${String(ev.concurrent_flows_assumed ?? "—")} flows`}
            source="research:correlation"
            mode="inferred"
          />
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {xcorrData.length > 0 && (
            <div className="rounded border border-onyx-border bg-onyx-bg p-3">
              <div className="text-xs font-medium text-onyx-text mb-2">
                Normalized Cross-Correlation Curve (Lag ms)
              </div>
              <div className="h-48">
                <ResponsiveContainer width="100%" height="100%" minWidth={0}>
                  <LineChart data={xcorrData}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                    <XAxis dataKey="lag_ms" stroke="#94a3b8" tick={{ fontSize: 10 }} />
                    <YAxis domain={[-1, 1]} stroke="#94a3b8" tick={{ fontSize: 10 }} />
                    <Tooltip contentStyle={DARK_RESEARCH_TOOLTIP} />
                    <ReferenceLine y={0} stroke="#475569" />
                    <Line type="monotone" dataKey="xcorr" stroke="#22d3ee" dot={false} strokeWidth={2} />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </div>
          )}

          {rocData.length > 0 && (
            <div className="rounded border border-onyx-border bg-onyx-bg p-3">
              <div className="text-xs font-medium text-onyx-text mb-2">
                Pairwise Flow-Matching ROC Curve
              </div>
              <div className="h-48">
                <ResponsiveContainer width="100%" height="100%" minWidth={0}>
                  <LineChart data={rocData}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                    <XAxis dataKey="fpr" stroke="#94a3b8" tick={{ fontSize: 10 }} />
                    <YAxis domain={[0, 1]} stroke="#94a3b8" tick={{ fontSize: 10 }} />
                    <Tooltip contentStyle={DARK_RESEARCH_TOOLTIP} />
                    <Line type="stepAfter" dataKey="tpr" stroke="#34d399" dot={false} strokeWidth={2} />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </div>
          )}
        </div>

        {baseRates.length > 0 && (
          <div className="mt-4">
            <div className="text-xs font-medium text-onyx-text mb-1.5">
              Base-Rate-Adjusted Precision (Bayesian PPV)
            </div>
            <div className="flex flex-wrap gap-2">
              {baseRates.map((br, i) => (
                <div
                  key={i}
                  className="rounded border border-onyx-border bg-onyx-bg px-2.5 py-1 text-[11px] font-mono"
                >
                  π={fmtNum(br.base_rate, 3)} → PPV={fmtPct(br.precision, 1)}
                </div>
              ))}
            </div>
          </div>
        )}

        {pairs.length > 0 && (
          <div className="mt-4 overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-onyx-border text-onyx-muted">
                  <th className="py-1.5 pr-2">Entry → Exit</th>
                  <th className="py-1.5 pr-2">xcorr Peak r</th>
                  <th className="py-1.5 pr-2">Lag (ms)</th>
                  <th className="py-1.5 pr-2">Surrogate p</th>
                  <th className="py-1.5 pr-2">Pearson r (Block CI)</th>
                  <th className="py-1.5">Spearman ρ</th>
                </tr>
              </thead>
              <tbody>
                {pairs.slice(0, 12).map((p, idx) => (
                  <tr key={idx} className="border-b border-onyx-border/40 font-mono">
                    <td className="py-1.5 pr-2 text-onyx-text">
                      {String(p.entry_flow_id)} → {String(p.exit_flow_id)}
                    </td>
                    <td className="py-1.5 pr-2 text-onyx-cyan">{fmtNum(p.xcorr_peak_r, 3)}</td>
                    <td className="py-1.5 pr-2">{fmtNum(p.xcorr_best_lag_ms, 1)}</td>
                    <td className="py-1.5 pr-2">{fmtNum(p.xcorr_surrogate_p, 4)}</td>
                    <td className="py-1.5 pr-2">
                      {fmtNum(p.pearson_r, 3)} {fmtCi(p.pearson_block_ci, 2)}
                    </td>
                    <td className="py-1.5">{fmtNum(p.spearman_rho, 3)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Panel>

      <InputProvenanceFooter res={res} onReproduce={onReproduce} busy={busy} />
    </>
  );
}

function FingerprintingResultsView({
  res,
  importanceData,
  onReproduce,
  busy,
}: {
  res: AnalysisResultResponse;
  importanceData: { feature: string; importance: number }[];
  onReproduce: (id: string) => Promise<void>;
  busy: boolean;
}) {
  const body = asRec(res.result);
  const ds = asRec(body.dataset_summary);
  const leak = asRec(body.leakage_check);
  const metrics = asRec(body.metrics);
  const baselines = asRec(body.baselines);
  const bytesBase = asRec(baselines.simple_total_bytes_centroid);
  const majBase = asRec(baselines.majority_class);
  const cv = asRec(body.cross_validation);
  const perClass = asList(metrics.per_class);
  const cm = Array.isArray(metrics.confusion_matrix)
    ? (metrics.confusion_matrix as number[][])
    : [];
  const labels = Array.isArray(metrics.labels) ? (metrics.labels as string[]) : [];

  return (
    <>
      <Panel
        title={`Website Fingerprinting (${String(body.model_kind ?? "")} · ${String(body.feature_set ?? "")})`}
        subtitle={`${String(ds.total_sessions ?? 0)} visit sessions (${String(ds.train_sessions ?? 0)} train / ${String(ds.test_sessions ?? 0)} test) · ${String(body.world ?? "closed_world")}`}
        actions={
          <div className="flex items-center gap-2">
            <StatusBadge
              label={leak.passed ? "ZERO LEAKAGE VERIFIED" : "LEAKAGE WARNING"}
              variant={leak.passed ? "ok" : "failed"}
            />
            <ProvenanceBadge mode={res.mode} />
          </div>
        }
      >
        {/* ML vs Mandatory Non-ML Baselines */}
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3 mb-4">
          <MetricTile
            label="ML Test Accuracy"
            value={fmtPct(metrics.accuracy)}
            subtitle={`Macro F1: ${fmtPct(metrics.macro_f1)} · FPR: ${fmtPct(metrics.macro_fpr)}`}
            source="research:fingerprinting"
            mode="inferred"
          />
          <MetricTile
            label="Chance Baseline"
            value={fmtPct(baselines.chance_accuracy)}
            subtitle={`1 / ${String(ds.num_classes ?? "?")} classes`}
            source="research:fingerprinting"
            mode="inferred"
          />
          <MetricTile
            label="Bytes-Centroid Baseline"
            value={fmtPct(bytesBase.accuracy)}
            subtitle={`Non-ML Macro F1: ${fmtPct(bytesBase.macro_f1)}`}
            source="research:fingerprinting"
            mode="inferred"
          />
          <MetricTile
            label="Train CV Accuracy"
            value={fmtPct(cv.mean_accuracy)}
            subtitle={`${String(cv.folds ?? 0)}-fold · Majority: ${fmtPct(majBase.accuracy)}`}
            source="research:fingerprinting"
            mode="inferred"
          />
        </div>

        {/* Anti-leakage proof strip */}
        <div className="rounded border border-onyx-success/40 bg-onyx-success/10 p-2.5 text-[11px] font-mono text-onyx-text mb-4 space-y-1">
          <div>
            Split Unit: <span className="text-onyx-cyan">{String(leak.split_unit ?? "visit_session")}</span>{" "}
            · Overlap: <span className="text-onyx-success">{String(leak.overlapping_sessions ?? 0)}</span>{" "}
            · Scaler Scope:{" "}
            <span className="text-onyx-cyan">
              {String(leak.scaler_fit_scope ?? "train_only")} ({String(leak.scaler_samples_seen ?? 0)}/
              {String(leak.train_samples ?? 0)} train samples)
            </span>
          </div>
          <div className="text-onyx-muted">
            train_sha256: {shortHash(String(ds.train_split_sha256 ?? ""))} · test_sha256:{" "}
            {shortHash(String(ds.test_split_sha256 ?? ""))}
          </div>
        </div>

        {/* Per-class table + Confusion matrix */}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div>
            <div className="text-xs font-medium text-onyx-text mb-1.5">Per-Class Test Metrics</div>
            <table className="w-full text-left text-xs font-mono">
              <thead>
                <tr className="border-b border-onyx-border text-onyx-muted">
                  <th className="py-1 pr-2">Site</th>
                  <th className="py-1 pr-2">Prec</th>
                  <th className="py-1 pr-2">Rec</th>
                  <th className="py-1 pr-2">F1</th>
                  <th className="py-1 pr-2">FPR</th>
                  <th className="py-1">n</th>
                </tr>
              </thead>
              <tbody>
                {perClass.map((row, idx) => (
                  <tr key={idx} className="border-b border-onyx-border/40">
                    <td className="py-1 pr-2 text-onyx-text">{String(row.label)}</td>
                    <td className="py-1 pr-2">{fmtPct(row.precision, 0)}</td>
                    <td className="py-1 pr-2">{fmtPct(row.recall, 0)}</td>
                    <td className="py-1 pr-2 text-onyx-cyan">{fmtPct(row.f1, 0)}</td>
                    <td className="py-1 pr-2">{fmtPct(row.fpr, 1)}</td>
                    <td className="py-1">{String(row.support)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {cm.length > 0 && (
            <div>
              <div className="text-xs font-medium text-onyx-text mb-1.5">
                Confusion Matrix (Rows = True, Cols = Pred)
              </div>
              <table className="w-full text-center text-xs font-mono border border-onyx-border">
                <thead>
                  <tr className="border-b border-onyx-border text-onyx-muted">
                    <th className="p-1 text-left">True \ Pred</th>
                    {labels.map((l) => (
                      <th key={l} className="p-1">
                        {l}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {cm.map((row, i) => (
                    <tr key={i} className="border-b border-onyx-border/40">
                      <td className="p-1 text-left text-onyx-muted">{labels[i]}</td>
                      {row.map((cell, j) => (
                        <td
                          key={j}
                          className={`p-1 ${i === j ? "bg-onyx-cyan/20 text-onyx-cyan font-semibold" : "text-onyx-text"}`}
                        >
                          {cell}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        {/* Descriptive Permutation Importance */}
        {importanceData.length > 0 && (
          <div className="mt-4 rounded border border-onyx-border bg-onyx-bg p-3">
            <div className="text-xs font-medium text-onyx-text mb-1">
              Top Permutation Feature Importances (Descriptive Only — Not Causal)
            </div>
            <div className="h-52">
              <ResponsiveContainer width="100%" height="100%" minWidth={0}>
                <BarChart data={importanceData.slice(0, 8)} layout="vertical">
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                  <XAxis type="number" stroke="#94a3b8" tick={{ fontSize: 10 }} />
                  <YAxis
                    type="category"
                    dataKey="feature"
                    width={130}
                    stroke="#94a3b8"
                    tick={{ fontSize: 10 }}
                  />
                  <Tooltip contentStyle={DARK_RESEARCH_TOOLTIP} />
                  <Bar dataKey="importance" fill="#22d3ee" />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>
        )}
      </Panel>

      <InputProvenanceFooter res={res} onReproduce={onReproduce} busy={busy} />
    </>
  );
}

function AnomalyResultsView({
  res,
  timelineData,
  zThreshold,
  onReproduce,
  busy,
}: {
  res: AnalysisResultResponse;
  timelineData: { window: number; ts_s: number; z_score: number; ewma_score: number; is_attack: number }[];
  zThreshold: number;
  onReproduce: (id: string) => Promise<void>;
  busy: boolean;
}) {
  const body = asRec(res.result);
  const dets = asRec(body.detectors);

  return (
    <>
      <Panel
        title={`S28 Anomaly Detection (${String(body.input_source ?? "")})`}
        subtitle={`${String(body.total_windows ?? 0)} total windows · ${String(body.baseline_window_count ?? 0)} baseline calibration windows · baseline_sha256: ${shortHash(String(body.baseline_train_sha256 ?? ""))}`}
        actions={<ProvenanceBadge mode={res.mode} />}
      >
        <div className="overflow-x-auto mb-4">
          <table className="w-full text-left text-xs font-mono">
            <thead>
              <tr className="border-b border-onyx-border text-onyx-muted">
                <th className="py-1.5 pr-2">Detector</th>
                <th className="py-1.5 pr-2">Kind</th>
                <th className="py-1.5 pr-2">Flagged</th>
                <th className="py-1.5 pr-2">TP / FP / FN</th>
                <th className="py-1.5 pr-2">Prec / Rec / F1</th>
                <th className="py-1.5 pr-2">ROC-AUC</th>
                <th className="py-1.5">Detection Latency</th>
              </tr>
            </thead>
            <tbody>
              {Object.entries(dets).map(([key, raw]) => {
                const d = asRec(raw);
                const ev = asRec(d.evaluation);
                const lat = asRec(d.detection_latency);
                return (
                  <tr key={key} className="border-b border-onyx-border/40">
                    <td className="py-1.5 pr-2 text-onyx-text">{String(d.name ?? key)}</td>
                    <td className="py-1.5 pr-2 text-onyx-muted">{String(d.kind ?? "")}</td>
                    <td className="py-1.5 pr-2 text-onyx-cyan">{String(d.flagged_count ?? 0)}</td>
                    <td className="py-1.5 pr-2">
                      {d.evaluation
                        ? `${String(ev.tp ?? 0)} / ${String(ev.fp ?? 0)} / ${String(ev.fn ?? 0)}`
                        : "no ground truth"}
                    </td>
                    <td className="py-1.5 pr-2">
                      {d.evaluation
                        ? `${fmtPct(ev.precision, 0)} / ${fmtPct(ev.recall, 0)} / ${fmtPct(ev.f1, 0)}`
                        : "—"}
                    </td>
                    <td className="py-1.5 pr-2">{d.evaluation ? fmtNum(ev.roc_auc, 3) : "—"}</td>
                    <td className="py-1.5">{d.detection_latency ? String(lat.display ?? "—") : "—"}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>

        {timelineData.length > 0 && (
          <div className="rounded border border-onyx-border bg-onyx-bg p-3">
            <div className="text-xs font-medium text-onyx-text mb-2">
              Control Chart Scores Over Time Windows (Z-Score & EWMA)
            </div>
            <div className="h-56">
              <ResponsiveContainer width="100%" height="100%" minWidth={0}>
                <LineChart data={timelineData}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                  <XAxis dataKey="window" stroke="#94a3b8" tick={{ fontSize: 10 }} />
                  <YAxis stroke="#94a3b8" tick={{ fontSize: 10 }} />
                  <Tooltip contentStyle={DARK_RESEARCH_TOOLTIP} />
                  <Legend />
                  <ReferenceLine y={zThreshold} stroke="#f59e0b" strokeDasharray="4 4" />
                  <Line type="monotone" dataKey="z_score" name="Rolling Z" stroke="#22d3ee" dot={false} />
                  <Line type="monotone" dataKey="ewma_score" name="EWMA σ" stroke="#a855f7" dot={false} />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </div>
        )}
      </Panel>

      <InputProvenanceFooter res={res} onReproduce={onReproduce} busy={busy} />
    </>
  );
}

function ComparisonOrStatsView({
  res,
  cmpChartData,
  onReproduce,
  busy,
}: {
  res: AnalysisResultResponse;
  cmpChartData: { metric: string; group_a: number; group_b: number }[];
  onReproduce: (id: string) => Promise<void>;
  busy: boolean;
}) {
  const body = asRec(res.result);

  if (res.kind === "statistics") {
    const desc = asRec(body.descriptive);
    const ts = asRec(body.time_series);
    const cusum = asRec(ts.cusum);
    const cps = Array.isArray(cusum.changepoint_indices)
      ? (cusum.changepoint_indices as number[])
      : [];

    return (
      <>
        <Panel
          title="Descriptive Statistics, Confidence Intervals & CUSUM"
          subtitle={`n = ${String(desc.n ?? 0)} · missing = ${String(desc.missing_count ?? 0)} (no silent imputation)`}
          actions={<ProvenanceBadge mode={res.mode} />}
        >
          <div className="grid grid-cols-2 md:grid-cols-4 gap-3 mb-4">
            <MetricTile
              label="Mean"
              value={fmtNum(desc.mean, 3)}
              subtitle={`t-CI: ${fmtCi(desc.mean_t_ci, 2)}`}
              source="research:statistics"
              mode="inferred"
            />
            <MetricTile
              label="Median (p50)"
              value={fmtNum(desc.median, 3)}
              subtitle={`Boot CI: ${fmtCi(desc.median_bootstrap_ci, 2)}`}
              source="research:statistics"
              mode="inferred"
            />
            <MetricTile
              label="Std Dev (ddof=1)"
              value={fmtNum(desc.std, 3)}
              subtitle={`p95: ${fmtNum(desc.p95, 2)} · p99: ${fmtNum(desc.p99, 2)}`}
              source="research:statistics"
              mode="inferred"
            />
            <MetricTile
              label="CUSUM Change-Points"
              value={String(cps.length)}
              subtitle={cps.length > 0 ? `Indices: ${cps.slice(0, 6).join(", ")}` : "None detected"}
              source="research:statistics"
              mode="inferred"
            />
          </div>
        </Panel>
        <InputProvenanceFooter res={res} onReproduce={onReproduce} busy={busy} />
      </>
    );
  }

  const rows = asList(body.metrics);
  return (
    <>
      <Panel
        title={`Distribution Comparison: ${String(body.group_a_label ?? "A")} vs ${String(body.group_b_label ?? "B")}`}
        subtitle={`Holm-Bonferroni adjusted α = ${String(body.alpha ?? 0.05)} across ${rows.length} metrics`}
        actions={<ProvenanceBadge mode={res.mode} />}
      >
        <div className="overflow-x-auto mb-4">
          <table className="w-full text-left text-xs font-mono">
            <thead>
              <tr className="border-b border-onyx-border text-onyx-muted">
                <th className="py-1.5 pr-2">Metric</th>
                <th className="py-1.5 pr-2">A Mean (n)</th>
                <th className="py-1.5 pr-2">B Mean (n)</th>
                <th className="py-1.5 pr-2">Δ Mean (95% Boot CI)</th>
                <th className="py-1.5 pr-2">Cliff&apos;s δ</th>
                <th className="py-1.5 pr-2">KS p (Holm)</th>
                <th className="py-1.5">MW U p (Holm)</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row, idx) => {
                const ga = asRec(row.group_a);
                const gb = asRec(row.group_b);
                const cmp = asRec(row.comparison);
                return (
                  <tr key={idx} className="border-b border-onyx-border/40">
                    <td className="py-1.5 pr-2 text-onyx-text">{String(row.metric)}</td>
                    <td className="py-1.5 pr-2">
                      {fmtNum(ga.mean, 2)} ({String(ga.n ?? 0)})
                    </td>
                    <td className="py-1.5 pr-2">
                      {fmtNum(gb.mean, 2)} ({String(gb.n ?? 0)})
                    </td>
                    <td className="py-1.5 pr-2 text-onyx-cyan">
                      {fmtNum(cmp.delta_mean, 2)} {fmtCi(cmp.delta_mean_ci_95, 1)}
                    </td>
                    <td className="py-1.5 pr-2">
                      {fmtNum(cmp.cliffs_delta, 3)} ({String(cmp.cliffs_magnitude ?? "")})
                    </td>
                    <td className="py-1.5 pr-2">{fmtNum(cmp.ks_p_holm, 4)}</td>
                    <td className="py-1.5">{fmtNum(cmp.mann_whitney_p_holm, 4)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>

        {cmpChartData.length > 0 && (
          <div className="rounded border border-onyx-border bg-onyx-bg p-3">
            <div className="text-xs font-medium text-onyx-text mb-2">
              Group Mean Comparison Across Metrics
            </div>
            <div className="h-52">
              <ResponsiveContainer width="100%" height="100%" minWidth={0}>
                <BarChart data={cmpChartData}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                  <XAxis dataKey="metric" stroke="#94a3b8" tick={{ fontSize: 10 }} />
                  <YAxis stroke="#94a3b8" tick={{ fontSize: 10 }} />
                  <Tooltip contentStyle={DARK_RESEARCH_TOOLTIP} />
                  <Legend />
                  <Bar dataKey="group_a" name={String(body.group_a_label ?? "Group A")} fill="#64748b" />
                  <Bar dataKey="group_b" name={String(body.group_b_label ?? "Group B")} fill="#22d3ee" />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>
        )}
      </Panel>
      <InputProvenanceFooter res={res} onReproduce={onReproduce} busy={busy} />
    </>
  );
}
