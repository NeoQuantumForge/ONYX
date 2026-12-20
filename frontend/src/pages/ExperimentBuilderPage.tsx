import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  BookOpen,
  CheckCircle2,
  Copy,
  Download,
  Eye,
  EyeOff,
  FlaskConical,
  GitCompare,
  History,
  Pause,
  Play,
  Plus,
  RefreshCw,
  RotateCcw,
  Save,
  Square,
  Trash2,
} from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { ProvenanceBadge } from "../components/ProvenanceBadge";
import { MetricTile, Panel, StatusBadge, type StatusVariant } from "../components/ui";
import { UnifiedScenarioRunner } from "../features/geo-lab";
import { onyxApi } from "../services/api";
import { useEventStore } from "../stores/eventStore";
import { useExperimentStore } from "../stores/experimentStore";
import { useTopologyStore } from "../stores/topologyStore";
import { useUiStore } from "../stores/uiStore";
import type {
  CatalogueScenarioResponse,
  ExperimentResponse,
  ExperimentValidationResponse,
  ExperimentVersionResponse,
  RunComparisonResponse,
  RunPlaybackResponse,
  RunResponse,
  SchedulerStatusResponse,
} from "../types/api";

type TabId = "catalogue" | "builder" | "runs" | "playback" | "comparisons";

interface PhaseDraft {
  name: string;
  durationSec: number;
  warmupSec: number;
  delayMsInput: string;
  dropPctInput: string;
  rateKbitInput: string;
  linkSelector: string;
  trafficPath: "direct" | "tor_socks" | "onion_service";
  trafficTransport: "http" | "tcp" | "udp";
  trafficPattern: "probe_rtt" | "circuit_build" | "bulk" | "bursty" | "interactive" | "constant";
  probeCount: number;
}

const DEFAULT_PHASE_DRAFT: PhaseDraft = {
  name: "baseline",
  durationSec: 10,
  warmupSec: 1,
  delayMsInput: "0",
  dropPctInput: "0",
  rateKbitInput: "",
  linkSelector: "client_links",
  trafficPath: "tor_socks",
  trafficTransport: "http",
  trafficPattern: "circuit_build",
  probeCount: 5,
};

function statusVariant(status: string): StatusVariant {
  switch (status) {
    case "completed":
    case "validated":
      return "ok";
    case "running":
      return "running";
    case "deploying":
    case "preflight":
    case "queued":
      return "info";
    case "completed_with_cleanup_errors":
    case "stopping":
    case "cleaning_up":
    case "stopped":
      return "warning";
    case "failed":
    case "refused":
      return "failed";
    default:
      return "defined";
  }
}

const METRIC_LABELS: Record<string, { label: string; unit: string; spaceBeforeUnit: boolean }> = {
  circ_build_ms: { label: "circuit build", unit: "ms", spaceBeforeUnit: false },
  rtt_ms: { label: "RTT", unit: "ms", spaceBeforeUnit: false },
  tor_ttfb_ms: { label: "Tor TTFB", unit: "ms", spaceBeforeUnit: false },
  goodput_bps: { label: "goodput", unit: "bps", spaceBeforeUnit: true },
  tor_goodput_bps: { label: "Tor goodput", unit: "bps", spaceBeforeUnit: true },
  loss_pct: { label: "packet loss", unit: "%", spaceBeforeUnit: false },
  jitter_ms: { label: "jitter", unit: "ms", spaceBeforeUnit: false },
  conflux_combined_mbps: { label: "Conflux goodput", unit: "Mbps", spaceBeforeUnit: true },
  conflux_gain_pct: { label: "Conflux gain", unit: "%", spaceBeforeUnit: false },
};

function formatSignedMetricDelta(metric: string, delta: number): string {
  const meta = METRIC_LABELS[metric] ?? (() => {
    if (metric.endsWith("_ms")) {
      return { label: metric.slice(0, -3).replace(/_/g, " "), unit: "ms", spaceBeforeUnit: false };
    }
    if (metric.endsWith("_bps")) {
      return { label: metric.slice(0, -4).replace(/_/g, " "), unit: "bps", spaceBeforeUnit: true };
    }
    if (metric.endsWith("_pct")) {
      return { label: metric.slice(0, -4).replace(/_/g, " "), unit: "%", spaceBeforeUnit: false };
    }
    if (metric.endsWith("_mbps")) {
      return { label: metric.slice(0, -5).replace(/_/g, " "), unit: "Mbps", spaceBeforeUnit: true };
    }
    return { label: metric.replace(/_/g, " "), unit: "", spaceBeforeUnit: false };
  })();

  const abs = Math.abs(delta);
  const rounded =
    abs >= 10 || meta.unit === "bps"
      ? String(Math.round(delta))
      : abs >= 1
        ? delta.toFixed(1).replace(/\.0$/, "")
        : delta.toFixed(2).replace(/\.00$/, "");
  const sign = delta > 0 ? "+" : "";
  const sep = meta.unit && meta.spaceBeforeUnit ? " " : "";
  return `${meta.label} ${sign}${rounded}${sep}${meta.unit}`.trim();
}

function buildComparisonPlainSummary(
  comparison: RunComparisonResponse | null
): string | null {
  if (!comparison) return null;
  const result = comparison.result as Record<string, unknown>;
  const pairwise = Array.isArray(result.pairwise)
    ? (result.pairwise as Array<Record<string, unknown>>)
    : [];
  if (pairwise.length === 0) {
    return "No overlapping metric samples found between the selected runs.";
  }

  // Group by metric (preserving first-seen order; when >2 runs exist, report the strongest delta per metric)
  const byMetric = new Map<string, { delta: number; pVal: number | null }>();
  let significantCount = 0;
  let evaluatedCount = 0;

  for (const row of pairwise) {
    const metric = String(row.metric ?? "");
    const delta = typeof row.delta_mean === "number" ? row.delta_mean : null;
    const pVal = typeof row.holm_adjusted_p === "number" ? row.holm_adjusted_p : null;
    if (pVal !== null) {
      evaluatedCount += 1;
      if (pVal < 0.05) significantCount += 1;
    }
    if (!metric || delta === null) continue;
    const existing = byMetric.get(metric);
    if (!existing || Math.abs(delta) > Math.abs(existing.delta)) {
      byMetric.set(metric, { delta, pVal });
    }
  }

  const parts = Array.from(byMetric.entries())
    .slice(0, 4)
    .map(([metric, info]) => formatSignedMetricDelta(metric, info.delta));
  const extraCount = Math.max(0, byMetric.size - parts.length);
  const metricsText =
    parts.length > 0
      ? `${parts.join(", ")}${extraCount > 0 ? ` (+${extraCount} more)` : ""}`
      : "no numeric delta";

  const pairLabel =
    comparison.run_ids.length <= 2 ? "Run A vs B" : `${comparison.run_ids.length}-Run Comparison`;

  let verdictNote: string;
  if (evaluatedCount === 0 || significantCount === 0) {
    verdictNote = "NS = no significant shift";
  } else if (significantCount === evaluatedCount) {
    verdictNote = `all ${significantCount} shift${significantCount === 1 ? "" : "s"} statistically significant (p < 0.05)`;
  } else {
    verdictNote = `${significantCount}/${evaluatedCount} significant (p < 0.05); NS = no significant shift`;
  }

  return `${pairLabel}: ${metricsText}; ${verdictNote}`;
}

export function ExperimentBuilderPage() {
  const topologies = useTopologyStore((s) => s.topologies);
  const activeTopologyId = useTopologyStore((s) => s.activeTopologyId);
  const requestedTab = useUiStore((s) => s.experimentTab);
  const navigateWithContext = useUiStore((s) => s.navigateWithContext);
  const lastEventSeq = useEventStore((s) => s.lastSeq);
  const events = useEventStore((s) => s.events);

  const setActiveExperiment = useExperimentStore((s) => s.setActiveExperiment);
  const setActiveRun = useExperimentStore((s) => s.setActiveRun);
  const setStorePlayback = useExperimentStore((s) => s.setPlayback);
  const setStorePlaybackTime = useExperimentStore((s) => s.setPlaybackTimeMs);

  const [tab, setTab] = useState<TabId>(requestedTab || "catalogue");
  useEffect(() => {
    if (requestedTab) {
      setTab(requestedTab);
    }
  }, [requestedTab]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Catalogue S01-S30
  const [catalogue, setCatalogue] = useState<CatalogueScenarioResponse[]>([]);
  const [categoryFilter, setCategoryFilter] = useState<string>("all");
  const [catalogueSearch, setCatalogueSearch] = useState<string>("");
  const [selectedScenario, setSelectedScenario] = useState<CatalogueScenarioResponse | null>(null);
  const [instantiatingRef, setInstantiatingRef] = useState<string | null>(null);

  // Experiments & Versions
  const [experiments, setExperiments] = useState<ExperimentResponse[]>([]);
  const [selectedExpId, setSelectedExpId] = useState<string>("");
  const [versions, setVersions] = useState<ExperimentVersionResponse[]>([]);
  const [validation, setValidation] = useState<ExperimentValidationResponse | null>(null);

  // Builder draft fields
  const [draftName, setDraftName] = useState("");
  const [draftObjective, setDraftObjective] = useState("");
  const [draftDescription, setDraftDescription] = useState("");
  const [draftTopologyId, setDraftTopologyId] = useState(activeTopologyId ?? "");

  useEffect(() => {
    if (activeTopologyId && !selectedExpId) {
      setDraftTopologyId(activeTopologyId);
    }
  }, [activeTopologyId, selectedExpId]);
  const [draftTopologyRev, setDraftTopologyRev] = useState(1);
  const [draftBackend, setDraftBackend] = useState<"loopback" | "namespaced">("loopback");
  const [draftProfile, setDraftProfile] = useState<"lightweight" | "research" | "advanced">(
    "lightweight"
  );
  const [draftRepetitions, setDraftRepetitions] = useState(2);
  const [draftSeed, setDraftSeed] = useState(424242);
  const [draftChangeNote, setDraftChangeNote] = useState("");
  const [draftPhases, setDraftPhases] = useState<PhaseDraft[]>([{ ...DEFAULT_PHASE_DRAFT }]);
  const [savingExp, setSavingExp] = useState(false);

  // Runs & Scheduler
  const [runs, setRuns] = useState<RunResponse[]>([]);
  const [scheduler, setScheduler] = useState<SchedulerStatusResponse | null>(null);
  const [selectedRunId, setSelectedRunId] = useState<string>("");
  const [runRepsOverride, setRunRepsOverride] = useState<string>("");
  const [runSeedOverride, setRunSeedOverride] = useState<string>("");
  const [startingRun, setStartingRun] = useState(false);

  // Playback
  const [playback, setPlayback] = useState<RunPlaybackResponse | null>(null);
  const [playbackLoading, setPlaybackLoading] = useState(false);
  const [playbackTimeMs, setPlaybackTimeMs] = useState(0);
  const [playbackPlaying, setPlaybackPlaying] = useState(false);
  const [playbackSpeed, setPlaybackSpeed] = useState(1);
  const [selectedMetricSeries, setSelectedMetricSeries] = useState<string>("");

  // Comparisons
  const [comparisons, setComparisons] = useState<RunComparisonResponse[]>([]);
  const [compareRunIds, setCompareRunIds] = useState<string[]>([]);
  const [compareName, setCompareName] = useState("");
  const [compareSeed, setCompareSeed] = useState(424242);
  const [selectedComparisonId, setSelectedComparisonId] = useState<string>("");
  const [creatingComparison, setCreatingComparison] = useState(false);
  const [hideStatsColumns, setHideStatsColumns] = useState(false);

  const selectedExperiment = useMemo(
    () => experiments.find((e) => e.id === selectedExpId) ?? null,
    [experiments, selectedExpId]
  );

  const selectedRun = useMemo(
    () => runs.find((r) => r.id === selectedRunId) ?? null,
    [runs, selectedRunId]
  );

  const selectedComparison = useMemo(
    () => comparisons.find((c) => c.id === selectedComparisonId) ?? comparisons[0] ?? null,
    [comparisons, selectedComparisonId]
  );

  const loadExperimentIntoBuilder = useCallback((exp: ExperimentResponse) => {
    setDraftName(exp.name);
    setDraftObjective(exp.objective);
    setDraftDescription(exp.description);
    setDraftTopologyId(exp.topology_id);
    setDraftTopologyRev(exp.topology_revision);
    const defn = exp.definition as Record<string, unknown>;
    const infra = (defn.infrastructure as Record<string, unknown> | undefined) ?? {};
    setDraftBackend(infra.tor_backend === "namespaced" ? "namespaced" : "loopback");
    const prof = exp.resource_profile;
    setDraftProfile(prof === "research" || prof === "advanced" ? prof : "lightweight");
    setDraftRepetitions(exp.repetitions);
    setDraftSeed(exp.seed);
    setDraftChangeNote("");

    const rawPhases = Array.isArray(defn.phases)
      ? (defn.phases as Array<Record<string, unknown>>)
      : [];
    if (rawPhases.length > 0) {
      setDraftPhases(
        rawPhases.map((p) => {
          const conds = (p.conditions as Record<string, Record<string, unknown>> | undefined) ?? {};
          const firstSel = Object.keys(conds)[0] ?? "client_links";
          const firstCond = conds[firstSel] ?? {};
          const trafficArr = Array.isArray(p.traffic)
            ? (p.traffic as Array<Record<string, unknown>>)
            : [];
          const t0 = trafficArr[0] ?? {};
          return {
            name: String(p.name ?? "phase"),
            durationSec: Number(p.duration_s ?? 10),
            warmupSec: Number(p.warmup_s ?? 1),
            delayMsInput: String(firstCond.delay_ms ?? 0),
            dropPctInput: String(firstCond.loss_pct ?? 0),
            rateKbitInput:
              firstCond.rate_kbit !== undefined && firstCond.rate_kbit !== null
                ? String(firstCond.rate_kbit)
                : "",
            linkSelector: firstSel,
            trafficPath:
              t0.path === "direct" || t0.path === "onion_service" ? t0.path : "tor_socks",
            trafficTransport:
              t0.transport === "tcp" || t0.transport === "udp" ? t0.transport : "http",
            trafficPattern:
              t0.pattern === "probe_rtt" ||
              t0.pattern === "circuit_build" ||
              t0.pattern === "bulk" ||
              t0.pattern === "bursty" ||
              t0.pattern === "interactive" ||
              t0.pattern === "constant"
                ? t0.pattern
                : "probe_rtt",
            probeCount: Number(t0.probe_count ?? 5),
          };
        })
      );
    } else {
      setDraftPhases([{ ...DEFAULT_PHASE_DRAFT }]);
    }
  }, []);

  const initializedDefaultsRef = useRef({ scenario: false, exp: false, run: false });

  const refreshAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [catRes, expRes, runRes, cmpRes] = await Promise.all([
        onyxApi.listCatalogueScenarios(),
        onyxApi.listExperiments(),
        onyxApi.listRuns(),
        onyxApi.listRunComparisons(),
      ]);
      setCatalogue(catRes.scenarios);
      setExperiments(expRes.experiments);
      setRuns(runRes.runs);
      setScheduler(runRes.scheduler);
      setComparisons(cmpRes.comparisons);

      if (!initializedDefaultsRef.current.scenario && catRes.scenarios.length > 0) {
        initializedDefaultsRef.current.scenario = true;
        setSelectedScenario(catRes.scenarios[0]);
      }
      if (!initializedDefaultsRef.current.exp && expRes.experiments.length > 0) {
        initializedDefaultsRef.current.exp = true;
        const first = expRes.experiments[0];
        setSelectedExpId(first.id);
        setActiveExperiment(first.id, first.name);
        loadExperimentIntoBuilder(first);
      }
      if (!initializedDefaultsRef.current.run && runRes.runs.length > 0) {
        initializedDefaultsRef.current.run = true;
        const firstRun = runRes.runs[0];
        setSelectedRunId(firstRun.id);
        setActiveRun(firstRun.id, firstRun.current_phase ?? null);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load experiment management state");
    } finally {
      setLoading(false);
    }
  }, [loadExperimentIntoBuilder, setActiveExperiment, setActiveRun]);

  useEffect(() => {
    let active = true;
    const run = async () => {
      await Promise.resolve();
      if (active) {
        await refreshAll();
      }
    };
    void run();
    return () => {
      active = false;
    };
  }, [refreshAll]);

  // Refresh versions whenever selected experiment changes
  useEffect(() => {
    let active = true;
    if (!selectedExpId) {
      return;
    }
    void onyxApi
      .listExperimentVersions(selectedExpId)
      .then((res) => {
        if (active) setVersions(res.versions);
      })
      .catch(() => {
        if (active) setVersions([]);
      });
    return () => {
      active = false;
    };
  }, [selectedExpId, experiments]);

  // React to experiment-category WebSocket events to refresh run list without polling storms
  useEffect(() => {
    const latest = events[events.length - 1];
    if (latest && latest.category === "experiment") {
      void onyxApi.listRuns().then((res) => {
        setRuns(res.runs);
        setScheduler(res.scheduler);
      });
    }
  }, [lastEventSeq, events]);

  // Playback timer loop
  useEffect(() => {
    if (!playbackPlaying || !playback) return;
    const maxMs = Math.max(100, playback.duration_ms);
    const id = window.setInterval(() => {
      setPlaybackTimeMs((prev) => {
        const next = prev + 100 * playbackSpeed;
        if (next >= maxMs) {
          setPlaybackPlaying(false);
          setStorePlaybackTime(maxMs);
          return maxMs;
        }
        setStorePlaybackTime(next);
        return next;
      });
    }, 100);
    return () => window.clearInterval(id);
  }, [playbackPlaying, playback, playbackSpeed, setStorePlaybackTime]);

  const filteredCatalogue = useMemo(() => {
    const q = catalogueSearch.trim().toLowerCase();
    return catalogue.filter((sc) => {
      if (categoryFilter !== "all" && sc.category !== categoryFilter) return false;
      if (!q) return true;
      return (
        sc.scenario_id.toLowerCase().includes(q) ||
        sc.name.toLowerCase().includes(q) ||
        sc.objective.toLowerCase().includes(q)
      );
    });
  }, [catalogue, categoryFilter, catalogueSearch]);

  const handleInstantiateTemplate = async (scenarioRef: string) => {
    setInstantiatingRef(scenarioRef);
    setError(null);
    setNotice(null);
    try {
      const created = await onyxApi.createExperimentFromTemplate({ scenario_ref: scenarioRef });
      setNotice(`Instantiated ${created.name} (${created.id} v${created.version}).`);
      await refreshAll();
      setSelectedExpId(created.id);
      setActiveExperiment(created.id, created.name);
      loadExperimentIntoBuilder(created);
      setTab("builder");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Template instantiation failed");
    } finally {
      setInstantiatingRef(null);
    }
  };

  const buildDefinitionPayload = (): Record<string, unknown> => ({
    name: draftName.trim() || "Untitled Experiment",
    objective: draftObjective.trim() || "Evaluate private Tor lab behaviour under controlled phases.",
    description: draftDescription.trim(),
    topology_id: draftTopologyId || activeTopologyId || topologies[0]?.id || "",
    topology_revision: draftTopologyRev,
    infrastructure: {
      tor_backend: draftBackend,
      resource_profile: draftProfile,
      auto_cleanup: true,
    },
    adversary_profile_id: selectedExperiment?.adversary_profile_id ?? null,
    phases: draftPhases.map((p) => {
      const conditions: Record<string, Record<string, unknown>> = {};
      const delayVal = Number(p.delayMsInput) || 0;
      const lossVal = Number(p.dropPctInput) || 0;
      const rateNum = p.rateKbitInput.trim() ? Number(p.rateKbitInput) : null;
      if (delayVal > 0 || lossVal > 0 || (rateNum !== null && rateNum >= 8)) {
        conditions[p.linkSelector || "client_links"] = {
          delay_ms: delayVal,
          loss_pct: lossVal,
          rate_kbit: rateNum,
          direction: "both",
        };
      }
      return {
        name: p.name.trim() || "phase",
        duration_s: Math.max(5, p.durationSec),
        warmup_s: Math.max(0, p.warmupSec),
        conditions,
        traffic: [
          {
            path: p.trafficPath,
            transport: p.trafficTransport,
            pattern: p.trafficPattern,
            probe_count: Math.max(1, p.probeCount),
          },
        ],
      };
    }),
    analyses: [],
    repetitions: Math.max(1, draftRepetitions),
    seed: Math.max(0, draftSeed),
    resource_profile: draftProfile,
    catalogue_ref: selectedExperiment?.catalogue_ref ?? null,
    limitations: [],
  });

  const handleSaveExperiment = async (asNew: boolean) => {
    setSavingExp(true);
    setError(null);
    setNotice(null);
    try {
      const definition = buildDefinitionPayload();
      let saved: ExperimentResponse;
      if (asNew || !selectedExperiment) {
        saved = await onyxApi.createExperiment({
          definition,
          change_note: draftChangeNote.trim() || "Created in Experiment Builder",
        });
        setNotice(`Created experiment ${saved.id} (v${saved.version}).`);
      } else {
        saved = await onyxApi.updateExperiment(
          selectedExperiment.id,
          {
            definition,
            expected_version: selectedExperiment.version,
            change_note: draftChangeNote.trim() || `Updated to v${selectedExperiment.version + 1}`,
          },
          selectedExperiment.version
        );
        setNotice(`Saved ${saved.id} as immutable version v${saved.version}.`);
      }
      await refreshAll();
      setSelectedExpId(saved.id);
      setActiveExperiment(saved.id, saved.name);
      loadExperimentIntoBuilder(saved);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save experiment");
    } finally {
      setSavingExp(false);
    }
  };

  const handleValidate = async () => {
    if (!selectedExperiment) return;
    setError(null);
    setNotice(null);
    try {
      const rep = await onyxApi.validateExperiment(selectedExperiment.id);
      setValidation(rep);
      setNotice(
        rep.valid
          ? `Validation passed (${rep.warning_count} warning(s)).`
          : `Validation found ${rep.error_count} error(s).`
      );
      await refreshAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Validation failed");
    }
  };

  const handleDuplicate = async () => {
    if (!selectedExperiment) return;
    setError(null);
    try {
      const dup = await onyxApi.duplicateExperiment(selectedExperiment.id);
      setNotice(`Duplicated to ${dup.name} (${dup.id}).`);
      await refreshAll();
      setSelectedExpId(dup.id);
      loadExperimentIntoBuilder(dup);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Duplicate failed");
    }
  };

  const handleDeleteExperiment = async (expId: string) => {
    setError(null);
    try {
      await onyxApi.deleteExperiment(expId);
      setNotice(`Deleted experiment ${expId}.`);
      setSelectedExpId("");
      await refreshAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Delete failed");
    }
  };

  const handleStartRuns = async () => {
    if (!selectedExperiment) return;
    setStartingRun(true);
    setError(null);
    setNotice(null);
    try {
      const res = await onyxApi.startExperimentRuns(selectedExperiment.id, {
        repetitions: runRepsOverride.trim() ? Number(runRepsOverride) : undefined,
        seed: runSeedOverride.trim() ? Number(runSeedOverride) : undefined,
      });
      setNotice(`Queued ${res.runs.length} repetition run(s) in batch ${res.batch_id}.`);
      await refreshAll();
      if (res.runs[0]) {
        setSelectedRunId(res.runs[0].id);
        setActiveRun(res.runs[0].id, res.runs[0].current_phase ?? null);
      }
      setTab("runs");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to start experiment runs");
    } finally {
      setStartingRun(false);
    }
  };

  const handleStopRun = async (runId: string) => {
    setError(null);
    try {
      await onyxApi.stopRun(runId);
      setNotice(`Stop requested for ${runId}.`);
      await refreshAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to stop run");
    }
  };

  const handleRerun = async (runId: string) => {
    setError(null);
    try {
      const res = await onyxApi.rerunRun(runId, { repetitions: 1 });
      setNotice(`Queued re-run ${res.runs[0]?.id ?? ""} from parent ${runId}.`);
      await refreshAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Re-run failed");
    }
  };

  const handleLoadPlayback = async (runId: string) => {
    setPlaybackLoading(true);
    setError(null);
    try {
      const pb = await onyxApi.getRunPlayback(runId);
      setPlayback(pb);
      setStorePlayback(pb);
      setPlaybackTimeMs(0);
      setPlaybackPlaying(false);
      const metricNames = Object.keys(pb.series_by_metric ?? {});
      setSelectedMetricSeries(metricNames[0] ?? "");
      setTab("playback");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load playback timeline");
    } finally {
      setPlaybackLoading(false);
    }
  };

  const handleCreateComparison = async () => {
    if (compareRunIds.length < 2) {
      setError("Select at least 2 runs to compare.");
      return;
    }
    setCreatingComparison(true);
    setError(null);
    try {
      const cmp = await onyxApi.createRunComparison({
        run_ids: compareRunIds,
        name: compareName.trim() || undefined,
        seed: compareSeed,
      });
      setNotice(`Created statistical comparison ${cmp.id}.`);
      await refreshAll();
      setSelectedComparisonId(cmp.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Comparison failed");
    } finally {
      setCreatingComparison(false);
    }
  };

  // Playback visible events & active keyframe
  const playbackEventsAtCursor = useMemo(() => {
    if (!playback) return [];
    return playback.events.filter((ev) => Number(ev.t_ms ?? 0) <= playbackTimeMs);
  }, [playback, playbackTimeMs]);

  const activeKeyframe = useMemo(() => {
    if (!playback || playback.keyframes.length === 0) return null;
    let best = playback.keyframes[0];
    for (const kf of playback.keyframes) {
      if (Number(kf.t_ms ?? 0) <= playbackTimeMs) {
        best = kf;
      } else {
        break;
      }
    }
    return best;
  }, [playback, playbackTimeMs]);

  const playbackChartData = useMemo(() => {
    if (!playback || !selectedMetricSeries) return [];
    const pts = playback.series_by_metric[selectedMetricSeries] ?? [];
    return pts
      .filter((p) => Number(p.t_ms ?? 0) <= playbackTimeMs)
      .map((p, idx) => ({
        idx: idx + 1,
        t_s: Number((Number(p.t_ms ?? 0) / 1000).toFixed(2)),
        value: Number(p.value ?? 0),
        phase: String(p.phase ?? ""),
      }));
  }, [playback, selectedMetricSeries, playbackTimeMs]);

  const comparisonChartData = useMemo(() => {
    if (!selectedComparison) return [];
    const result = selectedComparison.result as Record<string, unknown>;
    const pairwise = Array.isArray(result.pairwise)
      ? (result.pairwise as Array<Record<string, unknown>>)
      : [];
    return pairwise.map((p) => ({
      label: `${String(p.metric)} (${String(p.run_a).slice(-5)} vs ${String(p.run_b).slice(-5)})`,
      mean_a: Number(p.mean_a ?? 0),
      mean_b: Number(p.mean_b ?? 0),
      delta: Number(p.delta_mean ?? 0),
    }));
  }, [selectedComparison]);

  const comparisonPlainSummary = useMemo(
    () => buildComparisonPlainSummary(selectedComparison),
    [selectedComparison]
  );

  const groupedComparisonRuns = useMemo(() => {
    const expById = new Map<string, ExperimentResponse>();
    for (const exp of experiments) {
      expById.set(exp.id, exp);
    }
    const groups = new Map<
      string,
      {
        groupKey: string;
        scenarioLabel: string;
        runs: RunResponse[];
      }
    >();
    for (const r of runs) {
      const exp = expById.get(r.experiment_id);
      const scenarioLabel = exp
        ? exp.name
        : r.experiment_id;
      const groupKey = r.experiment_id || "ungrouped";
      const existing = groups.get(groupKey);
      if (existing) {
        existing.runs.push(r);
      } else {
        groups.set(groupKey, {
          groupKey,
          scenarioLabel,
          runs: [r],
        });
      }
    }
    return Array.from(groups.values()).map((g) => ({
      ...g,
      runs: [...g.runs].sort((a, b) => {
        if (a.repetition !== b.repetition) return a.repetition - b.repetition;
        return a.created_at.localeCompare(b.created_at);
      }),
    }));
  }, [runs, experiments]);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <FlaskConical className="h-5 w-5 text-cyan-400" />
            <h1 className="text-lg font-semibold text-slate-100">Experiment Builder & Lifecycle</h1>
            <ProvenanceBadge mode="real" />
          </div>
          <p className="mt-0.5 text-xs text-slate-400">
            Versioned multi-phase experiment definitions, S01–S30 scenario catalogue, seeded
            repetition scheduler, recorded playback, and statistical run comparisons.
          </p>
        </div>
        <button
          type="button"
          onClick={() => void refreshAll()}
          disabled={loading}
          className="inline-flex items-center gap-1.5 rounded border border-cyan-700/70 bg-cyan-950/60 px-3 py-1.5 font-mono text-xs text-cyan-200 hover:bg-cyan-900/50 disabled:opacity-50"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
          Refresh
        </button>
      </div>

      {/* One-Click Curated Showcase Scenarios & Datasets */}
      <UnifiedScenarioRunner
        compact
        onScenarioExecuted={(res) => {
          setNotice(`Executed curated scenario '${res.scenario.title}' (${res.actions.length} actions synced).`);
          void refreshAll();
        }}
      />

      {/* KPI Summary Strip */}
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <MetricTile
          label="Catalogue Scenarios"
          value={String(catalogue.length)}
          subtitle={`${catalogue.filter((c) => c.ready).length} ready on current host`}
          mode="real"
          source="api:/catalogue/scenarios"
        />
        <MetricTile
          label="Saved Definitions"
          value={String(experiments.length)}
          subtitle={`${experiments.filter((e) => e.status === "validated").length} validated`}
          mode="real"
          source="api:/experiments"
        />
        <MetricTile
          label="Experiment Runs"
          value={String(runs.length)}
          subtitle={
            scheduler
              ? `${scheduler.active_count} active · ${scheduler.queued_count} queued (cap ${scheduler.max_concurrent})`
              : "Scheduler idle"
          }
          mode="real"
          source="api:/runs"
        />
        <MetricTile
          label="Run Comparisons"
          value={String(comparisons.length)}
          subtitle="Holm-Bonferroni multi-run tests"
          mode="inferred"
          source="api:/comparisons"
        />
      </div>

      {error && (
        <div className="rounded border border-rose-700/70 bg-rose-950/50 px-3 py-2 text-xs text-rose-200">
          {error}
        </div>
      )}
      {notice && (
        <div className="rounded border border-emerald-700/70 bg-emerald-950/50 px-3 py-2 text-xs text-emerald-200">
          {notice}
        </div>
      )}

      {/* Navigation Tabs */}
      <div className="flex flex-wrap gap-1.5 border-b border-onyx-border pb-2">
        {(
          [
            { id: "catalogue", label: "Catalogue (S01–S30)", icon: BookOpen },
            { id: "builder", label: "Builder & Versions", icon: FlaskConical },
            { id: "runs", label: "Runs & Scheduler", icon: Play },
            { id: "playback", label: "Recorded Playback", icon: History },
            { id: "comparisons", label: "Run Comparisons", icon: GitCompare },
          ] as const
        ).map(({ id, label, icon: Icon }) => (
          <button
            key={id}
            type="button"
            onClick={() => setTab(id)}
            className={`inline-flex items-center gap-1.5 rounded px-3 py-1.5 text-xs font-medium transition-colors ${
              tab === id
                ? "border border-cyan-500/70 bg-cyan-950/70 text-cyan-200"
                : "border border-transparent bg-onyx-surface text-slate-300 hover:border-onyx-border"
            }`}
          >
            <Icon className="h-3.5 w-3.5" />
            {label}
          </button>
        ))}
      </div>

      {/* TAB 1: CATALOGUE S01-S30 */}
      {tab === "catalogue" && (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
          <div className="lg:col-span-2">
            <Panel
              title="ONYX Experiment Catalogue (S01–S30)"
              subtitle="Schema-validated YAML templates checked against live host capabilities"
              source="api:/catalogue/scenarios"
              actions={
                <div className="flex flex-wrap items-center gap-2 text-xs">
                  <input
                    type="search"
                    aria-label="Search scenarios"
                    value={catalogueSearch}
                    onChange={(e) => setCatalogueSearch(e.target.value)}
                    placeholder="Filter S01–S30…"
                    className="w-40 rounded border border-onyx-border bg-onyx-bg px-2 py-1 font-mono text-xs text-slate-200"
                  />
                  <select
                    aria-label="Filter scenario category"
                    value={categoryFilter}
                    onChange={(e) => setCategoryFilter(e.target.value)}
                    className="rounded border border-onyx-border bg-onyx-bg px-2 py-1 font-mono text-xs text-slate-200"
                  >
                    <option value="all">All Categories</option>
                    <option value="normal_operation">Normal Operation (S01–S05)</option>
                    <option value="network_conditions">Network Conditions (S06–S12)</option>
                    <option value="adversarial_research">Adversarial Research (S13–S23)</option>
                    <option value="defensive_research">Defensive Research (S24–S30)</option>
                  </select>
                </div>
              }
            >
              <div className="max-h-[540px] space-y-2 overflow-y-auto pr-1">
                {filteredCatalogue.map((sc) => (
                  <div
                    key={sc.scenario_id}
                    onClick={() => setSelectedScenario(sc)}
                    className={`cursor-pointer rounded border p-3 transition-colors ${
                      selectedScenario?.scenario_id === sc.scenario_id
                        ? "border-cyan-500/70 bg-cyan-950/30"
                        : "border-onyx-border bg-onyx-bg/70 hover:border-slate-600"
                    }`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <div className="flex items-center gap-2">
                          <span className="font-mono text-xs font-bold text-cyan-300">
                            {sc.scenario_id}
                          </span>
                          <span className="text-sm font-medium text-slate-100">{sc.name}</span>
                        </div>
                        <p className="mt-1 text-xs text-slate-400">{sc.objective}</p>
                      </div>
                      <div className="flex flex-col items-end gap-1">
                        <StatusBadge
                          label={sc.ready ? "READY" : "PREREQ MISSING"}
                          variant={sc.ready ? "ok" : "warning"}
                        />
                        <span className="font-mono text-[10px] text-slate-400">
                          [{sc.prerequisites.join("+")}] · {sc.phases.length} phase(s)
                        </span>
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            </Panel>
          </div>

          <Panel
            title={
              selectedScenario
                ? `${selectedScenario.scenario_id} Template Inspector`
                : "Template Inspector"
            }
            source="experiments/scenarios/*.yaml"
          >
            {selectedScenario ? (
              <div className="space-y-3 text-xs">
                <div>
                  <div className="font-semibold text-slate-100">{selectedScenario.name}</div>
                  <div className="font-mono text-[11px] text-cyan-300">
                    {selectedScenario.catalogue_ref}
                  </div>
                </div>
                <p className="text-slate-300">{selectedScenario.methodology}</p>
                <div className="grid grid-cols-2 gap-2 rounded border border-slate-800 bg-onyx-bg p-2 font-mono text-[11px]">
                  <div>
                    <span className="text-slate-400">Backend:</span>{" "}
                    <span className="text-slate-100">
                      {String(
                        (selectedScenario.infrastructure as Record<string, unknown>).tor_backend ??
                          "loopback"
                      )}
                    </span>
                  </div>
                  <div>
                    <span className="text-slate-400">Default Seed:</span>{" "}
                    <span className="text-slate-100">{selectedScenario.seed}</span>
                  </div>
                  <div>
                    <span className="text-slate-400">Repetitions:</span>{" "}
                    <span className="text-slate-100">{selectedScenario.repetitions}</span>
                  </div>
                  <div>
                    <span className="text-slate-400">Phases:</span>{" "}
                    <span className="text-slate-100">{selectedScenario.phases.length}</span>
                  </div>
                </div>

                {(selectedScenario.readiness_reasons ?? []).length > 0 && (
                  <div className="rounded border border-amber-700/60 bg-amber-950/30 p-2 text-amber-200">
                    <div className="font-semibold">Missing prerequisites:</div>
                    <ul className="mt-1 list-disc pl-4">
                      {(selectedScenario.readiness_reasons ?? []).map((r) => (
                        <li key={r}>{r}</li>
                      ))}
                    </ul>
                  </div>
                )}

                <div>
                  <div className="font-semibold text-slate-200">Declared Limitations</div>
                  <ul className="mt-1 list-disc space-y-1 pl-4 text-slate-400">
                    {(selectedScenario.limitations ?? []).map((lim) => (
                      <li key={lim}>{lim}</li>
                    ))}
                  </ul>
                </div>

                <button
                  type="button"
                  onClick={() => void handleInstantiateTemplate(selectedScenario.scenario_id)}
                  disabled={instantiatingRef === selectedScenario.scenario_id}
                  className="inline-flex w-full items-center justify-center gap-1.5 rounded border border-cyan-500/70 bg-cyan-950/80 px-3 py-2 font-mono text-xs font-semibold text-cyan-100 hover:bg-cyan-900/70 disabled:opacity-50"
                >
                  <Plus className="h-4 w-4" />
                  {instantiatingRef === selectedScenario.scenario_id
                    ? "Instantiating…"
                    : `Instantiate ${selectedScenario.scenario_id} Experiment`}
                </button>
              </div>
            ) : (
              <p className="text-xs text-slate-500">Select a scenario from S01–S30.</p>
            )}
          </Panel>
        </div>
      )}

      {/* TAB 2: BUILDER & VERSIONS */}
      {tab === "builder" && (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
          <Panel title="Saved Experiments" source="api:/experiments">
            <div className="space-y-2">
              {experiments.length === 0 ? (
                <p className="text-xs text-slate-500">
                  No saved experiments yet. Instantiate one from the S01–S30 Catalogue or click Save
                  as New.
                </p>
              ) : (
                experiments.map((exp) => (
                  <div
                    key={exp.id}
                    onClick={() => {
                      setSelectedExpId(exp.id);
                      setActiveExperiment(exp.id, exp.name);
                      loadExperimentIntoBuilder(exp);
                      setValidation(null);
                    }}
                    className={`cursor-pointer rounded border p-2.5 text-xs ${
                      selectedExpId === exp.id
                        ? "border-cyan-500/70 bg-cyan-950/30"
                        : "border-onyx-border bg-onyx-bg/70 hover:border-slate-600"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-semibold text-slate-100">{exp.name}</span>
                      <StatusBadge
                        label={exp.status.toUpperCase()}
                        variant={statusVariant(exp.status)}
                      />
                    </div>
                    <div className="mt-1 flex items-center justify-between font-mono text-[10px] text-slate-400">
                      <span>
                        {exp.id} · v{exp.version}
                      </span>
                      <span>
                        R={exp.repetitions} · seed={exp.seed}
                      </span>
                    </div>
                  </div>
                ))
              )}
            </div>

            {selectedExperiment && versions.length > 0 && (
              <div className="mt-4 border-t border-onyx-border pt-3">
                <div className="text-xs font-semibold text-slate-200">
                  Immutable Version History ({versions.length})
                </div>
                <div className="mt-2 max-h-48 space-y-1.5 overflow-y-auto">
                  {versions.map((v) => (
                    <div
                      key={v.version}
                      className="rounded border border-slate-800 bg-onyx-bg p-2 font-mono text-[10px] text-slate-300"
                    >
                      <div className="flex items-center justify-between">
                        <span className="text-cyan-300">v{v.version}</span>
                        <span className="text-slate-500">{v.sha256.slice(0, 12)}…</span>
                      </div>
                      <div className="text-slate-400">{v.change_note ?? "Snapshot"}</div>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </Panel>

          <div className="lg:col-span-2">
            <Panel
              title={
                selectedExperiment
                  ? `Definition Editor — ${selectedExperiment.id} (v${selectedExperiment.version})`
                  : "New Experiment Definition"
              }
              source="api:/experiments"
              actions={
                selectedExperiment && (
                  <div className="flex flex-wrap items-center gap-1.5">
                    <button
                      type="button"
                      onClick={() => void handleValidate()}
                      className="inline-flex items-center gap-1 rounded border border-emerald-700/70 bg-emerald-950/60 px-2.5 py-1 font-mono text-[11px] text-emerald-200 hover:bg-emerald-900/50"
                    >
                      <CheckCircle2 className="h-3.5 w-3.5" /> Validate
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleDuplicate()}
                      className="inline-flex items-center gap-1 rounded border border-onyx-border bg-onyx-bg px-2.5 py-1 font-mono text-[11px] text-slate-200 hover:bg-onyx-surface"
                    >
                      <Copy className="h-3.5 w-3.5" /> Duplicate
                    </button>
                    <a
                      href={onyxApi.getExperimentExportUrl(selectedExperiment.id, "yaml")}
                      className="inline-flex items-center gap-1 rounded border border-onyx-border bg-onyx-bg px-2.5 py-1 font-mono text-[11px] text-slate-200 hover:bg-onyx-surface"
                    >
                      <Download className="h-3.5 w-3.5" /> YAML
                    </a>
                    <button
                      type="button"
                      onClick={() => void handleDeleteExperiment(selectedExperiment.id)}
                      className="inline-flex items-center gap-1 rounded border border-rose-800/70 bg-rose-950/50 px-2 py-1 font-mono text-[11px] text-rose-200 hover:bg-rose-900/50"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                )
              }
            >
              <div className="space-y-3 text-xs">
                <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                  <label className="space-y-1">
                    <span className="text-slate-300">Experiment Name</span>
                    <input
                      value={draftName}
                      onChange={(e) => setDraftName(e.target.value)}
                      className="w-full rounded border border-onyx-border bg-onyx-bg px-2.5 py-1.5 text-slate-100"
                    />
                  </label>
                  <label className="space-y-1">
                    <span className="text-slate-300">Topology</span>
                    <select
                      value={draftTopologyId || topologies[0]?.id || ""}
                      onChange={(e) => setDraftTopologyId(e.target.value)}
                      className="w-full rounded border border-onyx-border bg-onyx-bg px-2.5 py-1.5 font-mono text-slate-100"
                    >
                      {topologies.map((t) => (
                        <option key={t.id} value={t.id}>
                          {t.name} ({t.tor_backend})
                        </option>
                      ))}
                    </select>
                  </label>
                </div>

                <label className="block space-y-1">
                  <span className="text-slate-300">Objective</span>
                  <textarea
                    rows={2}
                    value={draftObjective}
                    onChange={(e) => setDraftObjective(e.target.value)}
                    className="w-full rounded border border-onyx-border bg-onyx-bg px-2.5 py-1.5 text-slate-100"
                  />
                </label>

                <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
                  <label className="space-y-1">
                    <span className="text-slate-300">Backend</span>
                    <select
                      value={draftBackend}
                      onChange={(e) =>
                        setDraftBackend(e.target.value === "namespaced" ? "namespaced" : "loopback")
                      }
                      className="w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1.5 font-mono text-slate-100"
                    >
                      <option value="loopback">loopback</option>
                      <option value="namespaced">namespaced</option>
                    </select>
                  </label>
                  <label className="space-y-1">
                    <span className="text-slate-300">Profile</span>
                    <select
                      value={draftProfile}
                      onChange={(e) =>
                        setDraftProfile(
                          e.target.value as "lightweight" | "research" | "advanced"
                        )
                      }
                      className="w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1.5 font-mono text-slate-100"
                    >
                      <option value="lightweight">lightweight</option>
                      <option value="research">research</option>
                      <option value="advanced">advanced</option>
                    </select>
                  </label>
                  <label className="space-y-1">
                    <span className="text-slate-300">Repetitions</span>
                    <input
                      type="number"
                      min={1}
                      max={100}
                      value={draftRepetitions}
                      onChange={(e) => setDraftRepetitions(Number(e.target.value))}
                      className="w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1.5 font-mono text-slate-100"
                    />
                  </label>
                  <label className="space-y-1">
                    <span className="text-slate-300">Base Seed</span>
                    <input
                      type="number"
                      min={0}
                      value={draftSeed}
                      onChange={(e) => setDraftSeed(Number(e.target.value))}
                      className="w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1.5 font-mono text-slate-100"
                    />
                  </label>
                </div>

                {/* Phases Builder */}
                <div className="space-y-2 rounded border border-slate-800 bg-onyx-bg/60 p-3">
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-slate-200">
                      Declared Phases ({draftPhases.length})
                    </span>
                    <button
                      type="button"
                      onClick={() =>
                        setDraftPhases((prev) => [
                          ...prev,
                          { ...DEFAULT_PHASE_DRAFT, name: `phase_${prev.length + 1}` },
                        ])
                      }
                      className="inline-flex items-center gap-1 rounded border border-cyan-700/70 bg-cyan-950/60 px-2 py-1 font-mono text-[11px] text-cyan-200"
                    >
                      <Plus className="h-3 w-3" /> Add Phase
                    </button>
                  </div>

                  {draftPhases.map((ph, idx) => (
                    <div
                      key={`${ph.name}-${idx}`}
                      className="grid grid-cols-2 gap-2 rounded border border-slate-800 bg-onyx-panel p-2 md:grid-cols-6"
                    >
                      <label className="space-y-0.5">
                        <span className="text-[10px] text-slate-400">Name</span>
                        <input
                          value={ph.name}
                          onChange={(e) =>
                            setDraftPhases((prev) =>
                              prev.map((item, i) =>
                                i === idx ? { ...item, name: e.target.value } : item
                              )
                            )
                          }
                          className="w-full rounded border border-onyx-border bg-onyx-bg px-1.5 py-1 font-mono text-[11px] text-slate-100"
                        />
                      </label>
                      <label className="space-y-0.5">
                        <span className="text-[10px] text-slate-400">Duration (s)</span>
                        <input
                          type="number"
                          min={5}
                          value={ph.durationSec}
                          onChange={(e) =>
                            setDraftPhases((prev) =>
                              prev.map((item, i) =>
                                i === idx ? { ...item, durationSec: Number(e.target.value) } : item
                              )
                            )
                          }
                          className="w-full rounded border border-onyx-border bg-onyx-bg px-1.5 py-1 font-mono text-[11px] text-slate-100"
                        />
                      </label>
                      <label className="space-y-0.5">
                        <span className="text-[10px] text-slate-400">Delay (ms)</span>
                        <input
                          type="number"
                          min={0}
                          value={ph.delayMsInput}
                          onChange={(e) =>
                            setDraftPhases((prev) =>
                              prev.map((item, i) =>
                                i === idx ? { ...item, delayMsInput: e.target.value } : item
                              )
                            )
                          }
                          className="w-full rounded border border-onyx-border bg-onyx-bg px-1.5 py-1 font-mono text-[11px] text-slate-100"
                        />
                      </label>
                      <label className="space-y-0.5">
                        <span className="text-[10px] text-slate-400">Loss (%)</span>
                        <input
                          type="number"
                          min={0}
                          max={100}
                          step={0.5}
                          value={ph.dropPctInput}
                          onChange={(e) =>
                            setDraftPhases((prev) =>
                              prev.map((item, i) =>
                                i === idx ? { ...item, dropPctInput: e.target.value } : item
                              )
                            )
                          }
                          className="w-full rounded border border-onyx-border bg-onyx-bg px-1.5 py-1 font-mono text-[11px] text-slate-100"
                        />
                      </label>
                      <label className="space-y-0.5">
                        <span className="text-[10px] text-slate-400">Traffic Path</span>
                        <select
                          value={ph.trafficPath}
                          onChange={(e) =>
                            setDraftPhases((prev) =>
                              prev.map((item, i) =>
                                i === idx
                                  ? {
                                      ...item,
                                      trafficPath: e.target.value as PhaseDraft["trafficPath"],
                                    }
                                  : item
                              )
                            )
                          }
                          className="w-full rounded border border-onyx-border bg-onyx-bg px-1.5 py-1 font-mono text-[11px] text-slate-100"
                        >
                          <option value="tor_socks">tor_socks</option>
                          <option value="direct">direct</option>
                          <option value="onion_service">onion_service</option>
                        </select>
                      </label>
                      <div className="flex items-end justify-between gap-1">
                        <label className="flex-1 space-y-0.5">
                          <span className="text-[10px] text-slate-400">Probes</span>
                          <input
                            type="number"
                            min={1}
                            value={ph.probeCount}
                            onChange={(e) =>
                              setDraftPhases((prev) =>
                                prev.map((item, i) =>
                                  i === idx
                                    ? { ...item, probeCount: Number(e.target.value) }
                                    : item
                                )
                              )
                            }
                            className="w-full rounded border border-onyx-border bg-onyx-bg px-1.5 py-1 font-mono text-[11px] text-slate-100"
                          />
                        </label>
                        {draftPhases.length > 1 && (
                          <button
                            type="button"
                            aria-label="Remove phase"
                            onClick={() =>
                              setDraftPhases((prev) => prev.filter((_, i) => i !== idx))
                            }
                            className="rounded border border-rose-800/70 px-1.5 py-1 text-rose-300 hover:bg-rose-950/60"
                          >
                            <Trash2 className="h-3 w-3" />
                          </button>
                        )}
                      </div>
                    </div>
                  ))}
                </div>

                {validation && (
                  <div
                    className={`rounded border p-2.5 ${
                      validation.valid
                        ? "border-emerald-700/70 bg-emerald-950/30 text-emerald-200"
                        : "border-rose-700/70 bg-rose-950/30 text-rose-200"
                    }`}
                  >
                    <div className="font-mono font-semibold">
                      Validation: {validation.valid ? "PASS" : "FAILED"} ({validation.error_count}{" "}
                      error(s), {validation.warning_count} warning(s))
                    </div>
                    {validation.issues.length > 0 && (
                      <ul className="mt-1 list-disc space-y-0.5 pl-4">
                        {validation.issues.map((iss, i) => (
                          <li key={`${iss.code}-${i}`}>
                            [{iss.level.toUpperCase()}] {iss.code}: {iss.message}
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                )}

                <div className="flex flex-wrap items-center justify-between gap-2 border-t border-onyx-border pt-3">
                  <input
                    value={draftChangeNote}
                    onChange={(e) => setDraftChangeNote(e.target.value)}
                    placeholder="Version change note (optional)…"
                    className="min-w-[200px] flex-1 rounded border border-onyx-border bg-onyx-bg px-2.5 py-1.5 font-mono text-xs text-slate-200"
                  />
                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      disabled={savingExp}
                      onClick={() => void handleSaveExperiment(true)}
                      className="inline-flex items-center gap-1.5 rounded border border-onyx-border bg-onyx-bg px-3 py-1.5 font-mono text-xs text-slate-200 hover:bg-onyx-surface"
                    >
                      <Plus className="h-3.5 w-3.5" /> Save as New
                    </button>
                    {selectedExperiment && (
                      <>
                        <button
                          type="button"
                          disabled={savingExp}
                          onClick={() => void handleSaveExperiment(false)}
                          className="inline-flex items-center gap-1.5 rounded border border-cyan-600/80 bg-cyan-950/70 px-3 py-1.5 font-mono text-xs text-cyan-100 hover:bg-cyan-900/60"
                        >
                          <Save className="h-3.5 w-3.5" /> Save v{selectedExperiment.version + 1}
                        </button>
                        <button
                          type="button"
                          disabled={startingRun}
                          onClick={() => void handleStartRuns()}
                          className="inline-flex items-center gap-1.5 rounded border border-emerald-500/80 bg-emerald-950/80 px-3 py-1.5 font-mono text-xs font-semibold text-emerald-100 hover:bg-emerald-900/70"
                        >
                          <Play className="h-3.5 w-3.5" />
                          {startingRun ? "Queueing…" : "Launch Run(s)"}
                        </button>
                      </>
                    )}
                  </div>
                </div>
              </div>
            </Panel>
          </div>
        </div>
      )}

      {/* TAB 3: RUNS & SCHEDULER */}
      {tab === "runs" && (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
          <div className="lg:col-span-2 space-y-4">
            <Panel
              title="Run Launcher & Scheduler Queue"
              subtitle={
                scheduler
                  ? `Profile=${scheduler.profile} · Active=${scheduler.active_count}/${scheduler.max_concurrent} · Queued=${scheduler.queued_count}`
                  : "Experiment scheduler"
              }
              source="api:/runs"
              actions={
                selectedExperiment && (
                  <div className="flex flex-wrap items-center gap-2 text-xs">
                    <input
                      type="number"
                      min={1}
                      max={100}
                      placeholder={`R=${selectedExperiment.repetitions}`}
                      value={runRepsOverride}
                      onChange={(e) => setRunRepsOverride(e.target.value)}
                      className="w-20 rounded border border-onyx-border bg-onyx-bg px-2 py-1 font-mono text-xs text-slate-200"
                    />
                    <input
                      type="number"
                      min={0}
                      placeholder={`Seed=${selectedExperiment.seed}`}
                      value={runSeedOverride}
                      onChange={(e) => setRunSeedOverride(e.target.value)}
                      className="w-28 rounded border border-onyx-border bg-onyx-bg px-2 py-1 font-mono text-xs text-slate-200"
                    />
                    <button
                      type="button"
                      disabled={startingRun}
                      onClick={() => void handleStartRuns()}
                      className="inline-flex items-center gap-1 rounded border border-emerald-500/70 bg-emerald-950/70 px-3 py-1 font-mono text-xs text-emerald-100 hover:bg-emerald-900/60"
                    >
                      <Play className="h-3.5 w-3.5" /> Run {selectedExperiment.name.slice(0, 18)}
                    </button>
                  </div>
                )
              }
            >
              <div className="max-h-[460px] space-y-2 overflow-y-auto">
                {runs.length === 0 ? (
                  <p className="text-xs text-slate-500">
                    No runs executed yet. Select an experiment and launch repetitions.
                  </p>
                ) : (
                  runs.map((r) => (
                    <div
                      key={r.id}
                      onClick={() => {
                        setSelectedRunId(r.id);
                        setActiveRun(r.id, r.current_phase ?? null);
                      }}
                      className={`cursor-pointer rounded border p-3 text-xs ${
                        selectedRunId === r.id
                          ? "border-cyan-500/70 bg-cyan-950/30"
                          : "border-onyx-border bg-onyx-bg/70 hover:border-slate-600"
                      }`}
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <span className="font-mono font-semibold text-slate-100">{r.id}</span>
                          <StatusBadge
                            label={r.status.toUpperCase()}
                            variant={statusVariant(r.status)}
                          />
                          {r.current_phase && (
                            <span className="font-mono text-[10px] text-cyan-300">
                              phase={r.current_phase}
                            </span>
                          )}
                        </div>
                        <div className="flex items-center gap-1.5">
                          {(r.status === "queued" ||
                            r.status === "running" ||
                            r.status === "deploying") && (
                            <button
                              type="button"
                              onClick={(e) => {
                                e.stopPropagation();
                                void handleStopRun(r.id);
                              }}
                              className="inline-flex items-center gap-1 rounded border border-rose-700/70 bg-rose-950/60 px-2 py-0.5 font-mono text-[10px] text-rose-200"
                            >
                              <Square className="h-3 w-3" /> Stop
                            </button>
                          )}
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              void handleRerun(r.id);
                            }}
                            className="inline-flex items-center gap-1 rounded border border-onyx-border bg-onyx-bg px-2 py-0.5 font-mono text-[10px] text-slate-200 hover:bg-onyx-surface"
                          >
                            <RotateCcw className="h-3 w-3" /> Re-run
                          </button>
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              void handleLoadPlayback(r.id);
                            }}
                            className="inline-flex items-center gap-1 rounded border border-cyan-700/70 bg-cyan-950/60 px-2 py-0.5 font-mono text-[10px] text-cyan-200"
                          >
                            <History className="h-3 w-3" /> Playback
                          </button>
                        </div>
                      </div>
                      <div className="mt-1.5 flex flex-wrap items-center gap-4 font-mono text-[10px] text-slate-400">
                        <span>
                          exp={r.experiment_id} v{r.experiment_version}
                        </span>
                        <span>
                          rep={r.repetition}/{r.total_repetitions}
                        </span>
                        <span>seed={r.seed}</span>
                        <span>cleanup={r.cleanup_status}</span>
                        {r.parent_run_id && <span>parent={r.parent_run_id}</span>}
                      </div>
                    </div>
                  ))
                )}
              </div>
            </Panel>
          </div>

          <Panel
            title={selectedRun ? `Run Inspector — ${selectedRun.id}` : "Run Inspector"}
            source="api:/runs/{id}"
          >
            {selectedRun ? (
              <div className="space-y-3 text-xs">
                <div className="grid grid-cols-2 gap-2 rounded border border-slate-800 bg-onyx-bg p-2 font-mono text-[11px]">
                  <div>Status: {selectedRun.status}</div>
                  <div>Seed: {selectedRun.seed}</div>
                  <div>Repetition: {selectedRun.repetition}</div>
                  <div>Cleanup: {selectedRun.cleanup_status}</div>
                </div>
                {selectedRun.error && (
                  <div className="rounded border border-rose-700/60 bg-rose-950/40 p-2 font-mono text-[11px] text-rose-200">
                    {selectedRun.error}
                  </div>
                )}
                <div>
                  <div className="mb-1 font-semibold text-slate-200">Environment Snapshot</div>
                  <div className="grid grid-cols-2 gap-1.5 rounded border border-slate-800 bg-onyx-bg p-2 font-mono text-[10px]">
                    {Object.entries((selectedRun.environment ?? {}) as Record<string, unknown>).map(
                      ([k, v]) => (
                        <div key={k} className="truncate">
                          <span className="text-slate-400">{k}:</span>{" "}
                          <span className="text-cyan-200">
                            {typeof v === "object" && v !== null ? JSON.stringify(v) : String(v ?? "—")}
                          </span>
                        </div>
                      )
                    )}
                  </div>
                </div>
                <div>
                  <div className="mb-1 font-semibold text-slate-200">
                    Phase Windows ({selectedRun.phase_windows.length})
                  </div>
                  <div className="max-h-40 overflow-auto rounded border border-slate-800 bg-onyx-bg">
                    <table className="w-full text-left font-mono text-[10px]">
                      <thead className="border-b border-slate-800 text-slate-400">
                        <tr>
                          <th className="px-2 py-1">Phase</th>
                          <th className="px-2 py-1">Start</th>
                          <th className="px-2 py-1">End</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-800/60 text-slate-200">
                        {selectedRun.phase_windows.map((pw, idx) => {
                          const rec = pw as Record<string, unknown>;
                          return (
                            <tr key={idx}>
                              <td className="px-2 py-1 text-cyan-300">{String(rec.phase ?? rec.name ?? `#${idx + 1}`)}</td>
                              <td className="px-2 py-1">{String(rec.started_at ?? rec.start ?? "—").slice(11, 19)}</td>
                              <td className="px-2 py-1">{String(rec.ended_at ?? rec.end ?? "—").slice(11, 19)}</td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                </div>
                <div>
                  <div className="mb-1 font-semibold text-slate-200">Run Summary Metrics</div>
                  <div className="grid grid-cols-2 gap-1.5 rounded border border-slate-800 bg-onyx-bg p-2 font-mono text-[10px]">
                    {Object.entries((selectedRun.summary ?? {}) as Record<string, unknown>).map(
                      ([k, v]) => (
                        <div key={k} className="truncate">
                          <span className="text-slate-400">{k}:</span>{" "}
                          <span className="text-emerald-300">
                            {typeof v === "object" && v !== null ? JSON.stringify(v) : String(v ?? "—")}
                          </span>
                        </div>
                      )
                    )}
                  </div>
                </div>
              </div>
            ) : (
              <p className="text-xs text-slate-500">Select a run to inspect its snapshot.</p>
            )}
          </Panel>
        </div>
      )}

      {/* TAB 4: RECORDED PLAYBACK */}
      {tab === "playback" && (
        <Panel
          title={
            playback
              ? `Recorded Timeline Playback — ${playback.experiment_name} (${playback.run_id})`
              : "Recorded Timeline Playback"
          }
          subtitle="Reproduces the exact stored event and measurement timeline without touching live infrastructure"
          source="api:/runs/{id}/playback"
          actions={
            <div className="flex items-center gap-2 text-xs">
              <select
                aria-label="Select run for playback"
                value={playback?.run_id ?? selectedRunId}
                onChange={(e) => {
                  if (e.target.value) void handleLoadPlayback(e.target.value);
                }}
                className="rounded border border-onyx-border bg-onyx-bg px-2 py-1 font-mono text-xs text-slate-200"
              >
                <option value="">Choose recorded run…</option>
                {runs.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.id} (rep {r.repetition} · {r.status})
                  </option>
                ))}
              </select>
            </div>
          }
        >
          {playbackLoading ? (
            <p className="text-xs text-slate-400">Loading recorded playback timeline…</p>
          ) : playback ? (
            <div className="space-y-4">
              {/* Scrubber Controls */}
              <div className="rounded border border-slate-800 bg-onyx-bg p-3">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      onClick={() => setPlaybackPlaying((p) => !p)}
                      className="inline-flex items-center gap-1.5 rounded border border-cyan-600/80 bg-cyan-950/70 px-3 py-1.5 font-mono text-xs text-cyan-100"
                    >
                      {playbackPlaying ? (
                        <>
                          <Pause className="h-3.5 w-3.5" /> Pause
                        </>
                      ) : (
                        <>
                          <Play className="h-3.5 w-3.5" /> Play
                        </>
                      )}
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setPlaybackPlaying(false);
                        setPlaybackTimeMs(0);
                        setStorePlaybackTime(0);
                      }}
                      className="rounded border border-onyx-border bg-onyx-surface px-2.5 py-1.5 font-mono text-xs text-slate-300"
                    >
                      Reset
                    </button>
                    <select
                      aria-label="Playback speed"
                      value={playbackSpeed}
                      onChange={(e) => setPlaybackSpeed(Number(e.target.value))}
                      className="rounded border border-onyx-border bg-onyx-surface px-2 py-1.5 font-mono text-xs text-slate-200"
                    >
                      <option value={1}>1x</option>
                      <option value={2}>2x</option>
                      <option value={5}>5x</option>
                    </select>
                  </div>
                  <div className="font-mono text-xs text-cyan-300">
                    t = {(playbackTimeMs / 1000).toFixed(2)}s /{" "}
                    {(playback.duration_ms / 1000).toFixed(2)}s ·{" "}
                    {playbackEventsAtCursor.length}/{playback.event_count} events
                  </div>
                </div>
                <input
                  type="range"
                  aria-label="Playback timeline scrubber"
                  min={0}
                  max={Math.max(100, Math.ceil(playback.duration_ms))}
                  value={Math.min(playbackTimeMs, Math.max(100, Math.ceil(playback.duration_ms)))}
                  onChange={(e) => {
                    const v = Number(e.target.value);
                    setPlaybackTimeMs(v);
                    setStorePlaybackTime(v);
                  }}
                  className="mt-3 w-full accent-cyan-400"
                />
                {activeKeyframe && (
                  <div className="mt-2 flex flex-wrap items-center gap-3 font-mono text-[11px] text-slate-300">
                    <span>Phase: {String(activeKeyframe.phase ?? "—")}</span>
                    <span>Last Keyframe: {String(activeKeyframe.event_type ?? "—")}</span>
                    <span>
                      Active Link Conditions:{" "}
                      {Object.keys(
                        (activeKeyframe.active_conditions as Record<string, unknown>) ?? {}
                      ).length}
                    </span>
                  </div>
                )}
              </div>

              <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
                <div className="rounded border border-slate-800 bg-onyx-bg p-3">
                  <div className="mb-2 flex items-center justify-between">
                    <span className="text-xs font-semibold text-slate-200">
                      Recorded Measurement Series
                    </span>
                    <select
                      aria-label="Playback metric series"
                      value={selectedMetricSeries}
                      onChange={(e) => setSelectedMetricSeries(e.target.value)}
                      className="rounded border border-onyx-border bg-onyx-surface px-2 py-1 font-mono text-[11px] text-slate-200"
                    >
                      {Object.keys(playback.series_by_metric ?? {}).map((m) => (
                        <option key={m} value={m}>
                          {m}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div className="h-56 w-full">
                    {playbackChartData.length > 0 ? (
                      <ResponsiveContainer width="100%" height="100%">
                        <LineChart data={playbackChartData}>
                          <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                          <XAxis dataKey="t_s" stroke="#94a3b8" fontSize={10} />
                          <YAxis stroke="#94a3b8" fontSize={10} />
                          <Tooltip
                            contentStyle={{
                              backgroundColor: "#0f172a",
                              border: "1px solid #334155",
                              fontSize: "11px",
                            }}
                          />
                          <Line
                            type="monotone"
                            dataKey="value"
                            stroke="#22d3ee"
                            strokeWidth={2}
                            dot={{ r: 3 }}
                          />
                        </LineChart>
                      </ResponsiveContainer>
                    ) : (
                      <div className="flex h-full items-center justify-center text-xs text-slate-500">
                        Advance scrubber to replay recorded measurements.
                      </div>
                    )}
                  </div>
                </div>

                <div className="rounded border border-slate-800 bg-onyx-bg p-3">
                  <div className="mb-2 text-xs font-semibold text-slate-200">
                    Replayed Event Stream ({playbackEventsAtCursor.length})
                  </div>
                  <div className="max-h-56 space-y-1.5 overflow-y-auto font-mono text-[11px]">
                    {playbackEventsAtCursor.slice(-30).reverse().map((ev, idx) => (
                      <div
                        key={`${String(ev.seq)}-${idx}`}
                        className="flex items-center justify-between gap-2 rounded border border-slate-800/80 bg-onyx-panel px-2 py-1"
                      >
                        <span className="truncate text-slate-200">
                          #{String(ev.seq)} {String(ev.event_type)}
                        </span>
                        <span className="shrink-0 text-cyan-300">
                          {(Number(ev.t_ms ?? 0) / 1000).toFixed(2)}s
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            </div>
          ) : (
            <p className="text-xs text-slate-500">
              Select a recorded run from the selector above or from the Runs tab to inspect its
              deterministic playback timeline.
            </p>
          )}
        </Panel>
      )}

      {/* TAB 5: RUN COMPARISONS */}
      {tab === "comparisons" && (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
          <Panel title="Create Multi-Run Comparison" source="api:/comparisons">
            <div className="space-y-3 text-xs">
              <label className="block space-y-1">
                <span className="text-slate-300">Comparison Name</span>
                <input
                  value={compareName}
                  onChange={(e) => setCompareName(e.target.value)}
                  placeholder="e.g. S06 Rep 1 vs Rep 2"
                  className="w-full rounded border border-onyx-border bg-onyx-bg px-2.5 py-1.5 text-slate-100"
                />
              </label>
              <label className="block space-y-1">
                <span className="text-slate-300">Bootstrap Seed</span>
                <input
                  type="number"
                  value={compareSeed}
                  onChange={(e) => setCompareSeed(Number(e.target.value))}
                  className="w-full rounded border border-onyx-border bg-onyx-bg px-2.5 py-1.5 font-mono text-slate-100"
                />
              </label>
              <div>
                <div className="mb-1 flex items-center justify-between text-slate-300">
                  <span>Select 2+ Runs ({compareRunIds.length} selected)</span>
                  {compareRunIds.length > 0 && (
                    <button
                      type="button"
                      onClick={() => setCompareRunIds([])}
                      className="font-mono text-[10px] text-slate-400 underline hover:text-slate-200"
                    >
                      Clear
                    </button>
                  )}
                </div>
                <div
                  data-testid="comparison-run-groups"
                  className="max-h-64 space-y-2 overflow-y-auto rounded border border-slate-800 bg-onyx-bg p-2"
                >
                  {groupedComparisonRuns.length === 0 ? (
                    <div className="py-3 text-center font-mono text-[11px] text-slate-500">
                      No runs recorded yet.
                    </div>
                  ) : (
                    groupedComparisonRuns.map((group) => {
                      const groupIds = group.runs.map((r) => r.id);
                      const allGroupSelected =
                        groupIds.length > 0 && groupIds.every((id) => compareRunIds.includes(id));
                      return (
                        <div
                          key={group.groupKey}
                          data-testid={`comparison-group-${group.groupKey}`}
                          className="rounded border border-slate-800/80 bg-onyx-panel/50 p-1.5"
                        >
                          <div className="mb-1 flex items-center justify-between gap-2 border-b border-slate-800/70 pb-1">
                            <span
                              className="truncate font-mono text-[10px] font-semibold uppercase tracking-wide text-cyan-300"
                              title={group.scenarioLabel}
                            >
                              {group.scenarioLabel}
                            </span>
                            <button
                              type="button"
                              onClick={() =>
                                setCompareRunIds((prev) =>
                                  allGroupSelected
                                    ? prev.filter((id) => !groupIds.includes(id))
                                    : Array.from(new Set([...prev, ...groupIds]))
                                )
                              }
                              className="shrink-0 font-mono text-[10px] text-slate-400 hover:text-cyan-200"
                            >
                              {allGroupSelected ? "Unselect" : `Select ${group.runs.length}`}
                            </button>
                          </div>
                          <div className="space-y-0.5">
                            {group.runs.map((r) => {
                              const checked = compareRunIds.includes(r.id);
                              const repLabel = `Rep ${r.repetition}${
                                r.total_repetitions > 1 ? `/${r.total_repetitions}` : ""
                              }`;
                              return (
                                <label
                                  key={r.id}
                                  className="flex cursor-pointer items-center justify-between gap-2 rounded px-1.5 py-1 hover:bg-onyx-surface"
                                >
                                  <span className="flex min-w-0 items-center gap-2 font-mono text-[11px] text-slate-200">
                                    <input
                                      type="checkbox"
                                      checked={checked}
                                      onChange={(e) =>
                                        setCompareRunIds((prev) =>
                                          e.target.checked
                                            ? [...prev, r.id]
                                            : prev.filter((id) => id !== r.id)
                                        )
                                      }
                                    />
                                    <span className="rounded bg-slate-800/90 px-1 py-0.5 text-[10px] font-semibold text-cyan-200">
                                      {repLabel}
                                    </span>
                                    <span className="truncate text-slate-300" title={r.id}>
                                      {r.id}
                                    </span>
                                  </span>
                                  <StatusBadge label={r.status} variant={statusVariant(r.status)} />
                                </label>
                              );
                            })}
                          </div>
                        </div>
                      );
                    })
                  )}
                </div>
              </div>
              <button
                type="button"
                disabled={creatingComparison || compareRunIds.length < 2}
                onClick={() => void handleCreateComparison()}
                className="inline-flex w-full items-center justify-center gap-1.5 rounded border border-cyan-500/80 bg-cyan-950/70 px-3 py-2 font-mono text-xs font-semibold text-cyan-100 hover:bg-cyan-900/60 disabled:opacity-50"
              >
                <GitCompare className="h-3.5 w-3.5" />
                {creatingComparison ? "Computing…" : "Compare Selected Runs"}
              </button>
            </div>
          </Panel>

          <div className="lg:col-span-2 space-y-4">
            <Panel
              title={
                selectedComparison
                  ? `Statistical Comparison — ${selectedComparison.name}`
                  : "Statistical Comparisons"
              }
              source="api:/comparisons"
              actions={
                comparisons.length > 0 && (
                  <select
                    aria-label="Select comparison"
                    value={selectedComparison?.id ?? ""}
                    onChange={(e) => setSelectedComparisonId(e.target.value)}
                    className="rounded border border-onyx-border bg-onyx-bg px-2 py-1 font-mono text-xs text-slate-200"
                  >
                    {comparisons.map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.name} ({c.id})
                      </option>
                    ))}
                  </select>
                )
              }
            >
              {selectedComparison ? (
                <div className="space-y-4 text-xs">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <ProvenanceBadge mode="inferred" />
                      <span className="font-mono text-slate-400">
                        Runs: {selectedComparison.run_ids.join(", ")} · Seed:{" "}
                        {selectedComparison.seed}
                      </span>
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                      <button
                        type="button"
                        data-testid="toggle-hide-stats-columns"
                        aria-pressed={hideStatsColumns}
                        onClick={() => setHideStatsColumns((v) => !v)}
                        className={`inline-flex items-center gap-1 rounded border px-2 py-0.5 font-mono text-[10px] font-semibold transition ${
                          hideStatsColumns
                            ? "border-emerald-500/80 bg-emerald-950/70 text-emerald-200 hover:bg-emerald-900/70"
                            : "border-slate-700 bg-slate-900 text-slate-300 hover:border-cyan-500/70 hover:text-cyan-200"
                        }`}
                      >
                        {hideStatsColumns ? (
                          <Eye className="h-3 w-3" />
                        ) : (
                          <EyeOff className="h-3 w-3" />
                        )}
                        {hideStatsColumns ? "Show Stats Columns" : "Hide Stats Columns"}
                      </button>
                      <button
                        type="button"
                        onClick={() => navigateWithContext("reports")}
                        className="rounded border border-cyan-600/70 bg-cyan-950/60 px-2 py-0.5 font-mono text-[10px] text-cyan-200 hover:bg-cyan-900"
                      >
                        Export in Reports →
                      </button>
                    </div>
                  </div>

                  {comparisonChartData.length > 0 && (
                    <div className="h-56 w-full rounded border border-slate-800 bg-onyx-bg p-2">
                      <ResponsiveContainer width="100%" height="100%" minWidth={0}>
                        <BarChart data={comparisonChartData}>
                          <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                          <XAxis dataKey="label" stroke="#94a3b8" fontSize={10} />
                          <YAxis stroke="#94a3b8" fontSize={10} />
                          <Tooltip
                            contentStyle={{
                              backgroundColor: "#0f172a",
                              border: "1px solid #334155",
                              color: "#e2e8f0",
                              fontSize: "11px",
                            }}
                          />
                          <Legend />
                          <Bar dataKey="mean_a" name="Run A Mean" fill="#22d3ee" />
                          <Bar dataKey="mean_b" name="Run B Mean" fill="#a855f7" />
                        </BarChart>
                      </ResponsiveContainer>
                    </div>
                  )}

                  {comparisonPlainSummary && (
                    <div
                      data-testid="comparison-plain-summary"
                      className="rounded border border-cyan-800/60 bg-cyan-950/30 px-3 py-2 text-xs text-slate-100"
                    >
                      <span className="mr-1.5 font-mono text-[10px] font-semibold uppercase tracking-wider text-cyan-300">
                        Summary
                      </span>
                      <span>{comparisonPlainSummary}</span>
                    </div>
                  )}

                  <div className="overflow-x-auto">
                    <table className="w-full text-left font-mono text-[11px]">
                      <thead className="border-b border-onyx-border text-slate-400">
                        <tr>
                          <th className="py-1.5 pr-3">Metric</th>
                          <th className="py-1.5 pr-3">Run A vs B</th>
                          <th className="py-1.5 pr-3">Delta Mean</th>
                          {!hideStatsColumns && <th className="py-1.5 pr-3">Cliff&apos;s d</th>}
                          {!hideStatsColumns && <th className="py-1.5 pr-3">Cohen&apos;s d</th>}
                          {!hideStatsColumns && <th className="py-1.5 pr-3">Holm Adj. p</th>}
                          <th className="py-1.5 pr-3">Verdict</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-800/70">
                        {(
                          ((selectedComparison.result as Record<string, unknown>).pairwise as
                            | Array<Record<string, unknown>>
                            | undefined) ?? []
                        ).map((row, idx) => {
                          const pVal =
                            typeof row.holm_adjusted_p === "number" ? row.holm_adjusted_p : null;
                          return (
                            <tr key={`${String(row.metric)}-${idx}`} className="text-slate-200">
                              <td className="py-1.5 pr-3 font-semibold text-cyan-300">
                                {String(row.metric)}
                              </td>
                              <td className="py-1.5 pr-3">
                                {String(row.run_a).slice(-6)} vs {String(row.run_b).slice(-6)}
                              </td>
                              <td className="py-1.5 pr-3">
                                {typeof row.delta_mean === "number"
                                  ? row.delta_mean.toFixed(3)
                                  : "—"}
                              </td>
                              {!hideStatsColumns && (
                                <td className="py-1.5 pr-3">
                                  {typeof row.cliffs_delta === "number"
                                    ? row.cliffs_delta.toFixed(3)
                                    : "—"}
                                </td>
                              )}
                              {!hideStatsColumns && (
                                <td className="py-1.5 pr-3">
                                  {typeof row.cohens_d === "number" ? row.cohens_d.toFixed(3) : "—"}
                                </td>
                              )}
                              {!hideStatsColumns && (
                                <td className="py-1.5 pr-3">
                                  {pVal !== null ? pVal.toFixed(4) : "—"}
                                </td>
                              )}
                              <td className="py-1.5 pr-3">
                                <StatusBadge
                                  variant={pVal !== null && pVal < 0.05 ? "ok" : "info"}
                                  label={pVal !== null && pVal < 0.05 ? "SIGNIFICANT" : "NS"}
                                />
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                </div>
              ) : (
                <p className="text-xs text-slate-500">
                  No comparisons yet. Select 2 or more runs on the left to compare them.
                </p>
              )}
            </Panel>
          </div>
        </div>
      )}
    </div>
  );
}
