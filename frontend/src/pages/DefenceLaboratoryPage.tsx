import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { ProvenanceBadge } from "../components/ProvenanceBadge";
import { MetricTile, Panel, StatusBadge, type StatusVariant } from "../components/ui";
import {
  CircuitPaddingControls,
  CircuitPaddingTelemetryCharts,
  FailureImpactPanel,
  TunnelAttackSuitePanel,
  OnionPowControls,
  OnionPowTelemetryCharts,
} from "../features/geo-lab";
import { onyxApi } from "../services/api";
import { useEventStore } from "../stores/eventStore";
import { useGeoStore } from "../stores/geoStore";
import { useSystemStore } from "../stores/systemStore";
import { useTopologyStore } from "../stores/topologyStore";
import { useTorStore } from "../stores/torStore";
import { useUiStore } from "../stores/uiStore";
import type {
  ComparisonTemplateItem,
  ConfigAuditResponse,
  DefenceCatalogueItem,
  DefenceComparisonResponse,
  DefenceRecordResponse,
  RelayHealthResponse,
} from "../types/api";

type DefenceTab = "isolation" | "padding-cover" | "shaping-dos" | "audit-health" | "comparison";

function originBadge(origin: string): { label: string; variant: StatusVariant } {
  if (origin === "tor_native") return { label: "TOR-NATIVE", variant: "ok" };
  if (origin === "network_level") return { label: "NETWORK-LEVEL", variant: "info" };
  return { label: "ONYX-IMPLEMENTED", variant: "warning" };
}

function statusVariant(status: string): StatusVariant {
  if (status === "active") return "ok";
  if (status === "deactivated") return "stopped";
  if (status === "completed") return "ok";
  if (status === "failed") return "failed";
  return "info";
}

function verdictVariant(verdict: string): StatusVariant {
  if (verdict === "hypothesis_supported") return "ok";
  if (verdict === "regression") return "failed";
  return "warning";
}

function fmtNum(val: unknown, digits = 2): string {
  if (typeof val !== "number" || !Number.isFinite(val)) return "—";
  return val.toFixed(digits);
}

function fmtCi(ci: unknown, digits = 2): string {
  if (!Array.isArray(ci) || ci.length !== 2) return "—";
  const lo = ci[0];
  const hi = ci[1];
  if (typeof lo !== "number" || typeof hi !== "number") return "—";
  return `[${lo.toFixed(digits)}, ${hi.toFixed(digits)}]`;
}

export function DefenceLaboratoryPage() {
  const auth = useSystemStore((s) => s.auth);
  const setAuthModalOpen = useUiStore((s) => s.setAuthModalOpen);
  const selectedNodeId = useUiStore((s) => s.selectedNodeId);
  const activeDeployment = useTorStore((s) => s.activeDeployment);
  const loadDeployments = useTorStore((s) => s.loadDeployments);
  const activeTopologyId = useTopologyStore((s) => s.activeTopologyId);
  const geoLoaded = useGeoStore((s) => s.loaded);
  const loadGeoState = useGeoStore((s) => s.loadGeoState);
  const onionPow = useGeoStore((s) => s.onionPow);
  const circuitPadding = useGeoStore((s) => s.circuitPadding);
  const events = useEventStore((s) => s.events);
  const lastDefenceSeq = useMemo(() => {
    for (let i = events.length - 1; i >= 0; i -= 1) {
      if (events[i].category === "defence") return events[i].seq;
    }
    return 0;
  }, [events]);
  const loadInFlightRef = useRef(false);

  const [tab, setTab] = useState<DefenceTab>("isolation");
  const [catalogue, setCatalogue] = useState<DefenceCatalogueItem[]>([]);
  const [templates, setTemplates] = useState<ComparisonTemplateItem[]>([]);
  const [powSupported, setPowSupported] = useState<boolean>(false);
  const [powReason, setPowReason] = useState<string>("");
  const [defences, setDefences] = useState<DefenceRecordResponse[]>([]);
  const [selectedDefenceId, setSelectedDefenceId] = useState<string>("");
  const [comparisons, setComparisons] = useState<DefenceComparisonResponse[]>([]);
  const [selectedComparisonId, setSelectedComparisonId] = useState<string>("");
  const [auditReport, setAuditReport] = useState<ConfigAuditResponse | null>(null);
  const [healthReport, setHealthReport] = useState<RelayHealthResponse | null>(null);

  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Tab 1: Node Isolation (S24)
  const [isoTarget, setIsoTarget] = useState("");
  const [isoMethod, setIsoMethod] = useState<
    "network" | "process" | "authority" | "authority_bad_exit"
  >("network");
  const [isoHypothesis, setIsoHypothesis] = useState("");
  const [isoRecoveryWindowS, setIsoRecoveryWindowS] = useState("25");
  const [isoConsensusTimeoutS, setIsoConsensusTimeoutS] = useState("40");

  // Tab 2: Tor Padding & ONYX Cover Traffic (S25)
  const [padClient, setPadClient] = useState("");
  const [padConnMode, setPadConnMode] = useState<"auto" | "1" | "0">("1");
  const [padReduced, setPadReduced] = useState(false);
  const [padCircuit, setPadCircuit] = useState(true);

  const [covClient, setCovClient] = useState("");
  const [covPattern, setCovPattern] = useState<"constant_rate" | "burst_masking">("constant_rate");
  const [covRateRps, setCovRateRps] = useState("2.0");
  const [covPayloadBytes, setCovPayloadBytes] = useState("16384");
  const [covSeed, setCovSeed] = useState("4242");
  const [covMeasureS, setCovMeasureS] = useState("2.5");

  // Tab 3: Shaping (S26) & DoS Defences (S23)
  const [shpTarget, setShpTarget] = useState("");
  const [shpRateKbit, setShpRateKbit] = useState("2000");
  const [shpDelayMs, setShpDelayMs] = useState("20");
  const [shpJitterMs, setShpJitterMs] = useState("10");
  const [shpJitterDist, setShpJitterDist] = useState<"normal" | "uniform" | "pareto">("normal");

  const [dosTarget, setDosTarget] = useState("");
  const [dosConnEnabled, setDosConnEnabled] = useState(true);
  const [dosConnMax, setDosConnMax] = useState("50");
  const [dosCircEnabled, setDosCircEnabled] = useState(true);
  const [dosCircRate, setDosCircRate] = useState("25");
  const [dosBwRateKbit, setDosBwRateKbit] = useState("5000");
  const [dosBwBurstKbit, setDosBwBurstKbit] = useState("10000");
  const [dosHsIntro, setDosHsIntro] = useState(false);
  const [dosHsPow, setDosHsPow] = useState(false);
  const [dosTcRateKbit, setDosTcRateKbit] = useState("");

  // Tab 5: S29 Attack-vs-Defence Comparison
  const [cmpTemplate, setCmpTemplate] = useState<
    | "s22_selective_drop_vs_isolation"
    | "traffic_analysis_vs_cover_traffic"
    | "traffic_analysis_vs_shaping"
    | "s23_exhaustion_vs_dos_defense"
  >("s22_selective_drop_vs_isolation");
  const [cmpReps, setCmpReps] = useState("5");
  const [cmpSeed, setCmpSeed] = useState("42");
  const [cmpIncludeDefOnly, setCmpIncludeDefOnly] = useState(true);
  const [cmpTrialsPerRep, setCmpTrialsPerRep] = useState("3");
  const [cmpTarget, setCmpTarget] = useState("");
  const [cmpHypMetric, setCmpHypMetric] = useState("failure_rate_pct");
  const [cmpHypDirection, setCmpHypDirection] = useState<"decrease" | "increase">("decrease");
  const [cmpHypMinDelta, setCmpHypMinDelta] = useState("15");
  const [cmpHypAlpha, setCmpHypAlpha] = useState("0.05");

  const deployedNodes = useMemo(() => activeDeployment?.nodes ?? [], [activeDeployment]);
  const relayNodes = useMemo(
    () =>
      deployedNodes.filter((n) =>
        ["guard_relay", "middle_relay", "exit_relay", "bridge"].includes(n.kind)
      ),
    [deployedNodes]
  );
  const clientNodes = useMemo(
    () => deployedNodes.filter((n) => n.kind === "tor_client"),
    [deployedNodes]
  );
  const isNamespaced = activeDeployment?.tor_backend === "namespaced";

  const defaultIsoTarget = useMemo(() => {
    const preferred =
      relayNodes.find((n) => n.kind === "guard_relay" || n.kind === "middle_relay") ??
      relayNodes[0];
    return preferred?.node_id ?? "";
  }, [relayNodes]);
  const defaultDosTarget = relayNodes[0]?.node_id ?? "";
  const defaultClientTarget = clientNodes[0]?.node_id ?? "";

  const effectiveIsoTarget = isoTarget || selectedNodeId || defaultIsoTarget;
  const effectiveDosTarget = dosTarget || selectedNodeId || defaultDosTarget;
  const effectivePadClient = padClient || defaultClientTarget;
  const effectiveCovClient = covClient || defaultClientTarget;
  const effectiveShpTarget = shpTarget || selectedNodeId || defaultClientTarget || defaultIsoTarget;

  const selectedDefence = useMemo(
    () => defences.find((d) => d.id === selectedDefenceId) ?? defences[0] ?? null,
    [defences, selectedDefenceId]
  );
  const selectedComparison = useMemo(
    () => comparisons.find((c) => c.id === selectedComparisonId) ?? comparisons[0] ?? null,
    [comparisons, selectedComparisonId]
  );
  const activeCount = useMemo(
    () => defences.filter((d) => d.status === "active").length,
    [defences]
  );

  const activeDeploymentId = activeDeployment?.id ?? null;

  const loadAll = useCallback(async () => {
    if (loadInFlightRef.current) return;
    loadInFlightRef.current = true;
    try {
      const [catRes, defRes, cmpRes] = await Promise.all([
        onyxApi.getDefenceCatalogue(),
        onyxApi.listDefences({ limit: 100 }),
        onyxApi.listDefenceComparisons({ limit: 30 }),
      ]);
      setCatalogue(catRes.defences);
      setTemplates(catRes.comparison_templates);
      setPowSupported(catRes.tor_pow_supported);
      setPowReason(catRes.tor_pow_reason);
      setDefences(defRes.defences);
      setComparisons(cmpRes.comparisons);
      setSelectedDefenceId((prev) => prev || defRes.defences[0]?.id || "");
      setSelectedComparisonId((prev) => prev || cmpRes.comparisons[0]?.id || "");
      if (activeDeploymentId) {
        try {
          const hRes = await onyxApi.getRelayHealth(activeDeploymentId);
          setHealthReport(hRes);
        } catch {
          // Deployment may still be starting
        }
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load Defence Laboratory data.");
    } finally {
      loadInFlightRef.current = false;
    }
  }, [activeDeploymentId]);

  useEffect(() => {
    let active = true;
    const delayMs = lastDefenceSeq > 0 ? 400 : 0;
    const timer = window.setTimeout(() => {
      if (active) {
        void loadAll();
      }
    }, delayMs);
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [loadAll, lastDefenceSeq]);

  const handleSelectComparisonTemplate = (
    nextKind:
      | "s22_selective_drop_vs_isolation"
      | "traffic_analysis_vs_cover_traffic"
      | "traffic_analysis_vs_shaping"
      | "s23_exhaustion_vs_dos_defense"
  ) => {
    setCmpTemplate(nextKind);
    const t = templates.find((item) => item.template_kind === nextKind);
    if (!t || !t.default_hypothesis) return;
    const h = t.default_hypothesis as Record<string, unknown>;
    if (typeof h.metric === "string") setCmpHypMetric(h.metric);
    if (h.direction === "decrease" || h.direction === "increase") setCmpHypDirection(h.direction);
    if (typeof h.min_effect_delta === "number") setCmpHypMinDelta(String(h.min_effect_delta));
    if (typeof h.alpha === "number") setCmpHypAlpha(String(h.alpha));
  };

  const requireAuth = () => {
    if (!auth?.authenticated && auth?.auth_mode !== "local") {
      setAuthModalOpen(true);
      setError("Operator authentication required to activate or audit defences.");
      return false;
    }
    return true;
  };

  const handleActivateIsolation = async () => {
    if (!requireAuth() || !activeDeployment) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const rec = await onyxApi.activateDefence({
        kind: "node_isolation",
        deployment_id: activeDeployment.id,
        target_node_ids: effectiveIsoTarget ? [effectiveIsoTarget] : [],
        hypothesis: isoHypothesis.trim() || undefined,
        phase: "defence",
        config: {
          method: isoMethod,
          recovery_window_s: Number(isoRecoveryWindowS) || 25,
          consensus_timeout_s: Number(isoConsensusTimeoutS) || 40,
        },
      });
      setDefences((prev) => [rec, ...prev.filter((d) => d.id !== rec.id)]);
      setSelectedDefenceId(rec.id);
      setNotice(`Activated ${rec.name} (${rec.id}).`);
      void loadDeployments();
      void loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Node isolation activation failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleActivateTorPadding = async () => {
    if (!requireAuth() || !activeDeployment) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const rec = await onyxApi.activateDefence({
        kind: "tor_padding",
        deployment_id: activeDeployment.id,
        target_node_ids: effectivePadClient ? [effectivePadClient] : [],
        phase: "defence",
        config: {
          connection_padding: padConnMode,
          reduced_connection_padding: padReduced,
          circuit_padding: padCircuit,
        },
      });
      setDefences((prev) => [rec, ...prev.filter((d) => d.id !== rec.id)]);
      setSelectedDefenceId(rec.id);
      setNotice(`Applied Tor-native padding (${rec.id}).`);
      void loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Tor padding activation failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleActivateCoverTraffic = async () => {
    if (!requireAuth() || !activeDeployment) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const rec = await onyxApi.activateDefence({
        kind: "cover_traffic",
        deployment_id: activeDeployment.id,
        target_node_ids: effectiveCovClient ? [effectiveCovClient] : [],
        phase: "defence",
        config: {
          pattern: covPattern,
          rate_rps: Number(covRateRps) || 2.0,
          payload_bytes: Number(covPayloadBytes) || 16384,
          seed: Number(covSeed) || 4242,
          measure_window_s: Number(covMeasureS) || 2.5,
        },
      });
      setDefences((prev) => [rec, ...prev.filter((d) => d.id !== rec.id)]);
      setSelectedDefenceId(rec.id);
      setNotice(`Started ONYX cover traffic (${rec.id}).`);
      void loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Cover traffic activation failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleActivateShaping = async () => {
    if (!requireAuth() || !activeDeployment) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const rec = await onyxApi.activateDefence({
        kind: "traffic_shaping",
        deployment_id: activeDeployment.id,
        target_node_ids: effectiveShpTarget ? [effectiveShpTarget] : [],
        phase: "defence",
        config: {
          rate_kbit: shpRateKbit ? Number(shpRateKbit) : null,
          delay_ms: Number(shpDelayMs) || 0,
          jitter_ms: Number(shpJitterMs) || 0,
          jitter_distribution: shpJitterDist,
        },
      });
      setDefences((prev) => [rec, ...prev.filter((d) => d.id !== rec.id)]);
      setSelectedDefenceId(rec.id);
      setNotice(`Applied kernel uplink shaping (${rec.id}).`);
      void loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Traffic shaping activation failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleActivateDosDefense = async () => {
    if (!requireAuth() || !activeDeployment) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const rec = await onyxApi.activateDefence({
        kind: "dos_defense",
        deployment_id: activeDeployment.id,
        target_node_ids: effectiveDosTarget ? [effectiveDosTarget] : [],
        phase: "defence",
        config: {
          dos_connection_enabled: dosConnEnabled,
          dos_connection_max_concurrent: Number(dosConnMax) || 50,
          dos_circuit_creation_enabled: dosCircEnabled,
          dos_circuit_creation_rate: Number(dosCircRate) || 25,
          relay_bandwidth_rate_kbit: dosBwRateKbit ? Number(dosBwRateKbit) : null,
          relay_bandwidth_burst_kbit: dosBwBurstKbit ? Number(dosBwBurstKbit) : null,
          hs_intro_dos_enabled: dosHsIntro,
          hs_pow_enabled: dosHsPow,
          tc_rate_kbit: dosTcRateKbit ? Number(dosTcRateKbit) : null,
        },
      });
      setDefences((prev) => [rec, ...prev.filter((d) => d.id !== rec.id)]);
      setSelectedDefenceId(rec.id);
      setNotice(`Activated DoS defence (${rec.id}).`);
      void loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "DoS defence activation failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleDeactivate = async (defenceId: string) => {
    if (!requireAuth()) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const rec = await onyxApi.deactivateDefence(defenceId);
      setDefences((prev) => prev.map((d) => (d.id === rec.id ? rec : d)));
      setNotice(
        `Deactivated ${rec.id} (reversal verified: ${rec.reversal_verified ? "YES" : "PARTIAL"}).`
      );
      void loadDeployments();
      void loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to deactivate defence.");
    } finally {
      setBusy(false);
    }
  };

  const handleRunConfigAudit = async () => {
    if (!requireAuth() || !activeDeployment) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const [auditRes, healthRes] = await Promise.all([
        onyxApi.runConfigAudit({ deployment_id: activeDeployment.id }),
        onyxApi.getRelayHealth(activeDeployment.id),
      ]);
      setAuditReport(auditRes);
      setHealthReport(healthRes);
      setNotice(
        auditRes.drift_detected
          ? `Config audit completed: ${auditRes.drift_count} drift finding(s) detected and emitted.`
          : "Config audit passed with 0 drift findings and 0 binary integrity mismatches."
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Configuration audit failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleRunComparison = async () => {
    if (!requireAuth() || !activeDeployment) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const rec = await onyxApi.runDefenceComparison({
        template_kind: cmpTemplate,
        deployment_id: activeDeployment.id,
        repetitions: Math.max(1, Math.min(20, Number(cmpReps) || 5)),
        seed: Number(cmpSeed) || 42,
        include_defence_only: cmpIncludeDefOnly,
        target_node_id: cmpTarget || undefined,
        config: { trials_per_rep: Math.max(2, Math.min(12, Number(cmpTrialsPerRep) || 3)) },
        hypothesis: {
          metric: cmpHypMetric,
          direction: cmpHypDirection,
          min_effect_delta: Number(cmpHypMinDelta) || 5,
          alpha: Number(cmpHypAlpha) || 0.05,
          statement: `Target ${cmpHypDirection} in ${cmpHypMetric} >= ${cmpHypMinDelta} at alpha=${cmpHypAlpha}.`,
        },
      });
      setComparisons((prev) => [rec, ...prev.filter((c) => c.id !== rec.id)]);
      setSelectedComparisonId(rec.id);
      setNotice(`Completed S29 comparison ${rec.id} (verdict: ${String(rec.conclusion.verdict)}).`);
      void loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Comparison experiment failed.");
    } finally {
      setBusy(false);
    }
  };

  const comparisonChartData = useMemo(() => {
    if (!selectedComparison) return [];
    return (selectedComparison.tradeoff_rows ?? []).map((row) => ({
      phase: String(row.phase ?? ""),
      failureRatePct:
        typeof row.failure_rate_pct_mean === "number" ? Number(row.failure_rate_pct_mean) : 0,
      ttfbMs: typeof row.ttfb_mean_ms === "number" ? Number(row.ttfb_mean_ms) : 0,
      wireKiB:
        typeof row.wire_bytes_delta_mean === "number"
          ? Number((row.wire_bytes_delta_mean / 1024).toFixed(2))
          : 0,
    }));
  }, [selectedComparison]);

  useEffect(() => {
    if (!geoLoaded) {
      void loadGeoState(activeTopologyId);
    }
  }, [geoLoaded, activeTopologyId, loadGeoState]);

  return (
    <div className="space-y-5">
      {/* Header & KPI Strip */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="flex items-center gap-2.5">
            <h1 className="text-lg font-semibold text-onyx-text">Defence Laboratory</h1>
            <ProvenanceBadge mode="real" />
            <StatusBadge
              label={
                activeDeployment
                  ? `${activeDeployment.tor_backend.toUpperCase()} DEPLOYED`
                  : "NO DEPLOYMENT"
              }
              variant={activeDeployment ? "ok" : "warning"}
            />
          </div>
          <p className="mt-1 text-xs text-onyx-muted">
            Reversible defensive mechanisms tagged by origin (Tor-native, Network-level,
            ONYX-implemented), live GETCONF drift auditing, and phased S29 attack-vs-defence
            comparisons with bootstrap CIs and effect sizes.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <StatusBadge
            label={powSupported ? "TOR HS POW: SUPPORTED" : "TOR HS POW: UNAVAILABLE"}
            variant={powSupported ? "ok" : "warning"}
          />
          <button
            type="button"
            onClick={() => void loadAll()}
            className="rounded border border-onyx-border bg-onyx-panel px-3 py-1.5 text-xs text-onyx-text hover:border-onyx-accent"
          >
            Refresh
          </button>
        </div>
      </div>

      {/* KPI Tiles */}
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <MetricTile
          label="Active Defences"
          value={String(activeCount)}
          subtitle={`${defences.length} total recorded`}
          source="/api/v1/defences"
          mode="real"
        />
        <MetricTile
          label="Catalogue Mechanisms"
          value={String(catalogue.length)}
          subtitle="S23 / S24 / S25 / S26"
          source="/api/v1/defences/catalogue"
          mode="real"
        />
        <MetricTile
          label="Config Drift Findings"
          value={auditReport ? String(auditReport.drift_count) : null}
          subtitle={
            auditReport
              ? auditReport.passed
                ? "Audit passed"
                : "Attention required"
              : "Not audited yet"
          }
          source="/api/v1/defences/config-audit"
          mode="real"
        />
        <MetricTile
          label="S29 Comparisons"
          value={String(comparisons.length)}
          subtitle={
            selectedComparison
              ? `Latest: ${String(selectedComparison.conclusion?.verdict ?? "—")}`
              : "No runs yet"
          }
          source="/api/v1/defences/comparisons"
          mode="inferred"
        />
      </div>

      {/* Phase 16: Tor v3 Onion Service Equi-X Proof-of-Work & Intro-Point DoS Defense Panel */}
      <Panel
        title="Tor v3 Onion Service Equi-X Proof-of-Work (Proposal 327) & Intro DoS Defense"
        actions={
          <div className="flex items-center gap-1.5">
            <ProvenanceBadge mode={onionPow.mode} />
            <StatusBadge
              variant={
                onionPow.pow_enabled
                  ? "ok"
                  : onionPow.flood_active
                    ? "failed"
                    : "defined"
              }
              label={
                onionPow.pow_enabled
                  ? "EQUI-X PoW ENABLED (1)"
                  : onionPow.intro_dos_enabled
                    ? "INTRO-DOS ONLY"
                    : "PoW DISABLED (0)"
              }
            />
          </div>
        }
      >
        <div className="space-y-3" data-testid="defence-lab-onion-pow-panel">
          <p className="text-xs text-onyx-muted">
            Configure Tor&apos;s native v3 Onion Service Equi-X Proof-of-Work defense (
            <code className="text-cyan-300">HiddenServicePoWDefensesEnabled 1</code>,{" "}
            <code className="text-cyan-300">HiddenServicePoWQueueRate</code>,{" "}
            <code className="text-cyan-300">HiddenServicePoWQueueBurst</code>) alongside Proposal
            305 Introduction-Point DoS rate limiting (
            <code className="text-amber-300">HiddenServiceEnableIntroDoSDefense</code>) with live{" "}
            <code className="text-emerald-300">tor --verify-config</code> validation and dynamic
            effort-scaling, priority-queue throttling, and legitimate client survival latency plots.
          </p>
          <OnionPowControls variant="defence-lab" />
          <OnionPowTelemetryCharts />
        </div>
      </Panel>

      {/* Phase 17: Tor Circuit Padding State Machine (padding-spec.txt / Interspace Adaptive WF/HS Defense) */}
      <Panel
        title="Tor Circuit Padding State Machine (padding-spec.txt / Interspace Adaptive WF/HS Defense)"
        actions={
          <div className="flex items-center gap-1.5">
            <ProvenanceBadge mode={circuitPadding.mode} />
            <StatusBadge
              variant={circuitPadding.enabled ? "ok" : "defined"}
              label={
                circuitPadding.enabled
                  ? `CIRCPAD ${circuitPadding.current_state}`
                  : "CIRCPAD IDLE"
              }
            />
          </div>
        }
      >
        <div className="space-y-3" data-testid="defence-lab-circuit-padding-panel">
          <p className="text-xs text-onyx-muted">
            Probabilistic state-machine adaptive padding (<code className="text-violet-300">IDLE</code>{" "}
            → <code className="text-amber-300">BURST_OBSERVED</code> →{" "}
            <code className="text-violet-200">GAP_INJECTION</code>) emitting{" "}
            <code className="text-cyan-300">PADDING_NEGOTIATE</code> /{" "}
            <code className="text-cyan-300">RELAY_DROP</code> cells to mask Onion Service
            intro/rendezvous signatures and inter-packet gaps, with live WF/HS classifier Recall &
            FPR comparison.
          </p>
          <CircuitPaddingControls variant="defence-lab" />
          <CircuitPaddingTelemetryCharts />
        </div>
      </Panel>

      {error && (
        <div className="rounded border border-onyx-danger/60 bg-onyx-danger/10 px-3.5 py-2.5 text-xs text-onyx-danger">
          {error}
        </div>
      )}
      {notice && (
        <div className="rounded border border-onyx-ok/50 bg-onyx-ok/10 px-3.5 py-2.5 text-xs text-onyx-ok">
          {notice}
        </div>
      )}

      {/* Navigation Tabs */}
      <div className="flex flex-wrap gap-1.5 border-b border-onyx-border pb-2">
        {(
          [
            ["isolation", "S24 Node Isolation"],
            ["padding-cover", "S25 Padding & Cover Traffic"],
            ["shaping-dos", "S26 Shaping & DoS Defences"],
            ["audit-health", "Config Audit, Drift & Health"],
            ["comparison", "S29 Attack vs. Defence"],
          ] as [DefenceTab, string][]
        ).map(([id, label]) => (
          <button
            key={id}
            type="button"
            onClick={() => setTab(id)}
            className={`rounded px-3 py-1.5 text-xs font-medium transition ${
              tab === id
                ? "bg-onyx-accent/20 text-onyx-accent ring-1 ring-onyx-accent/50"
                : "text-onyx-muted hover:bg-onyx-panel hover:text-onyx-text"
            }`}
          >
            {label}
          </button>
        ))}
      </div>

      {/* TAB 1: S24 Node Isolation */}
      {tab === "isolation" && (
        <Panel
          title="S24 Compromised-Node Isolation"
          subtitle="Isolate a designated relay via nftables (immediate), process stop, or directory authority consensus rejection"
          mode="real"
        >
          <div className="grid gap-3 md:grid-cols-3">
            <label className="block text-xs">
              <span className="text-onyx-muted">Target Relay</span>
              <select
                value={effectiveIsoTarget}
                onChange={(e) => setIsoTarget(e.target.value)}
                className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2.5 py-1.5 text-xs text-onyx-text"
              >
                {relayNodes.map((n) => (
                  <option key={n.node_id} value={n.node_id}>
                    {n.node_name} ({n.kind}) [{n.status}]
                  </option>
                ))}
              </select>
            </label>
            <label className="block text-xs">
              <span className="text-onyx-muted">Isolation Mechanism</span>
              <select
                value={isoMethod}
                onChange={(e) =>
                  setIsoMethod(
                    e.target.value as "network" | "process" | "authority" | "authority_bad_exit"
                  )
                }
                className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2.5 py-1.5 text-xs text-onyx-text"
              >
                <option value="network" disabled={!isNamespaced}>
                  Network nftables Drop (Immediate — Namespaced)
                </option>
                <option value="process">Process Stop (Immediate)</option>
                <option value="authority">Authority Vote Rejection (Next Consensus)</option>
                <option value="authority_bad_exit">Authority BadExit Flag (Next Consensus)</option>
              </select>
            </label>
            <div className="grid grid-cols-2 gap-2">
              <label className="block text-xs">
                <span className="text-onyx-muted">Recovery Window (s)</span>
                <input
                  type="number"
                  min={5}
                  max={120}
                  value={isoRecoveryWindowS}
                  onChange={(e) => setIsoRecoveryWindowS(e.target.value)}
                  className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1.5 text-xs text-onyx-text"
                />
              </label>
              <label className="block text-xs">
                <span className="text-onyx-muted">Consensus Wait (s)</span>
                <input
                  type="number"
                  min={10}
                  max={120}
                  value={isoConsensusTimeoutS}
                  onChange={(e) => setIsoConsensusTimeoutS(e.target.value)}
                  className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1.5 text-xs text-onyx-text"
                />
              </label>
            </div>
          </div>
          <label className="mt-3 block text-xs">
            <span className="text-onyx-muted">Measurable Hypothesis (optional)</span>
            <input
              type="text"
              placeholder="e.g. Isolating guard-01 removes it from all new circuits and restores probes within 15s"
              value={isoHypothesis}
              onChange={(e) => setIsoHypothesis(e.target.value)}
              className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2.5 py-1.5 text-xs text-onyx-text"
            />
          </label>
          <div className="mt-3 flex items-center justify-between">
            <div className="flex items-center gap-2 text-[11px] text-onyx-muted">
              <StatusBadge
                label={
                  isoMethod === "authority" || isoMethod === "authority_bad_exit"
                    ? "TOR-NATIVE"
                    : "NETWORK-LEVEL"
                }
                variant={
                  isoMethod === "authority" || isoMethod === "authority_bad_exit" ? "ok" : "info"
                }
              />
              <span>Updates node status to isolated in both Network Architect &amp; Globe Mode.</span>
            </div>
            <button
              type="button"
              disabled={busy || !activeDeployment || !effectiveIsoTarget}
              onClick={() => void handleActivateIsolation()}
              className="rounded bg-onyx-accent px-3.5 py-1.5 text-xs font-medium text-onyx-bg disabled:opacity-50"
            >
              {busy ? "Isolating…" : "Isolate Relay"}
            </button>
          </div>
        </Panel>
      )}

      {/* TAB 2: S25 Tor Padding & ONYX Cover Traffic */}
      {tab === "padding-cover" && (
        <div className="grid gap-4 lg:grid-cols-2">
          <Panel
            title="S25 Tor-Native Connection & Circuit Padding"
            subtitle="Configures Tor's built-in padding options live via ControlSocket SETCONF"
            mode="real"
          >
            <div className="mb-3 flex items-center gap-2">
              <StatusBadge label="TOR-NATIVE" variant="ok" />
              <span className="text-[11px] text-onyx-muted">
                Built-in Tor options (ConnectionPadding / CircuitPadding)
              </span>
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
              <label className="block text-xs">
                <span className="text-onyx-muted">Target Tor Client</span>
                <select
                  value={effectivePadClient}
                  onChange={(e) => setPadClient(e.target.value)}
                  className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2.5 py-1.5 text-xs text-onyx-text"
                >
                  {clientNodes.map((n) => (
                    <option key={n.node_id} value={n.node_id}>
                      {n.node_name}
                    </option>
                  ))}
                </select>
              </label>
              <label className="block text-xs">
                <span className="text-onyx-muted">ConnectionPadding</span>
                <select
                  value={padConnMode}
                  onChange={(e) => setPadConnMode(e.target.value as "auto" | "1" | "0")}
                  className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2.5 py-1.5 text-xs text-onyx-text"
                >
                  <option value="1">1 (Always Enabled)</option>
                  <option value="auto">auto (Consensus Default)</option>
                  <option value="0">0 (Disabled)</option>
                </select>
              </label>
            </div>
            <div className="mt-3 flex flex-wrap gap-4 text-xs text-onyx-text">
              <label className="flex items-center gap-2">
                <input
                  type="checkbox"
                  checked={padReduced}
                  onChange={(e) => setPadReduced(e.target.checked)}
                />
                ReducedConnectionPadding 1
              </label>
              <label className="flex items-center gap-2">
                <input
                  type="checkbox"
                  checked={padCircuit}
                  onChange={(e) => setPadCircuit(e.target.checked)}
                />
                CircuitPadding 1
              </label>
            </div>
            <div className="mt-4 flex justify-end">
              <button
                type="button"
                disabled={busy || !activeDeployment || !effectivePadClient}
                onClick={() => void handleActivateTorPadding()}
                className="rounded bg-onyx-accent px-3.5 py-1.5 text-xs font-medium text-onyx-bg disabled:opacity-50"
              >
                {busy ? "Applying…" : "Apply Tor Padding"}
              </button>
            </div>
          </Panel>

          <Panel
            title="S25 ONYX Cover Traffic (Not a Tor Feature)"
            subtitle="Fixed-rate / burst-masking dummy requests via onyx-trafficgen to measure bandwidth overhead"
            mode="real"
          >
            <div className="mb-3 rounded border border-onyx-warn/40 bg-onyx-warn/10 px-2.5 py-1.5 text-[11px] text-onyx-warn">
              <StatusBadge label="ONYX-IMPLEMENTED" variant="warning" />{" "}
              <span className="ml-1">
                Application-layer ONYX mechanism — NOT a built-in Tor feature. Results do not
                describe Tor&apos;s native protection.
              </span>
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
              <label className="block text-xs">
                <span className="text-onyx-muted">Tor Client</span>
                <select
                  value={effectiveCovClient}
                  onChange={(e) => setCovClient(e.target.value)}
                  className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2.5 py-1.5 text-xs text-onyx-text"
                >
                  {clientNodes.map((n) => (
                    <option key={n.node_id} value={n.node_id}>
                      {n.node_name}
                    </option>
                  ))}
                </select>
              </label>
              <label className="block text-xs">
                <span className="text-onyx-muted">Schedule Pattern</span>
                <select
                  value={covPattern}
                  onChange={(e) =>
                    setCovPattern(e.target.value as "constant_rate" | "burst_masking")
                  }
                  className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2.5 py-1.5 text-xs text-onyx-text"
                >
                  <option value="constant_rate">constant_rate</option>
                  <option value="burst_masking">burst_masking</option>
                </select>
              </label>
              <label className="block text-xs">
                <span className="text-onyx-muted">Rate (req/s)</span>
                <input
                  type="number"
                  step="0.2"
                  min={0.2}
                  max={10}
                  value={covRateRps}
                  onChange={(e) => setCovRateRps(e.target.value)}
                  className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2.5 py-1.5 text-xs text-onyx-text"
                />
              </label>
              <label className="block text-xs">
                <span className="text-onyx-muted">Payload Size (bytes)</span>
                <input
                  type="number"
                  min={512}
                  max={262144}
                  value={covPayloadBytes}
                  onChange={(e) => setCovPayloadBytes(e.target.value)}
                  className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2.5 py-1.5 text-xs text-onyx-text"
                />
              </label>
              <label className="block text-xs">
                <span className="text-onyx-muted">Seed</span>
                <input
                  type="number"
                  value={covSeed}
                  onChange={(e) => setCovSeed(e.target.value)}
                  className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2.5 py-1.5 text-xs text-onyx-text"
                />
              </label>
              <label className="block text-xs">
                <span className="text-onyx-muted">Overhead Window (s)</span>
                <input
                  type="number"
                  step="0.5"
                  min={1}
                  max={10}
                  value={covMeasureS}
                  onChange={(e) => setCovMeasureS(e.target.value)}
                  className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2.5 py-1.5 text-xs text-onyx-text"
                />
              </label>
            </div>
            <div className="mt-4 flex justify-end">
              <button
                type="button"
                disabled={busy || !activeDeployment || !effectiveCovClient}
                onClick={() => void handleActivateCoverTraffic()}
                className="rounded bg-onyx-accent px-3.5 py-1.5 text-xs font-medium text-onyx-bg disabled:opacity-50"
              >
                {busy ? "Measuring…" : "Start Cover Traffic"}
              </button>
            </div>
          </Panel>
        </div>
      )}

      {/* TAB 3: S26 Traffic Shaping & DoS Defences */}
      {tab === "shaping-dos" && (
        <div className="grid gap-4 lg:grid-cols-2">
          <Panel
            title="S26 Kernel Uplink Traffic Shaping"
            subtitle="Smooths bursts (tc tbf) and injects delay jitter (tc netem) on client uplink"
            mode="real"
          >
            <div className="mb-3 flex items-center gap-2">
              <StatusBadge label="NETWORK-LEVEL" variant="info" />
              <span className="text-[11px] text-onyx-muted">
                Operates in Linux kernel tc, not inside Tor. Requires namespaced deployment.
              </span>
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
              <label className="block text-xs">
                <span className="text-onyx-muted">Target Node</span>
                <select
                  value={effectiveShpTarget}
                  onChange={(e) => setShpTarget(e.target.value)}
                  className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2.5 py-1.5 text-xs text-onyx-text"
                >
                  {deployedNodes.map((n) => (
                    <option key={n.node_id} value={n.node_id}>
                      {n.node_name} ({n.kind})
                    </option>
                  ))}
                </select>
              </label>
              <label className="block text-xs">
                <span className="text-onyx-muted">Rate Cap (kbit/s)</span>
                <input
                  type="number"
                  min={64}
                  value={shpRateKbit}
                  onChange={(e) => setShpRateKbit(e.target.value)}
                  className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2.5 py-1.5 text-xs text-onyx-text"
                />
              </label>
              <label className="block text-xs">
                <span className="text-onyx-muted">Delay (ms)</span>
                <input
                  type="number"
                  min={0}
                  value={shpDelayMs}
                  onChange={(e) => setShpDelayMs(e.target.value)}
                  className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2.5 py-1.5 text-xs text-onyx-text"
                />
              </label>
              <label className="block text-xs">
                <span className="text-onyx-muted">Jitter (ms)</span>
                <input
                  type="number"
                  min={0}
                  value={shpJitterMs}
                  onChange={(e) => setShpJitterMs(e.target.value)}
                  className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2.5 py-1.5 text-xs text-onyx-text"
                />
              </label>
              <label className="block text-xs sm:col-span-2">
                <span className="text-onyx-muted">Jitter Distribution</span>
                <select
                  value={shpJitterDist}
                  onChange={(e) =>
                    setShpJitterDist(e.target.value as "normal" | "uniform" | "pareto")
                  }
                  className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2.5 py-1.5 text-xs text-onyx-text"
                >
                  <option value="normal">normal</option>
                  <option value="uniform">uniform</option>
                  <option value="pareto">pareto</option>
                </select>
              </label>
            </div>
            <div className="mt-4 flex justify-end">
              <button
                type="button"
                disabled={busy || !activeDeployment || !isNamespaced || !effectiveShpTarget}
                onClick={() => void handleActivateShaping()}
                className="rounded bg-onyx-accent px-3.5 py-1.5 text-xs font-medium text-onyx-bg disabled:opacity-50"
              >
                {busy ? "Applying…" : "Apply Kernel Shaping"}
              </button>
            </div>
          </Panel>

          <Panel
            title="Availability & DoS Defences (Tor-Native + Rate Limits)"
            subtitle="DoSConnectionEnabled, DoSCircuitCreationEnabled, RelayBandwidthRate/Burst, HS Intro DoS & PoW"
            mode="real"
          >
            <div className="mb-3 flex flex-wrap items-center gap-2 text-[11px] text-onyx-muted">
              <StatusBadge label="TOR-NATIVE" variant="ok" />
              <span>{powReason || "Probing Tor PoW module support..."}</span>
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
              <label className="block text-xs sm:col-span-2">
                <span className="text-onyx-muted">Target Relay / Onion Service</span>
                <select
                  value={effectiveDosTarget}
                  onChange={(e) => setDosTarget(e.target.value)}
                  className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2.5 py-1.5 text-xs text-onyx-text"
                >
                  {deployedNodes
                    .filter((n) =>
                      ["guard_relay", "middle_relay", "exit_relay", "bridge", "onion_service"].includes(
                        n.kind
                      )
                    )
                    .map((n) => (
                      <option key={n.node_id} value={n.node_id}>
                        {n.node_name} ({n.kind})
                      </option>
                    ))}
                </select>
              </label>
              <label className="block text-xs">
                <span className="text-onyx-muted">DoSConnectionMaxConcurrentCount</span>
                <input
                  type="number"
                  min={2}
                  value={dosConnMax}
                  onChange={(e) => setDosConnMax(e.target.value)}
                  className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2.5 py-1.5 text-xs text-onyx-text"
                />
              </label>
              <label className="block text-xs">
                <span className="text-onyx-muted">DoSCircuitCreationRate</span>
                <input
                  type="number"
                  min={1}
                  value={dosCircRate}
                  onChange={(e) => setDosCircRate(e.target.value)}
                  className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2.5 py-1.5 text-xs text-onyx-text"
                />
              </label>
              <label className="block text-xs">
                <span className="text-onyx-muted">RelayBandwidthRate (kbit/s)</span>
                <input
                  type="number"
                  min={64}
                  value={dosBwRateKbit}
                  onChange={(e) => setDosBwRateKbit(e.target.value)}
                  className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2.5 py-1.5 text-xs text-onyx-text"
                />
              </label>
              <label className="block text-xs">
                <span className="text-onyx-muted">RelayBandwidthBurst (kbit/s)</span>
                <input
                  type="number"
                  min={64}
                  value={dosBwBurstKbit}
                  onChange={(e) => setDosBwBurstKbit(e.target.value)}
                  className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2.5 py-1.5 text-xs text-onyx-text"
                />
              </label>
              <label className="block text-xs sm:col-span-2">
                <span className="text-onyx-muted">Optional Kernel tc Rate Cap (kbit/s)</span>
                <input
                  type="number"
                  placeholder="Leave blank for Tor-native only"
                  value={dosTcRateKbit}
                  onChange={(e) => setDosTcRateKbit(e.target.value)}
                  className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2.5 py-1.5 text-xs text-onyx-text"
                />
              </label>
            </div>
            <div className="mt-3 flex flex-wrap gap-4 text-xs text-onyx-text">
              <label className="flex items-center gap-2">
                <input
                  type="checkbox"
                  checked={dosConnEnabled}
                  onChange={(e) => setDosConnEnabled(e.target.checked)}
                />
                DoSConnectionEnabled
              </label>
              <label className="flex items-center gap-2">
                <input
                  type="checkbox"
                  checked={dosCircEnabled}
                  onChange={(e) => setDosCircEnabled(e.target.checked)}
                />
                DoSCircuitCreationEnabled
              </label>
              <label className="flex items-center gap-2">
                <input
                  type="checkbox"
                  checked={dosHsIntro}
                  onChange={(e) => setDosHsIntro(e.target.checked)}
                />
                HS Intro DoS
              </label>
              <label className="flex items-center gap-2">
                <input
                  type="checkbox"
                  disabled={!powSupported}
                  checked={dosHsPow}
                  onChange={(e) => setDosHsPow(e.target.checked)}
                />
                HS PoW {!powSupported && "(Unavailable)"}
              </label>
            </div>
            <div className="mt-4 flex justify-end">
              <button
                type="button"
                disabled={busy || !activeDeployment || !effectiveDosTarget}
                onClick={() => void handleActivateDosDefense()}
                className="rounded bg-onyx-accent px-3.5 py-1.5 text-xs font-medium text-onyx-bg disabled:opacity-50"
              >
                {busy ? "Applying…" : "Apply DoS Defences"}
              </button>
            </div>
          </Panel>
        </div>
      )}

      {/* TAB 4: Config Audit, Drift Detection & Relay Health */}
      {tab === "audit-health" && (
        <div className="space-y-4">
          <Panel
            title="Protocol & Configuration Audit + Live GETCONF Drift Detector"
            subtitle="Verifies torrc SHA-256 integrity, security rules, live Tor GETCONF options vs intended state, binary SHA-256 hashes, and downgrade heuristics"
            mode="real"
            actions={
              <button
                type="button"
                disabled={busy || !activeDeployment}
                onClick={() => void handleRunConfigAudit()}
                className="rounded bg-onyx-accent px-3 py-1.5 text-xs font-medium text-onyx-bg disabled:opacity-50"
              >
                {busy ? "Auditing…" : "Run Config Audit & Drift Check"}
              </button>
            }
          >
            {!auditReport ? (
              <p className="text-xs text-onyx-muted">
                Click &ldquo;Run Config Audit &amp; Drift Check&rdquo; to inspect all live Tor
                daemons via ControlSocket GETCONF and verify torrc &amp; binary SHA-256 digests.
              </p>
            ) : (
              <div className="space-y-4">
                <div className="flex flex-wrap items-center gap-2">
                  <StatusBadge
                    label={auditReport.passed ? "AUDIT PASSED" : "DRIFT / ISSUE DETECTED"}
                    variant={auditReport.passed ? "ok" : "failed"}
                  />
                  <span className="text-xs text-onyx-muted">
                    Drift findings: <strong className="text-onyx-text">{auditReport.drift_count}</strong>{" "}
                    · Security errors:{" "}
                    <strong className="text-onyx-text">{auditReport.security_error_count}</strong> ·
                    Binary mismatches:{" "}
                    <strong className="text-onyx-text">{auditReport.binary_mismatch_count}</strong>
                  </span>
                </div>

                {(auditReport.drift_findings ?? []).length > 0 && (
                  <div className="rounded border border-onyx-warn/50 bg-onyx-warn/10 p-3">
                    <div className="mb-1.5 text-xs font-semibold text-onyx-warn">
                      Detected Configuration Drift (defence.config_drift_detected emitted)
                    </div>
                    <div className="space-y-1 text-xs">
                      {(auditReport.drift_findings ?? []).map((f, idx) => (
                        <div key={`${f.node_id}-${f.option}-${idx}`} className="font-mono text-[11px]">
                          [{f.node_name}] {f.option}: expected={f.expected} actual={f.actual} ({f.source})
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="border-b border-onyx-border text-[11px] uppercase text-onyx-muted">
                        <th className="py-1.5 pr-3">Node</th>
                        <th className="py-1.5 pr-3">Kind</th>
                        <th className="py-1.5 pr-3">torrc SHA-256</th>
                        <th className="py-1.5 pr-3">Security</th>
                        <th className="py-1.5 pr-3">GETCONF Checked</th>
                        <th className="py-1.5">Drift Count</th>
                      </tr>
                    </thead>
                    <tbody>
                      {(auditReport.node_audits ?? []).map((n) => (
                        <tr key={n.node_id} className="border-b border-onyx-border/50">
                          <td className="py-1.5 pr-3 font-mono text-onyx-text">{n.node_name}</td>
                          <td className="py-1.5 pr-3 text-onyx-muted">{n.kind}</td>
                          <td className="py-1.5 pr-3">
                            <StatusBadge
                              label={n.torrc_hash_ok ? "MATCH" : "MISMATCH"}
                              variant={n.torrc_hash_ok ? "ok" : "failed"}
                            />
                          </td>
                          <td className="py-1.5 pr-3">
                            <StatusBadge
                              label={n.torrc_security_passed ? "PASS" : "FAIL"}
                              variant={n.torrc_security_passed ? "ok" : "failed"}
                            />
                          </td>
                          <td className="py-1.5 pr-3 text-onyx-muted">
                            {n.controller_checked ? `${(n.checked_options ?? []).length} opts` : "offline"}
                          </td>
                          <td className="py-1.5 font-mono">
                            <span className={n.drift_count > 0 ? "text-onyx-warn" : "text-onyx-ok"}>
                              {n.drift_count}
                            </span>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>

                {(auditReport.binary_integrity ?? []).length > 0 && (
                  <div>
                    <div className="mb-1.5 text-xs font-semibold text-onyx-text">
                      Binary Integrity (SHA-256 vs Deployment Snapshot)
                    </div>
                    <div className="grid gap-2 md:grid-cols-2">
                      {(auditReport.binary_integrity ?? []).map((b) => (
                        <div
                          key={b.binary}
                          className="rounded border border-onyx-border bg-onyx-bg p-2.5 text-[11px]"
                        >
                          <div className="flex items-center justify-between">
                            <span className="font-mono font-semibold text-onyx-text">
                              {b.binary} ({b.path})
                            </span>
                            <StatusBadge
                              label={b.integrity_ok ? "OK" : "MISMATCH"}
                              variant={b.integrity_ok ? "ok" : "failed"}
                            />
                          </div>
                          <div className="mt-1 truncate font-mono text-onyx-muted">
                            sha256: {b.expected_sha256}
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {(auditReport.downgrade_indicators ?? []).length > 0 && (
                  <div className="rounded border border-onyx-warn/40 bg-onyx-warn/10 p-3">
                    <div className="mb-1 flex items-center gap-2 text-xs font-semibold text-onyx-warn">
                      <span>Downgrade Indicator Heuristics</span>
                      <ProvenanceBadge mode="inferred" />
                    </div>
                    {(auditReport.downgrade_indicators ?? []).map((d, i) => (
                      <div key={i} className="text-xs text-onyx-text">
                        [{d.node_name}] {d.detail}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}
          </Panel>

          <Panel
            title="Transparent Relay Health Monitoring (§2.4)"
            subtitle="Explicit documented formula — no opaque security or anonymity score"
            mode="real"
          >
            {healthReport ? (
              <div className="space-y-3">
                <div className="rounded border border-onyx-border bg-onyx-bg px-3 py-2 font-mono text-[11px] text-onyx-muted">
                  Formula: {String(healthReport.formula.expression ?? "")}
                </div>
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="border-b border-onyx-border text-[11px] uppercase text-onyx-muted">
                        <th className="py-1.5 pr-3">Node</th>
                        <th className="py-1.5 pr-3">Status</th>
                        <th className="py-1.5 pr-3">Score</th>
                        <th className="py-1.5 pr-3">Alive</th>
                        <th className="py-1.5 pr-3">Control RTT</th>
                        <th className="py-1.5 pr-3">Bootstrap</th>
                        <th className="py-1.5">Log Warnings</th>
                      </tr>
                    </thead>
                    <tbody>
                      {(healthReport.nodes ?? []).map((n) => (
                        <tr key={n.node_id} className="border-b border-onyx-border/50">
                          <td className="py-1.5 pr-3 font-mono text-onyx-text">{n.node_name}</td>
                          <td className="py-1.5 pr-3">
                            <StatusBadge
                              label={n.status.toUpperCase()}
                              variant={n.isolated ? "warning" : n.status === "running" ? "ok" : "info"}
                            />
                          </td>
                          <td className="py-1.5 pr-3 font-mono font-semibold text-onyx-accent">
                            {n.health_score.toFixed(1)} / 100
                          </td>
                          <td className="py-1.5 pr-3">{n.inputs.process_alive ? "Yes" : "No"}</td>
                          <td className="py-1.5 pr-3 font-mono text-onyx-muted">
                            {n.inputs.control_rtt_ms !== null && n.inputs.control_rtt_ms !== undefined
                              ? `${n.inputs.control_rtt_ms} ms`
                              : "—"}
                          </td>
                          <td className="py-1.5 pr-3 font-mono">{n.inputs.bootstrap_pct}%</td>
                          <td className="py-1.5 font-mono">{n.inputs.log_warnings}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            ) : (
              <p className="text-xs text-onyx-muted">
                Deploy a Tor network to inspect live relay health telemetry.
              </p>
            )}
          </Panel>
        </div>
      )}

      {/* TAB 5: S29 Attack-vs-Defence Comparison */}
      {tab === "comparison" && (
        <div className="space-y-4">
          <Panel
            title="S29 Attack-versus-Defence Comparison Experiment"
            subtitle="Phased baseline -> attack -> attack+defence -> optional defence-only across R seeded repetitions with bootstrap 95% CIs and effect sizes"
            mode="inferred"
          >
            <div className="grid gap-3 md:grid-cols-3">
              <label className="block text-xs md:col-span-2">
                <span className="text-onyx-muted">Comparison Template</span>
                <select
                  value={cmpTemplate}
                  onChange={(e) =>
                    handleSelectComparisonTemplate(
                      e.target.value as
                        | "s22_selective_drop_vs_isolation"
                        | "traffic_analysis_vs_cover_traffic"
                        | "traffic_analysis_vs_shaping"
                        | "s23_exhaustion_vs_dos_defense"
                    )
                  }
                  className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2.5 py-1.5 text-xs text-onyx-text"
                >
                  {templates.map((t) => (
                    <option key={t.template_kind} value={t.template_kind}>
                      {t.name}
                    </option>
                  ))}
                </select>
              </label>
              <label className="block text-xs">
                <span className="text-onyx-muted">Target Relay (optional)</span>
                <select
                  value={cmpTarget}
                  onChange={(e) => setCmpTarget(e.target.value)}
                  className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2.5 py-1.5 text-xs text-onyx-text"
                >
                  <option value="">Auto (Active Client Guard)</option>
                  {relayNodes.map((n) => (
                    <option key={n.node_id} value={n.node_id}>
                      {n.node_name} ({n.kind})
                    </option>
                  ))}
                </select>
              </label>
              <label className="block text-xs">
                <span className="text-onyx-muted">Repetitions (R &gt;= 5 recommended)</span>
                <input
                  type="number"
                  min={1}
                  max={20}
                  value={cmpReps}
                  onChange={(e) => setCmpReps(e.target.value)}
                  className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2.5 py-1.5 text-xs text-onyx-text"
                />
              </label>
              <label className="block text-xs">
                <span className="text-onyx-muted">Base Seed</span>
                <input
                  type="number"
                  value={cmpSeed}
                  onChange={(e) => setCmpSeed(e.target.value)}
                  className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2.5 py-1.5 text-xs text-onyx-text"
                />
              </label>
              <label className="block text-xs">
                <span className="text-onyx-muted">Trials / Phase / Rep</span>
                <input
                  type="number"
                  min={2}
                  max={12}
                  value={cmpTrialsPerRep}
                  onChange={(e) => setCmpTrialsPerRep(e.target.value)}
                  className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2.5 py-1.5 text-xs text-onyx-text"
                />
              </label>
            </div>

            {Number(cmpReps) < 5 && (
              <div className="mt-3 rounded border border-onyx-warn/50 bg-onyx-warn/10 px-3 py-2 text-xs text-onyx-warn">
                Warning: R = {cmpReps} is below the recommended minimum R &gt;= 5. Conclusions will
                be marked &ldquo;inconclusive&rdquo; because the sample size is too small to support
                statistical claims.
              </div>
            )}

            <div className="mt-3 grid gap-3 rounded border border-onyx-border bg-onyx-bg/70 p-3 md:grid-cols-4">
              <label className="block text-xs">
                <span className="text-onyx-muted">Pre-Set Hypothesis Metric</span>
                <select
                  value={cmpHypMetric}
                  onChange={(e) => setCmpHypMetric(e.target.value)}
                  className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1 text-xs text-onyx-text"
                >
                  <option value="failure_rate_pct">failure_rate_pct</option>
                  <option value="ttfb_mean_ms">ttfb_mean_ms</option>
                  <option value="ttfb_std_ms">ttfb_std_ms</option>
                  <option value="wire_bytes_delta">wire_bytes_delta</option>
                </select>
              </label>
              <label className="block text-xs">
                <span className="text-onyx-muted">Expected Direction</span>
                <select
                  value={cmpHypDirection}
                  onChange={(e) => setCmpHypDirection(e.target.value as "decrease" | "increase")}
                  className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1 text-xs text-onyx-text"
                >
                  <option value="decrease">Decrease (Attack+Def &lt; Attack)</option>
                  <option value="increase">Increase (Attack+Def &gt; Attack)</option>
                </select>
              </label>
              <label className="block text-xs">
                <span className="text-onyx-muted">Min Effect |Delta|</span>
                <input
                  type="number"
                  step="0.5"
                  value={cmpHypMinDelta}
                  onChange={(e) => setCmpHypMinDelta(e.target.value)}
                  className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1 text-xs text-onyx-text"
                />
              </label>
              <label className="block text-xs">
                <span className="text-onyx-muted">Alpha (p-value)</span>
                <input
                  type="number"
                  step="0.01"
                  value={cmpHypAlpha}
                  onChange={(e) => setCmpHypAlpha(e.target.value)}
                  className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1 text-xs text-onyx-text"
                />
              </label>
            </div>

            <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
              <label className="flex items-center gap-2 text-xs text-onyx-text">
                <input
                  type="checkbox"
                  checked={cmpIncludeDefOnly}
                  onChange={(e) => setCmpIncludeDefOnly(e.target.checked)}
                />
                Include defence-only phase (isolates defence cost)
              </label>
              <button
                type="button"
                disabled={busy || !activeDeployment}
                onClick={() => void handleRunComparison()}
                className="rounded bg-onyx-accent px-4 py-1.5 text-xs font-medium text-onyx-bg disabled:opacity-50"
              >
                {busy ? "Running Phased Comparison…" : "Run S29 Comparison"}
              </button>
            </div>
          </Panel>

          {selectedComparison && (
            <Panel
              title={`Comparison Result: ${selectedComparison.name}`}
              subtitle={`ID ${selectedComparison.id} · R=${selectedComparison.repetitions} · seed=${selectedComparison.seed}`}
              mode="inferred"
            >
              <div className="space-y-4">
                <div className="flex flex-wrap items-center gap-2 rounded border border-onyx-border bg-onyx-bg p-3">
                  <StatusBadge
                    label={String(selectedComparison.conclusion?.verdict ?? "inconclusive")
                      .replaceAll("_", " ")
                      .toUpperCase()}
                    variant={verdictVariant(
                      String(selectedComparison.conclusion?.verdict ?? "inconclusive")
                    )}
                  />
                  <span className="text-xs text-onyx-text">
                    {String(selectedComparison.conclusion?.summary ?? "")}
                  </span>
                </div>

                {(selectedComparison.warnings ?? []).length > 0 && (
                  <div className="rounded border border-onyx-warn/40 bg-onyx-warn/10 p-2.5 text-xs text-onyx-warn">
                    {(selectedComparison.warnings ?? []).map((w, i) => (
                      <div key={i}>{w}</div>
                    ))}
                  </div>
                )}

                {/* Trade-off Table */}
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="border-b border-onyx-border text-[11px] uppercase text-onyx-muted">
                        <th className="py-1.5 pr-3">Phase</th>
                        <th className="py-1.5 pr-3">R</th>
                        <th className="py-1.5 pr-3">Failure Rate % (95% CI)</th>
                        <th className="py-1.5 pr-3">TTFB ms (95% CI)</th>
                        <th className="py-1.5">Wire Bytes Delta (95% CI)</th>
                      </tr>
                    </thead>
                    <tbody>
                      {(selectedComparison.tradeoff_rows ?? []).map((row, i) => (
                        <tr key={i} className="border-b border-onyx-border/50">
                          <td className="py-1.5 pr-3 font-mono font-medium text-onyx-text">
                            {String(row.phase)}
                          </td>
                          <td className="py-1.5 pr-3 font-mono">{String(row.repetitions)}</td>
                          <td className="py-1.5 pr-3 font-mono">
                            {fmtNum(row.failure_rate_pct_mean, 1)}%{" "}
                            <span className="text-onyx-muted">
                              {fmtCi(row.failure_rate_pct_ci_95, 1)}
                            </span>
                          </td>
                          <td className="py-1.5 pr-3 font-mono">
                            {fmtNum(row.ttfb_mean_ms, 1)} ms{" "}
                            <span className="text-onyx-muted">{fmtCi(row.ttfb_ci_95, 1)}</span>
                          </td>
                          <td className="py-1.5 font-mono">
                            {fmtNum(row.wire_bytes_delta_mean, 0)} B{" "}
                            <span className="text-onyx-muted">
                              {fmtCi(row.wire_bytes_delta_ci_95, 0)}
                            </span>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>

                {/* Pairwise Effect Sizes (Attack+Defence vs Attack) */}
                {Boolean(selectedComparison.pairwise_stats?.attack_defence_vs_attack) && (
                  <div className="overflow-x-auto">
                    <div className="mb-1.5 text-xs font-semibold text-onyx-text">
                      Pairwise Effect Sizes (Attack+Defence vs. Attack)
                    </div>
                    <table className="w-full text-left text-xs">
                      <thead>
                        <tr className="border-b border-onyx-border text-[11px] uppercase text-onyx-muted">
                          <th className="py-1.5 pr-3">Metric</th>
                          <th className="py-1.5 pr-3">Delta Mean (95% CI)</th>
                          <th className="py-1.5 pr-3">Cliff&apos;s delta</th>
                          <th className="py-1.5 pr-3">Cohen&apos;s d</th>
                          <th className="py-1.5 pr-3">Mann-Whitney p</th>
                          <th className="py-1.5">Welch p</th>
                        </tr>
                      </thead>
                      <tbody>
                        {Object.entries(
                          selectedComparison.pairwise_stats.attack_defence_vs_attack as Record<
                            string,
                            Record<string, unknown>
                          >
                        ).map(([mKey, st]) => (
                          <tr key={mKey} className="border-b border-onyx-border/50">
                            <td className="py-1.5 pr-3 font-mono text-onyx-text">{mKey}</td>
                            <td className="py-1.5 pr-3 font-mono">
                              {fmtNum(st.delta_mean, 2)}{" "}
                              <span className="text-onyx-muted">
                                {fmtCi(st.delta_mean_ci_95, 2)}
                              </span>
                            </td>
                            <td className="py-1.5 pr-3 font-mono">
                              {fmtNum(st.cliffs_delta, 3)} ({String(st.cliffs_magnitude ?? "—")})
                            </td>
                            <td className="py-1.5 pr-3 font-mono">{fmtNum(st.cohens_d, 3)}</td>
                            <td className="py-1.5 pr-3 font-mono">
                              {fmtNum(st.mann_whitney_p, 5)}
                            </td>
                            <td className="py-1.5 font-mono">{fmtNum(st.welch_p, 5)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}

                {/* Security vs Cost Chart */}
                {comparisonChartData.length > 0 && (
                  <div className="h-56 w-full rounded border border-onyx-border bg-onyx-bg p-2">
                    <ResponsiveContainer width="100%" height="100%" minWidth={0}>
                      <BarChart data={comparisonChartData}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#243047" />
                        <XAxis dataKey="phase" stroke="#94a3b8" fontSize={11} />
                        <YAxis yAxisId="pct" stroke="#ef4444" fontSize={11} unit="%" />
                        <YAxis yAxisId="cost" orientation="right" stroke="#38bdf8" fontSize={11} />
                        <Tooltip
                          contentStyle={{
                            backgroundColor: "#0f172a",
                            borderColor: "#334155",
                            color: "#e2e8f0",
                            fontSize: 11,
                          }}
                        />
                        <Legend wrapperStyle={{ fontSize: 11 }} />
                        <Bar yAxisId="pct" dataKey="failureRatePct" name="Failure Rate (%)" fill="#ef4444" />
                        <Bar yAxisId="cost" dataKey="ttfbMs" name="TTFB Mean (ms)" fill="#38bdf8" />
                        <Bar yAxisId="cost" dataKey="wireKiB" name="Wire Delta (KiB)" fill="#22c55e" />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                )}

                <div className="rounded border border-onyx-border bg-onyx-bg p-3 text-[11px] text-onyx-muted">
                  <div className="mb-1 font-semibold text-onyx-text">Limitations &amp; Caveats</div>
                  <ul className="list-disc space-y-0.5 pl-4">
                    {(selectedComparison.limitations ?? []).map((item, i) => (
                      <li key={i}>{item}</li>
                    ))}
                  </ul>
                </div>
              </div>
            </Panel>
          )}
        </div>
      )}

      {/* Active & Historical Defences Table + Inspector */}
      <div className="grid gap-4 lg:grid-cols-5">
        <div className="lg:col-span-3">
          <Panel
            title="Defence Lifecycle Log"
            subtitle="All defences are reversible; deactivate cleanly restores prior Tor/kernel state"
            mode="real"
          >
            {defences.length === 0 ? (
              <p className="text-xs text-onyx-muted">No defences activated yet.</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-onyx-border text-[11px] uppercase text-onyx-muted">
                      <th className="py-1.5 pr-2">Name</th>
                      <th className="py-1.5 pr-2">Origin</th>
                      <th className="py-1.5 pr-2">Status</th>
                      <th className="py-1.5 text-right">Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {defences.map((d) => {
                      const ob = originBadge(d.origin);
                      return (
                        <tr
                          key={d.id}
                          onClick={() => setSelectedDefenceId(d.id)}
                          className={`cursor-pointer border-b border-onyx-border/50 hover:bg-onyx-bg/70 ${
                            selectedDefence?.id === d.id ? "bg-onyx-accent/10" : ""
                          }`}
                        >
                          <td className="py-1.5 pr-2">
                            <div className="font-medium text-onyx-text">{d.name}</div>
                            <div className="font-mono text-[10px] text-onyx-muted">{d.id}</div>
                          </td>
                          <td className="py-1.5 pr-2">
                            <StatusBadge label={ob.label} variant={ob.variant} />
                          </td>
                          <td className="py-1.5 pr-2">
                            <StatusBadge
                              label={d.status.toUpperCase()}
                              variant={statusVariant(d.status)}
                            />
                          </td>
                          <td className="py-1.5 text-right">
                            {d.status === "active" ? (
                              <button
                                type="button"
                                disabled={busy}
                                onClick={(e) => {
                                  e.stopPropagation();
                                  void handleDeactivate(d.id);
                                }}
                                className="rounded border border-onyx-warn/60 bg-onyx-warn/10 px-2 py-1 text-[11px] text-onyx-warn hover:bg-onyx-warn/20"
                              >
                                Deactivate
                              </button>
                            ) : (
                              <span className="font-mono text-[10px] text-onyx-muted">
                                {d.reversal_verified ? "REVERTED" : "STOPPED"}
                              </span>
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </Panel>
        </div>

        <div className="lg:col-span-2">
          <Panel
            title="Selected Defence Evidence"
            subtitle={selectedDefence ? selectedDefence.name : "Select a defence record"}
            mode="real"
          >
            {!selectedDefence ? (
              <p className="text-xs text-onyx-muted">
                Activate a defence or click a row in the Defence Lifecycle Log to inspect measured
                observables and limitations.
              </p>
            ) : (
              <div className="space-y-3 text-xs">
                <div className="flex flex-wrap items-center gap-1.5">
                  <StatusBadge
                    label={originBadge(selectedDefence.origin).label}
                    variant={originBadge(selectedDefence.origin).variant}
                  />
                  <StatusBadge
                    label={selectedDefence.status.toUpperCase()}
                    variant={statusVariant(selectedDefence.status)}
                  />
                  {selectedDefence.status === "deactivated" && (
                    <StatusBadge
                      label={selectedDefence.reversal_verified ? "REVERSAL VERIFIED" : "PARTIAL"}
                      variant={selectedDefence.reversal_verified ? "ok" : "warning"}
                    />
                  )}
                </div>
                <div>
                  <div className="text-[11px] text-onyx-muted">Hypothesis</div>
                  <div className="text-onyx-text">{selectedDefence.hypothesis}</div>
                </div>
                <div>
                  <div className="mb-1 text-[11px] text-onyx-muted">Measured Observables</div>
                  <div className="rounded border border-onyx-border bg-onyx-bg p-2 font-mono text-[11px]">
                    {Object.entries(selectedDefence.measurements ?? {}).map(([k, v]) => (
                      <div key={k} className="flex justify-between gap-2">
                        <span className="text-onyx-muted">{k}:</span>
                        <span className="text-onyx-text">{JSON.stringify(v)}</span>
                      </div>
                    ))}
                  </div>
                </div>
                <div>
                  <div className="mb-1 text-[11px] font-semibold text-onyx-text">
                    Limitations &amp; Caveats
                  </div>
                  <ul className="list-disc space-y-0.5 pl-4 text-[11px] text-onyx-muted">
                    {(selectedDefence.limitations ?? []).map((l, i) => (
                      <li key={i}>{l}</li>
                    ))}
                  </ul>
                </div>
              </div>
            )}
          </Panel>
        </div>
      </div>

      {/* Live Infrastructure Resilience & Failure Impact Modeling */}
      <TunnelAttackSuitePanel compact />
      <FailureImpactPanel />
    </div>
  );
}
