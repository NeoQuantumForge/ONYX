import { useCallback, useEffect, useMemo, useState } from "react";
import {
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
import { DataTable, MetricTile, Panel, StatusBadge, type Column, type StatusVariant } from "../components/ui";
import {
  FailureImpactPanel,
  OnionPowControls,
  OnionPowTelemetryCharts,
  TunnelAttackSuitePanel,
} from "../features/geo-lab";
import { useOperatorAuth } from "../hooks/useOperatorAuth";
import { onyxApi } from "../services/api";
import { useEventStore } from "../stores/eventStore";
import { useGeoStore } from "../stores/geoStore";
import { useSystemStore } from "../stores/systemStore";
import { useTopologyStore } from "../stores/topologyStore";
import { useTorStore } from "../stores/torStore";
import { useUiStore } from "../stores/uiStore";
import type {
  AdversaryProfileResponse,
  AttackCatalogueItem,
  AttackRecordResponse,
  AttackWatchdogStatusResponse,
  CapturePacketsResponse,
  SybilModelResponse,
} from "../types/api";

type AttackPacketRow = NonNullable<CapturePacketsResponse["packets"]>[number];

type AttackTab = "compromise" | "selective-drop" | "availability" | "sybil" | "collection";

function statusVariant(status: string): StatusVariant {
  if (status === "running") return "warning";
  if (status === "completed") return "ok";
  if (status === "stopped_by_watchdog") return "failed";
  if (status === "stopped") return "stopped";
  return "info";
}

function fmtPct(val: unknown): string {
  if (typeof val !== "number" || !Number.isFinite(val)) return "—";
  return `${(val * 100).toFixed(1)}%`;
}

function fmtNum(val: unknown, digits = 3): string {
  if (typeof val !== "number" || !Number.isFinite(val)) return "—";
  return val.toFixed(digits);
}

export function AttackLaboratoryPage() {
  const { ensureAuthorized: requireAuth } = useOperatorAuth();
  const liveResources = useSystemStore((s) => s.resources);
  const selectedNodeId = useUiStore((s) => s.selectedNodeId);
  const navigateWithContext = useUiStore((s) => s.navigateWithContext);
  const activeDeployment = useTorStore((s) => s.activeDeployment);
  const loadDeployments = useTorStore((s) => s.loadDeployments);
  const activeTopologyId = useTopologyStore((s) => s.activeTopologyId);
  const geoLoaded = useGeoStore((s) => s.loaded);
  const loadGeoState = useGeoStore((s) => s.loadGeoState);
  const onionPow = useGeoStore((s) => s.onionPow);
  const events = useEventStore((s) => s.events);
  const lastAttackSeq = useMemo(() => {
    for (let i = events.length - 1; i >= 0; i -= 1) {
      if (events[i].category === "attack" || events[i].event_type.startsWith("attack.")) {
        return events[i].seq;
      }
    }
    return 0;
  }, [events]);

  const [tab, setTab] = useState<AttackTab>("compromise");
  const [catalogue, setCatalogue] = useState<AttackCatalogueItem[]>([]);
  const [profiles, setProfiles] = useState<AdversaryProfileResponse[]>([]);
  const [watchdog, setWatchdog] = useState<AttackWatchdogStatusResponse | null>(null);
  const [attacks, setAttacks] = useState<AttackRecordResponse[]>([]);
  const [recentPackets, setRecentPackets] = useState<AttackPacketRow[]>([]);
  const [recentCaptureLabel, setRecentCaptureLabel] = useState<string>("");
  const [selectedAttackId, setSelectedAttackId] = useState<string>("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Tab 1: Relay Compromise (S13-S16)
  const [compScenario, setCompScenario] = useState<"S13" | "S14" | "S15" | "S16">("S13");
  const [compProfileId, setCompProfileId] = useState("adv_malicious_guard");
  const [compTargets, setCompTargets] = useState<string[]>([]);
  const [compStartCaptures, setCompStartCaptures] = useState(false);

  // Tab 2: Selective Drop (S22)
  const [s22Target, setS22Target] = useState("");
  const [s22Peer, setS22Peer] = useState("");
  const [s22DropProb, setS22DropProb] = useState("0.40");
  const [s22Direction, setS22Direction] = useState<"both" | "egress" | "ingress">("both");
  const [s22MinBytes, setS22MinBytes] = useState("");
  const [s22MaxBytes, setS22MaxBytes] = useState("");
  const [s22EvalTrials, setS22EvalTrials] = useState("8");
  const [s22RunEval, setS22RunEval] = useState(true);
  const [s22KeepActive, setS22KeepActive] = useState(false);

  // Tab 3: Availability & Watchdog (S23)
  const [s23SubKind, setS23SubKind] = useState<
    | "connection_exhaustion"
    | "circuit_flood"
    | "bandwidth_exhaustion"
    | "onion_degradation"
    | "bridge_availability"
  >("connection_exhaustion");
  const [s23Target, setS23Target] = useState("");
  const [s23MaxConns, setS23MaxConns] = useState("60");
  const [s23RatePerS, setS23RatePerS] = useState("20");
  const [s23DurationS, setS23DurationS] = useState("10");
  const [s23WdCpuPct, setS23WdCpuPct] = useState("");
  const [s23WdSustainS, setS23WdSustainS] = useState("");

  // Tab 4: Sybil (S21) — Deployed (REAL) & Monte Carlo (SIM)
  const [s21Targets, setS21Targets] = useState<string[]>([]);
  const [mcSeed, setMcSeed] = useState("212121");
  const [mcNetworkSize, setMcNetworkSize] = useState("500");
  const [mcGuardShare, setMcGuardShare] = useState("0.15");
  const [mcExitShare, setMcExitShare] = useState("0.15");
  const [mcNumGuards, setMcNumGuards] = useState("1");
  const [mcGuardLifetime, setMcGuardLifetime] = useState("60");
  const [mcObsDays, setMcObsDays] = useState("360");
  const [mcCircuitsPerDay, setMcCircuitsPerDay] = useState("10");
  const [mcTrials, setMcTrials] = useState("2000");
  const [mcDistinctSubnets, setMcDistinctSubnets] = useState(false);
  const [sybilModelResult, setSybilModelResult] = useState<SybilModelResponse | null>(null);

  // Tab 5: Traffic Analysis Collection (S17-S20)
  const [colScenario, setColScenario] = useState<"S17" | "S18" | "S19" | "S20">("S17");
  const [colClient, setColClient] = useState("");
  const [colSeed, setColSeed] = useState("424242");
  const [colRequests, setColRequests] = useState("4");
  const [colPayloadBytes, setColPayloadBytes] = useState("32768");
  const [colNumSites, setColNumSites] = useState("3");
  const [colVisitsPerSite, setColVisitsPerSite] = useState("2");

  const deployedNodes = useMemo(() => activeDeployment?.nodes ?? [], [activeDeployment]);
  const relayNodes = useMemo(
    () =>
      deployedNodes.filter((n) =>
        ["guard_relay", "middle_relay", "exit_relay", "bridge", "directory_authority"].includes(
          n.kind
        )
      ),
    [deployedNodes]
  );
  const clientNodes = useMemo(
    () => deployedNodes.filter((n) => n.kind === "tor_client"),
    [deployedNodes]
  );

  const selectedAttack = useMemo(
    () => attacks.find((a) => a.id === selectedAttackId) ?? attacks[0] ?? null,
    [attacks, selectedAttackId]
  );

  useEffect(() => {
    if (!geoLoaded) {
      void loadGeoState(activeTopologyId);
    }
  }, [geoLoaded, activeTopologyId, loadGeoState]);

  useEffect(() => {
    if (selectedNodeId) {
      setS22Target((prev) => prev || selectedNodeId);
      setS23Target((prev) => prev || selectedNodeId);
    }
  }, [selectedNodeId]);

  useEffect(() => {
    void onyxApi
      .listCaptures({ limit: 5 })
      .then(async (res) => {
        const cap = (res.captures ?? []).find((c) => c.status !== "capturing" && c.packets > 0);
        if (!cap) return;
        setRecentCaptureLabel(`${cap.node_name ?? cap.id} (${cap.vantage} · ${cap.packets} pkts)`);
        const pkts = await onyxApi.getCapturePackets(cap.id, { offset: 0, limit: 25 });
        setRecentPackets(pkts.packets ?? []);
      })
      .catch(() => undefined);
  }, []);

  const loadAll = useCallback(async () => {
    try {
      const [catRes, profRes, wdRes, atkRes] = await Promise.all([
        onyxApi.getAttackCatalogue(),
        onyxApi.listAdversaryProfiles(),
        onyxApi.getAttackWatchdogStatus(),
        onyxApi.listAttacks({ limit: 50 }),
      ]);
      setCatalogue(catRes.scenarios);
      setProfiles(profRes.profiles);
      setWatchdog(wdRes);
      setAttacks(atkRes.attacks);
      setSelectedAttackId((prev) =>
        prev && atkRes.attacks.some((a) => a.id === prev) ? prev : (atkRes.attacks[0]?.id ?? "")
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load Attack Laboratory state.");
    }
  }, []);

  const effectiveS22Target =
    s22Target ||
    (relayNodes.find((n) => n.kind === "exit_relay") ?? relayNodes[0])?.node_id ||
    "";
  const effectiveS23Target =
    s23Target ||
    (relayNodes.find((n) => n.kind === "guard_relay") ?? relayNodes[0])?.node_id ||
    "";
  const effectiveColClient = colClient || clientNodes[0]?.node_id || "";

  useEffect(() => {
    void loadDeployments();
    let cancelled = false;
    Promise.all([
      onyxApi.getAttackCatalogue(),
      onyxApi.listAdversaryProfiles(),
      onyxApi.getAttackWatchdogStatus(),
      onyxApi.listAttacks({ limit: 50 }),
    ])
      .then(([catRes, profRes, wdRes, atkRes]) => {
        if (cancelled) return;
        setCatalogue(catRes.scenarios);
        setProfiles(profRes.profiles);
        setWatchdog(wdRes);
        setAttacks(atkRes.attacks);
        setSelectedAttackId((prev) =>
          prev && atkRes.attacks.some((a) => a.id === prev) ? prev : (atkRes.attacks[0]?.id ?? "")
        );
      })
      .catch((err) => {
        if (cancelled) return;
        setError(err instanceof Error ? err.message : "Failed to load Attack Laboratory state.");
      });
    return () => {
      cancelled = true;
    };
  }, [loadDeployments]);

  useEffect(() => {
    if (lastAttackSeq > 0) {
      void onyxApi
        .listAttacks({ limit: 50 })
        .then((res) => setAttacks(res.attacks))
        .catch(() => {});
      void onyxApi
        .getAttackWatchdogStatus()
        .then((res) => setWatchdog(res))
        .catch(() => {});
    }
  }, [lastAttackSeq]);

  const handleLaunchCompromise = async () => {
    if (!requireAuth()) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const rec = await onyxApi.startAttack({
        scenario_id: compScenario,
        deployment_id: activeDeployment?.id,
        adversary_profile_id: compProfileId,
        target_node_ids: compTargets,
        config: { start_captures: compStartCaptures },
        phase: "attack",
      });
      setNotice(`Launched ${rec.scenario_id} (${rec.id}) — nodes marked SIMULATED COMPROMISE.`);
      await loadAll();
      setSelectedAttackId(rec.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to launch compromise designation.");
    } finally {
      setBusy(false);
    }
  };

  const handleLaunchSelectiveDrop = async () => {
    if (!requireAuth()) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const cfg: Record<string, unknown> = {
        drop_probability: Number(s22DropProb),
        direction: s22Direction,
        run_evaluation: s22RunEval,
        evaluation_trials: Number(s22EvalTrials),
        keep_active: s22KeepActive,
      };
      if (s22Peer) cfg.peer_node_id = s22Peer;
      if (s22MinBytes.trim()) cfg.min_bytes = Number(s22MinBytes);
      if (s22MaxBytes.trim()) cfg.max_bytes = Number(s22MaxBytes);

      const rec = await onyxApi.startAttack({
        scenario_id: "S22",
        deployment_id: activeDeployment?.id,
        adversary_profile_id: "adv_availability",
        target_node_ids: effectiveS22Target ? [effectiveS22Target] : [],
        config: cfg,
        phase: "attack",
      });
      setNotice(`S22 Selective Drop (${rec.id}) finished with status=${rec.status}.`);
      await loadAll();
      setSelectedAttackId(rec.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Selective drop execution failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleLaunchAvailability = async () => {
    if (!requireAuth()) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const cfg: Record<string, unknown> = {
        sub_kind: s23SubKind,
        max_connections: Number(s23MaxConns),
        rate_per_s: Number(s23RatePerS),
        duration_s: Number(s23DurationS),
      };
      if (s23WdCpuPct.trim()) cfg.watchdog_cpu_pct = Number(s23WdCpuPct);
      if (s23WdSustainS.trim()) cfg.watchdog_cpu_sustain_s = Number(s23WdSustainS);

      const rec = await onyxApi.startAttack({
        scenario_id: "S23",
        deployment_id: activeDeployment?.id,
        adversary_profile_id: "adv_availability",
        target_node_ids: effectiveS23Target ? [effectiveS23Target] : [],
        config: cfg,
        phase: "attack",
      });
      setNotice(`Launched S23 (${s23SubKind}) attack ${rec.id} with live watchdog armed.`);
      await loadAll();
      setSelectedAttackId(rec.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to start availability attack.");
    } finally {
      setBusy(false);
    }
  };

  const handleLaunchSybilDeployed = async () => {
    if (!requireAuth()) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const rec = await onyxApi.startAttack({
        scenario_id: "S21",
        deployment_id: activeDeployment?.id,
        adversary_profile_id: "adv_sybil",
        target_node_ids: s21Targets,
        config: { sybil_mode: "deployed" },
        phase: "attack",
      });
      setNotice(`Launched S21 Deployed Sybil measurement (${rec.id}).`);
      await loadAll();
      setSelectedAttackId(rec.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to launch deployed Sybil scenario.");
    } finally {
      setBusy(false);
    }
  };

  const handleRunSybilMonteCarlo = async () => {
    if (!requireAuth()) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const res = await onyxApi.runSybilModel({
        seed: Number(mcSeed),
        network_size: Number(mcNetworkSize),
        malicious_guard_share: Number(mcGuardShare),
        malicious_exit_share: Number(mcExitShare),
        num_guards: Number(mcNumGuards),
        guard_lifetime_days: Number(mcGuardLifetime),
        observation_days: Number(mcObsDays),
        circuits_per_day: Number(mcCircuitsPerDay),
        trials: Number(mcTrials),
        enforce_distinct_subnets: mcDistinctSubnets,
        adversary_shared_subnet_fraction: 1.0,
        bandwidth_distribution: "uniform",
      });
      setSybilModelResult(res);
      setNotice(`Completed seeded Sybil Monte Carlo simulation (${res.attack_id}, mode=simulated).`);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Sybil Monte Carlo simulation failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleLaunchCollection = async () => {
    if (!requireAuth()) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const cfg: Record<string, unknown> =
        colScenario === "S20"
          ? {
              seed: Number(colSeed),
              num_sites: Number(colNumSites),
              visits_per_site: Number(colVisitsPerSite),
              newnym_between_visits: true,
            }
          : {
              seed: Number(colSeed),
              requests: Number(colRequests),
              payload_bytes: Number(colPayloadBytes),
            };
      const rec = await onyxApi.startAttack({
        scenario_id: colScenario,
        deployment_id: activeDeployment?.id,
        target_node_ids: effectiveColClient ? [effectiveColClient] : [],
        config: cfg,
        phase: "attack",
      });
      setNotice(`Completed ${colScenario} dataset collection (${rec.id}).`);
      await loadAll();
      setSelectedAttackId(rec.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Traffic-analysis data collection failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleStopAttack = async (attackId: string) => {
    if (!requireAuth()) return;
    setBusy(true);
    setError(null);
    try {
      const rec = await onyxApi.stopAttack(attackId, "operator_stopped");
      setNotice(`Stopped attack ${rec.id} (status=${rec.status}).`);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to stop attack.");
    } finally {
      setBusy(false);
    }
  };

  const handleRefreshSelected = async (attackId: string) => {
    try {
      await onyxApi.getAttack(attackId);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to refresh attack record.");
    }
  };

  const toggleNodeInList = (
    nodeId: string,
    setter: React.Dispatch<React.SetStateAction<string[]>>
  ) => {
    setter((prev) =>
      prev.includes(nodeId) ? prev.filter((id) => id !== nodeId) : [...prev, nodeId]
    );
  };

  const selectedMeasurements = (selectedAttack?.measurements ?? {}) as Record<string, unknown>;
  const selectedResults = (selectedAttack?.results ?? {}) as Record<string, unknown>;
  const selectedSafety = (selectedAttack?.safety_validation ?? {}) as {
    passed?: boolean;
    checks?: { check: string; passed: boolean; detail: string }[];
  };
  const s22Stats = selectedResults.statistical_test as Record<string, unknown> | undefined;
  const circCheck = selectedResults.circ_event_crosscheck as Record<string, unknown> | undefined;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="font-mono text-lg font-bold tracking-tight text-slate-100">
              Attack Laboratory
            </h1>
            <ProvenanceBadge mode="real" />
            <ProvenanceBadge mode="simulated" />
            <StatusBadge
              variant={activeDeployment ? "ok" : "warning"}
              label={
                activeDeployment
                  ? `${activeDeployment.tor_backend.toUpperCase()} DEPLOYED`
                  : "NO DEPLOYMENT"
              }
            />
          </div>
          <p className="mt-0.5 text-xs text-slate-400">
            Lab-scoped adversarial experimentation (S13–S23): simulated relay compromise, kernel
            selective drop, bounded availability with resource watchdog, Sybil modelling, and
            vantage-tagged data collection.
          </p>
        </div>
        <button
          type="button"
          onClick={() => void loadAll()}
          className="rounded border border-slate-700 bg-slate-900 px-3 py-1.5 font-mono text-xs text-slate-200 hover:border-cyan-500/60"
        >
          Refresh Lab State
        </button>
      </div>

      {/* Ethical & safety control banner */}
      <div className="rounded-lg border border-rose-500/40 bg-rose-950/25 px-3.5 py-2 text-xs text-rose-100">
        <span className="font-mono font-bold text-rose-300">LAB-ONLY SAFETY BOUNDARY:</span> All
        attacks strictly target active ONYX deployment nodes inside RFC 1918 lab isolation. No Tor
        software is modified, no public infrastructure is contacted, and results never represent
        attacks on the public Tor network.
      </div>

      {error && (
        <div className="rounded-lg border border-rose-500/60 bg-rose-950/50 px-3 py-2 font-mono text-xs text-rose-200">
          {error}
        </div>
      )}
      {notice && (
        <div className="rounded-lg border border-emerald-500/40 bg-emerald-950/30 px-3 py-2 font-mono text-xs text-emerald-200">
          {notice}
        </div>
      )}

      {/* Watchdog & profile limit KPIs */}
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <MetricTile
          label="Active Profile Limits"
          value={watchdog ? watchdog.active_profile.toUpperCase() : "—"}
          subtitle={
            watchdog
              ? `≤ ${watchdog.limits.max_connections} conns · ≤ ${watchdog.limits.max_rate_per_s}/s · ≤ ${watchdog.limits.max_duration_s}s`
              : "Loading limits..."
          }
          source="api:/attacks/watchdog"
        />
        <MetricTile
          label="Watchdog Host CPU"
          value={
            liveResources
              ? `${liveResources.cpu_percent.toFixed(1)}%`
              : watchdog
                ? `${watchdog.host_telemetry.cpu_percent.toFixed(1)}%`
                : "—"
          }
          subtitle={
            watchdog
              ? `Auto-halt ≥ ${watchdog.limits.watchdog_cpu_pct}% for ${watchdog.limits.watchdog_cpu_sustain_s}s`
              : "Live psutil stream"
          }
          source="monitor:psutil"
        />
        <MetricTile
          label="Watchdog Free RAM"
          value={
            liveResources
              ? `${(liveResources.ram_available_bytes / (1024 * 1024)).toFixed(0)} MiB`
              : watchdog
                ? `${watchdog.host_telemetry.ram_available_mib.toFixed(0)} MiB`
                : "—"
          }
          subtitle={
            watchdog
              ? `Floor ≥ ${(watchdog.limits.watchdog_min_ram_bytes / (1024 * 1024)).toFixed(0)} MiB`
              : "Live psutil stream"
          }
          source="monitor:psutil"
        />
        <MetricTile
          label="Active / Recorded Attacks"
          value={`${watchdog?.active_attack_ids?.length ?? 0} / ${attacks.length}`}
          subtitle={`${catalogue.length} catalogue scenarios (S13–S23)`}
          source="api:/attacks"
        />
      </div>

      {/* Phase 16: Tor v3 Onion Service Intro-Point Flood & Equi-X PoW DoS Panel */}
      <Panel
        title="Tor v3 Onion Service Intro-Point Flood & Equi-X PoW DoS Stress Lab"
        actions={
          <div className="flex items-center gap-1.5">
            <ProvenanceBadge mode={onionPow.mode} />
            <StatusBadge
              variant={
                onionPow.flood_active
                  ? onionPow.pow_enabled
                    ? "info"
                    : "failed"
                  : onionPow.pow_enabled
                    ? "ok"
                    : "defined"
              }
              label={
                onionPow.flood_active
                  ? onionPow.pow_enabled
                    ? "EQUI-X MITIGATING FLOOD"
                    : "INTRO POINTS FLOODED"
                  : onionPow.pow_enabled
                    ? "EQUI-X PoW ARMED"
                    : "ONION IDLE"
              }
            />
          </div>
        }
      >
        <div className="space-y-3" data-testid="attack-lab-onion-pow-panel">
          <p className="text-xs text-slate-400">
            Launch a bounded distributed{" "}
            <code className="text-rose-300">INTRODUCE2</code> flood against the lab&apos;s v3{" "}
            <code className="text-cyan-300">.onion</code> service introduction points, watch live
            red flood swarms vs. legitimate client pulses on the 3D Globe &amp; PiP Mini-Globe, and
            engage Tor&apos;s Equi-X Proof-of-Work priority queue (
            <code className="text-cyan-300">HiddenServicePoWDefensesEnabled 1</code>) alongside{" "}
            <code className="text-amber-300">HiddenServiceEnableIntroDoSDefense</code>.
          </p>
          <OnionPowControls variant="attack-lab" />
          <OnionPowTelemetryCharts />
        </div>
      </Panel>

      {/* Mode tabs */}
      <div className="flex flex-wrap gap-1.5 border-b border-slate-800 pb-2">
        {(
          [
            ["compromise", "Relay Compromise (S13–S16)"],
            ["selective-drop", "Selective Drop (S22)"],
            ["availability", "Availability & Watchdog (S23)"],
            ["sybil", "Sybil: Deployed & MC (S21)"],
            ["collection", "Traffic Collection (S17–S20)"],
          ] as [AttackTab, string][]
        ).map(([id, label]) => (
          <button
            key={id}
            type="button"
            onClick={() => setTab(id)}
            className={`rounded-md px-3 py-1.5 font-mono text-xs font-medium transition ${
              tab === id
                ? "border border-cyan-500/60 bg-cyan-950/60 text-cyan-200"
                : "border border-slate-800 bg-slate-900/60 text-slate-400 hover:text-slate-200"
            }`}
          >
            {label}
          </button>
        ))}
      </div>

      {/* TAB 1: Relay Compromise S13-S16 */}
      {tab === "compromise" && (
        <Panel title="Simulated Relay Compromise Designation (S13–S16)">
          <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
            <div>
              <label className="block font-mono text-[11px] text-slate-400">Scenario</label>
              <select
                aria-label="Compromise Scenario"
                value={compScenario}
                onChange={(e) => {
                  const sc = e.target.value as "S13" | "S14" | "S15" | "S16";
                  setCompScenario(sc);
                  const map = {
                    S13: "adv_malicious_guard",
                    S14: "adv_malicious_middle",
                    S15: "adv_malicious_exit",
                    S16: "adv_multi_relay_guard_exit",
                  };
                  setCompProfileId(map[sc]);
                }}
                className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 font-mono text-xs text-slate-100"
              >
                <option value="S13">S13 — Simulated malicious guard</option>
                <option value="S14">S14 — Simulated malicious middle</option>
                <option value="S15">S15 — Simulated malicious exit</option>
                <option value="S16">S16 — Multiple-relay adversary (Guard + Exit)</option>
              </select>
            </div>
            <div>
              <label className="block font-mono text-[11px] text-slate-400">
                Adversary Profile
              </label>
              <select
                aria-label="Compromise Adversary Profile"
                value={compProfileId}
                onChange={(e) => setCompProfileId(e.target.value)}
                className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 font-mono text-xs text-slate-100"
              >
                {profiles.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name} ({p.id})
                  </option>
                ))}
              </select>
            </div>
            <div className="flex items-end">
              <label className="flex items-center gap-2 rounded border border-slate-800 bg-slate-950 px-3 py-1.5 font-mono text-xs text-slate-200">
                <input
                  type="checkbox"
                  checked={compStartCaptures}
                  onChange={(e) => setCompStartCaptures(e.target.checked)}
                />
                Start vantage captures (namespaced)
              </label>
            </div>
          </div>

          <div className="mt-3">
            <div className="font-mono text-[11px] text-slate-400">
              Designate Target Relay Node(s) (leave unchecked to auto-pick default for{" "}
              {compScenario}):
            </div>
            <div className="mt-1.5 flex flex-wrap gap-2">
              {relayNodes.length === 0 ? (
                <span className="font-mono text-xs text-slate-500">
                  No active deployed relays found.
                </span>
              ) : (
                relayNodes.map((n) => (
                  <label
                    key={n.node_id}
                    className={`flex items-center gap-1.5 rounded border px-2.5 py-1 font-mono text-xs ${
                      compTargets.includes(n.node_id)
                        ? "border-rose-500 bg-rose-950/60 text-rose-100"
                        : "border-slate-800 bg-slate-950 text-slate-300"
                    }`}
                  >
                    <input
                      type="checkbox"
                      checked={compTargets.includes(n.node_id)}
                      onChange={() => toggleNodeInList(n.node_id, setCompTargets)}
                    />
                    {n.node_name} <span className="text-[10px] text-slate-400">({n.kind})</span>
                  </label>
                ))
              )}
            </div>
          </div>

          <div className="mt-4 flex items-center justify-between gap-3">
            <span className="font-mono text-[11px] text-slate-400">
              Designated nodes immediately display red halos + SIMULATED COMPROMISE in Network
              Architect &amp; Globe Mode.
            </span>
            <button
              type="button"
              disabled={busy || !activeDeployment}
              onClick={() => void handleLaunchCompromise()}
              className="rounded border border-rose-500/70 bg-rose-950/70 px-4 py-1.5 font-mono text-xs font-semibold text-rose-100 hover:bg-rose-900/70 disabled:opacity-40"
            >
              {busy ? "Launching..." : `Launch ${compScenario} Designation`}
            </button>
          </div>
        </Panel>
      )}

      {/* TAB 2: Selective Packet Drop S22 */}
      {tab === "selective-drop" && (
        <Panel title="S22 — Kernel Selective Packet Dropping & Statistical Significance Test">
          <div className="grid grid-cols-1 gap-3 md:grid-cols-4">
            <div>
              <label className="block font-mono text-[11px] text-slate-400">
                Target Adversary Relay
              </label>
              <select
                aria-label="S22 Target Relay"
                value={effectiveS22Target}
                onChange={(e) => setS22Target(e.target.value)}
                className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 font-mono text-xs text-slate-100"
              >
                {relayNodes.map((n) => (
                  <option key={n.node_id} value={n.node_id}>
                    {n.node_name} ({n.kind})
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block font-mono text-[11px] text-slate-400">
                Drop Probability p (0.01–1.0)
              </label>
              <input
                aria-label="Drop Probability"
                type="number"
                step="0.05"
                min="0.01"
                max="1.0"
                value={s22DropProb}
                onChange={(e) => setS22DropProb(e.target.value)}
                className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 font-mono text-xs text-slate-100"
              />
            </div>
            <div>
              <label className="block font-mono text-[11px] text-slate-400">Direction</label>
              <select
                aria-label="Drop Direction"
                value={s22Direction}
                onChange={(e) =>
                  setS22Direction(e.target.value as "both" | "egress" | "ingress")
                }
                className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 font-mono text-xs text-slate-100"
              >
                <option value="both">both (ingress + egress)</option>
                <option value="egress">egress only</option>
                <option value="ingress">ingress only</option>
              </select>
            </div>
            <div>
              <label className="block font-mono text-[11px] text-slate-400">
                Optional Peer Node Filter
              </label>
              <select
                aria-label="Peer Node Filter"
                value={s22Peer}
                onChange={(e) => setS22Peer(e.target.value)}
                className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 font-mono text-xs text-slate-100"
              >
                <option value="">All peers on eth0</option>
                {deployedNodes.map((n) => (
                  <option key={n.node_id} value={n.node_id}>
                    {n.node_name}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block font-mono text-[11px] text-slate-400">
                Min IP Length (bytes, optional)
              </label>
              <input
                aria-label="Min Packet Bytes"
                type="number"
                value={s22MinBytes}
                onChange={(e) => setS22MinBytes(e.target.value)}
                placeholder="e.g. 500"
                className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 font-mono text-xs text-slate-100"
              />
            </div>
            <div>
              <label className="block font-mono text-[11px] text-slate-400">
                Max IP Length (bytes, optional)
              </label>
              <input
                aria-label="Max Packet Bytes"
                type="number"
                value={s22MaxBytes}
                onChange={(e) => setS22MaxBytes(e.target.value)}
                placeholder="e.g. 1500"
                className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 font-mono text-xs text-slate-100"
              />
            </div>
            <div>
              <label className="block font-mono text-[11px] text-slate-400">
                Trials per Phase (Baseline &amp; Attack)
              </label>
              <input
                aria-label="Evaluation Trials"
                type="number"
                min="4"
                max="40"
                value={s22EvalTrials}
                onChange={(e) => setS22EvalTrials(e.target.value)}
                className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 font-mono text-xs text-slate-100"
              />
            </div>
            <div className="flex flex-col justify-end gap-1.5 font-mono text-xs text-slate-300">
              <label className="flex items-center gap-1.5">
                <input
                  type="checkbox"
                  checked={s22RunEval}
                  onChange={(e) => setS22RunEval(e.target.checked)}
                />
                Run baseline vs drop statistical test
              </label>
              <label className="flex items-center gap-1.5">
                <input
                  type="checkbox"
                  checked={s22KeepActive}
                  onChange={(e) => setS22KeepActive(e.target.checked)}
                />
                Keep drop rule active after test
              </label>
            </div>
          </div>

          <div className="mt-4 flex justify-end">
            <button
              type="button"
              disabled={busy || !activeDeployment}
              onClick={() => void handleLaunchSelectiveDrop()}
              className="rounded border border-amber-500/70 bg-amber-950/60 px-4 py-1.5 font-mono text-xs font-semibold text-amber-100 hover:bg-amber-900/60 disabled:opacity-40"
            >
              {busy ? "Running S22 Evaluation..." : "Run S22 Selective Drop"}
            </button>
          </div>
        </Panel>
      )}

      {/* TAB 3: Controlled Availability & Watchdog S23 */}
      {tab === "availability" && (
        <Panel title="S23 — Controlled Availability Degradation with Live Watchdog">
          <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
            <div>
              <label className="block font-mono text-[11px] text-slate-400">
                Availability Mechanism
              </label>
              <select
                aria-label="Availability Sub-Kind"
                value={s23SubKind}
                onChange={(e) =>
                  setS23SubKind(
                    e.target.value as
                      | "connection_exhaustion"
                      | "circuit_flood"
                      | "bandwidth_exhaustion"
                      | "onion_degradation"
                      | "bridge_availability"
                  )
                }
                className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 font-mono text-xs text-slate-100"
              >
                <option value="connection_exhaustion">Connection exhaustion (bounded TCP)</option>
                <option value="circuit_flood">Circuit-creation flood (bounded Stem)</option>
                <option value="bandwidth_exhaustion">Bandwidth exhaustion (HTTP flood)</option>
                <option value="onion_degradation">Onion-service degradation</option>
                <option value="bridge_availability">Bridge availability partition</option>
              </select>
            </div>
            <div>
              <label className="block font-mono text-[11px] text-slate-400">Target Lab Node</label>
              <select
                aria-label="S23 Target Node"
                value={effectiveS23Target}
                onChange={(e) => setS23Target(e.target.value)}
                className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 font-mono text-xs text-slate-100"
              >
                {deployedNodes.map((n) => (
                  <option key={n.node_id} value={n.node_id}>
                    {n.node_name} ({n.kind})
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block font-mono text-[11px] text-slate-400">
                Max Connections / Circuits
              </label>
              <input
                aria-label="Max Connections"
                type="number"
                value={s23MaxConns}
                onChange={(e) => setS23MaxConns(e.target.value)}
                className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 font-mono text-xs text-slate-100"
              />
            </div>
            <div>
              <label className="block font-mono text-[11px] text-slate-400">Rate (per sec)</label>
              <input
                aria-label="Rate per second"
                type="number"
                value={s23RatePerS}
                onChange={(e) => setS23RatePerS(e.target.value)}
                className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 font-mono text-xs text-slate-100"
              />
            </div>
            <div>
              <label className="block font-mono text-[11px] text-slate-400">Duration (s)</label>
              <input
                aria-label="Duration seconds"
                type="number"
                value={s23DurationS}
                onChange={(e) => setS23DurationS(e.target.value)}
                className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 font-mono text-xs text-slate-100"
              />
            </div>
            <div className="grid grid-cols-2 gap-2">
              <div>
                <label className="block font-mono text-[10px] text-slate-400">
                  Stricter WD CPU %
                </label>
                <input
                  aria-label="Watchdog CPU Threshold"
                  type="number"
                  placeholder="default"
                  value={s23WdCpuPct}
                  onChange={(e) => setS23WdCpuPct(e.target.value)}
                  className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2 py-1.5 font-mono text-xs text-slate-100"
                />
              </div>
              <div>
                <label className="block font-mono text-[10px] text-slate-400">
                  WD Sustain (s)
                </label>
                <input
                  aria-label="Watchdog Sustain Seconds"
                  type="number"
                  placeholder="default"
                  value={s23WdSustainS}
                  onChange={(e) => setS23WdSustainS(e.target.value)}
                  className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2 py-1.5 font-mono text-xs text-slate-100"
                />
              </div>
            </div>
          </div>
          <div className="mt-4 flex justify-end">
            <button
              type="button"
              disabled={busy || !activeDeployment}
              onClick={() => void handleLaunchAvailability()}
              className="rounded border border-rose-500/70 bg-rose-950/70 px-4 py-1.5 font-mono text-xs font-semibold text-rose-100 hover:bg-rose-900/70 disabled:opacity-40"
            >
              {busy ? "Starting S23..." : "Start Bounded S23 Attack"}
            </button>
          </div>
        </Panel>
      )}

      {/* TAB 4: Sybil Modelling (S21) — Strictly Separated REAL vs SIM */}
      {tab === "sybil" && (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
          <div className="lg:col-span-5">
            <Panel
              title="S21A — Deployed Lab Sybil Relays"
              actions={<ProvenanceBadge mode="real" />}
            >
              <p className="text-xs text-slate-400">
                Designate k real relays in the active deployment as Sybil relays and measure real
                circuit compromise fractions from Tor CIRC events. Note: lab runs with{" "}
                <code className="text-amber-300">EnforceDistinctSubnets 0</code>.
              </p>
              <div className="mt-3 flex flex-wrap gap-1.5">
                {relayNodes.map((n) => (
                  <label
                    key={n.node_id}
                    className={`flex items-center gap-1 rounded border px-2 py-1 font-mono text-xs ${
                      s21Targets.includes(n.node_id)
                        ? "border-rose-500 bg-rose-950/60 text-rose-100"
                        : "border-slate-800 bg-slate-950 text-slate-300"
                    }`}
                  >
                    <input
                      type="checkbox"
                      checked={s21Targets.includes(n.node_id)}
                      onChange={() => toggleNodeInList(n.node_id, setS21Targets)}
                    />
                    {n.node_name}
                  </label>
                ))}
              </div>
              <div className="mt-4 flex justify-end">
                <button
                  type="button"
                  disabled={busy || !activeDeployment}
                  onClick={() => void handleLaunchSybilDeployed()}
                  className="rounded border border-cyan-500/60 bg-cyan-950/60 px-3 py-1.5 font-mono text-xs font-semibold text-cyan-200 hover:bg-cyan-900/60 disabled:opacity-40"
                >
                  Measure Deployed Sybil (REAL)
                </button>
              </div>
            </Panel>
          </div>

          <div className="lg:col-span-7">
            <Panel
              title="S21B — Monte Carlo Path-Selection Model"
              actions={<ProvenanceBadge mode="simulated" />}
            >
              <div className="grid grid-cols-2 gap-2.5 md:grid-cols-4">
                <div>
                  <label className="block font-mono text-[10px] text-slate-400">Seed</label>
                  <input
                    aria-label="Sybil MC Seed"
                    type="number"
                    value={mcSeed}
                    onChange={(e) => setMcSeed(e.target.value)}
                    className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2 py-1 font-mono text-xs text-slate-100"
                  />
                </div>
                <div>
                  <label className="block font-mono text-[10px] text-slate-400">
                    Network Size n
                  </label>
                  <input
                    aria-label="Sybil MC Network Size"
                    type="number"
                    value={mcNetworkSize}
                    onChange={(e) => setMcNetworkSize(e.target.value)}
                    className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2 py-1 font-mono text-xs text-slate-100"
                  />
                </div>
                <div>
                  <label className="block font-mono text-[10px] text-slate-400">
                    Guard Share f_g
                  </label>
                  <input
                    aria-label="Sybil Guard Share"
                    type="number"
                    step="0.05"
                    value={mcGuardShare}
                    onChange={(e) => setMcGuardShare(e.target.value)}
                    className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2 py-1 font-mono text-xs text-slate-100"
                  />
                </div>
                <div>
                  <label className="block font-mono text-[10px] text-slate-400">
                    Exit Share f_e
                  </label>
                  <input
                    aria-label="Sybil Exit Share"
                    type="number"
                    step="0.05"
                    value={mcExitShare}
                    onChange={(e) => setMcExitShare(e.target.value)}
                    className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2 py-1 font-mono text-xs text-slate-100"
                  />
                </div>
                <div>
                  <label className="block font-mono text-[10px] text-slate-400">Num Guards</label>
                  <input
                    type="number"
                    min="1"
                    max="5"
                    value={mcNumGuards}
                    onChange={(e) => setMcNumGuards(e.target.value)}
                    className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2 py-1 font-mono text-xs text-slate-100"
                  />
                </div>
                <div>
                  <label className="block font-mono text-[10px] text-slate-400">
                    Guard Lifetime (d)
                  </label>
                  <input
                    type="number"
                    value={mcGuardLifetime}
                    onChange={(e) => setMcGuardLifetime(e.target.value)}
                    className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2 py-1 font-mono text-xs text-slate-100"
                  />
                </div>
                <div>
                  <label className="block font-mono text-[10px] text-slate-400">
                    Horizon (days)
                  </label>
                  <input
                    type="number"
                    value={mcObsDays}
                    onChange={(e) => setMcObsDays(e.target.value)}
                    className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2 py-1 font-mono text-xs text-slate-100"
                  />
                </div>
                <div>
                  <label className="block font-mono text-[10px] text-slate-400">
                    Circuits/Day
                  </label>
                  <input
                    type="number"
                    value={mcCircuitsPerDay}
                    onChange={(e) => setMcCircuitsPerDay(e.target.value)}
                    className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2 py-1 font-mono text-xs text-slate-100"
                  />
                </div>
                <div>
                  <label className="block font-mono text-[10px] text-slate-400">MC Trials</label>
                  <input
                    type="number"
                    value={mcTrials}
                    onChange={(e) => setMcTrials(e.target.value)}
                    className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2 py-1 font-mono text-xs text-slate-100"
                  />
                </div>
              </div>

              <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
                <label className="flex items-center gap-2 font-mono text-xs text-slate-300">
                  <input
                    type="checkbox"
                    checked={mcDistinctSubnets}
                    onChange={(e) => setMcDistinctSubnets(e.target.checked)}
                  />
                  Enforce /16 distinct-subnet constraint
                </label>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void handleRunSybilMonteCarlo()}
                  className="rounded border border-amber-500/60 bg-amber-950/60 px-4 py-1.5 font-mono text-xs font-semibold text-amber-100 hover:bg-amber-900/60 disabled:opacity-40"
                >
                  {busy ? "Simulating..." : "Run Sybil Monte Carlo (SIM)"}
                </button>
              </div>

              {sybilModelResult && (
                <div className="mt-4 space-y-3 border-t border-slate-800 pt-3">
                  <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
                    <div className="rounded border border-slate-800 bg-slate-950 p-2 font-mono text-xs">
                      <div className="text-[10px] text-slate-400">Per-Circuit Guard P</div>
                      <div className="mt-0.5 text-cyan-300">
                        {fmtPct(sybilModelResult.per_circuit.simulated_guard_prob)} vs analytic{" "}
                        {fmtPct(sybilModelResult.per_circuit.analytic_guard_prob)}
                      </div>
                      <div className="text-[10px] text-slate-400">
                        95% CI [{fmtPct(sybilModelResult.per_circuit.simulated_guard_ci_95[0])},{" "}
                        {fmtPct(sybilModelResult.per_circuit.simulated_guard_ci_95[1])}]
                      </div>
                    </div>
                    <div className="rounded border border-slate-800 bg-slate-950 p-2 font-mono text-xs">
                      <div className="text-[10px] text-slate-400">Per-Circuit Guard ∧ Exit P</div>
                      <div className="mt-0.5 text-rose-300">
                        {fmtPct(sybilModelResult.per_circuit.simulated_e2e_prob)} vs analytic{" "}
                        {fmtPct(sybilModelResult.per_circuit.analytic_e2e_effective_prob)}
                      </div>
                      <div className="text-[10px] text-slate-400">
                        95% CI [{fmtPct(sybilModelResult.per_circuit.simulated_e2e_ci_95[0])},{" "}
                        {fmtPct(sybilModelResult.per_circuit.simulated_e2e_ci_95[1])}]
                      </div>
                    </div>
                    <div className="rounded border border-slate-800 bg-slate-950 p-2 font-mono text-xs">
                      <div className="text-[10px] text-slate-400">Analytic CI Agreement</div>
                      <div className="mt-1">
                        <StatusBadge
                          variant={
                            sybilModelResult.per_circuit.e2e_matches_analytic_within_ci &&
                            sybilModelResult.final_rotation_matches_analytic_within_ci
                              ? "ok"
                              : "warning"
                          }
                          label={
                            sybilModelResult.per_circuit.e2e_matches_analytic_within_ci &&
                            sybilModelResult.final_rotation_matches_analytic_within_ci
                              ? "WITHIN 95% CI"
                              : "OUTSIDE 95% CI"
                          }
                        />
                      </div>
                    </div>
                  </div>

                  <div className="h-56 w-full rounded border border-slate-800 bg-slate-950/70 p-2">
                    <ResponsiveContainer width="100%" height="100%">
                      <LineChart data={sybilModelResult.over_time}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                        <XAxis dataKey="day" stroke="#94a3b8" tick={{ fontSize: 10 }} />
                        <YAxis domain={[0, 1]} stroke="#94a3b8" tick={{ fontSize: 10 }} />
                        <Tooltip
                          contentStyle={{
                            backgroundColor: "#0f172a",
                            borderColor: "#334155",
                            fontSize: 11,
                          }}
                        />
                        <Legend wrapperStyle={{ fontSize: 11 }} />
                        <Line
                          type="monotone"
                          dataKey="simulated_guard_compromise_prob"
                          name="Simulated Guard P (SIM)"
                          stroke="#22d3ee"
                          strokeWidth={2}
                          dot={false}
                        />
                        <Line
                          type="monotone"
                          dataKey="analytic_guard_compromise_prob"
                          name="Analytic 1-(1-f_g)^r"
                          stroke="#f59e0b"
                          strokeDasharray="4 4"
                          strokeWidth={2}
                          dot={false}
                        />
                        <Line
                          type="monotone"
                          dataKey="simulated_e2e_compromise_prob"
                          name="Simulated E2E P (SIM)"
                          stroke="#fb7185"
                          strokeWidth={2}
                          dot={false}
                        />
                      </LineChart>
                    </ResponsiveContainer>
                  </div>
                </div>
              )}
            </Panel>
          </div>
        </div>
      )}

      {/* TAB 5: Traffic-Analysis Data Collection (S17-S20) */}
      {tab === "collection" && (
        <Panel title="S17–S20 — Vantage-Tagged Traffic-Analysis Data Collection">
          <div className="grid grid-cols-1 gap-3 md:grid-cols-4">
            <div>
              <label className="block font-mono text-[11px] text-slate-400">Dataset Scenario</label>
              <select
                aria-label="Collection Scenario"
                value={colScenario}
                onChange={(e) =>
                  setColScenario(e.target.value as "S17" | "S18" | "S19" | "S20")
                }
                className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 font-mono text-xs text-slate-100"
              >
                <option value="S17">S17 — Traffic correlation (entry + exit)</option>
                <option value="S18">S18 — Packet-size distributions</option>
                <option value="S19">S19 — Timing &amp; burst analysis</option>
                <option value="S20">S20 — Website fingerprinting (/site/id)</option>
              </select>
            </div>
            <div>
              <label className="block font-mono text-[11px] text-slate-400">Client Node</label>
              <select
                aria-label="Collection Client Node"
                value={effectiveColClient}
                onChange={(e) => setColClient(e.target.value)}
                className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 font-mono text-xs text-slate-100"
              >
                {clientNodes.map((n) => (
                  <option key={n.node_id} value={n.node_id}>
                    {n.node_name}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block font-mono text-[11px] text-slate-400">Seed</label>
              <input
                type="number"
                value={colSeed}
                onChange={(e) => setColSeed(e.target.value)}
                className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 font-mono text-xs text-slate-100"
              />
            </div>
            {colScenario === "S20" ? (
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="block font-mono text-[10px] text-slate-400">Sites</label>
                  <input
                    type="number"
                    value={colNumSites}
                    onChange={(e) => setColNumSites(e.target.value)}
                    className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2 py-1.5 font-mono text-xs text-slate-100"
                  />
                </div>
                <div>
                  <label className="block font-mono text-[10px] text-slate-400">Visits/Site</label>
                  <input
                    type="number"
                    value={colVisitsPerSite}
                    onChange={(e) => setColVisitsPerSite(e.target.value)}
                    className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2 py-1.5 font-mono text-xs text-slate-100"
                  />
                </div>
              </div>
            ) : (
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="block font-mono text-[10px] text-slate-400">Requests</label>
                  <input
                    type="number"
                    value={colRequests}
                    onChange={(e) => setColRequests(e.target.value)}
                    className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2 py-1.5 font-mono text-xs text-slate-100"
                  />
                </div>
                <div>
                  <label className="block font-mono text-[10px] text-slate-400">Bytes</label>
                  <input
                    type="number"
                    value={colPayloadBytes}
                    onChange={(e) => setColPayloadBytes(e.target.value)}
                    className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2 py-1.5 font-mono text-xs text-slate-100"
                  />
                </div>
              </div>
            )}
          </div>
          <div className="mt-4 flex justify-end">
            <button
              type="button"
              disabled={busy || !activeDeployment}
              onClick={() => void handleLaunchCollection()}
              className="rounded border border-cyan-500/60 bg-cyan-950/60 px-4 py-1.5 font-mono text-xs font-semibold text-cyan-200 hover:bg-cyan-900/60 disabled:opacity-40"
            >
              {busy ? "Collecting Dataset..." : `Collect ${colScenario} Dataset`}
            </button>
          </div>
        </Panel>
      )}

      {/* Executed & Active Attacks + Detail Inspector */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        <div className="lg:col-span-5">
          <Panel title={`Attack Executions (${attacks.length})`}>
            {attacks.length === 0 ? (
              <div className="py-6 text-center font-mono text-xs text-slate-400">
                No attacks executed yet. Launch a scenario above to record real observations and
                measurements.
              </div>
            ) : (
              <div className="space-y-2">
                {attacks.map((atk) => {
                  const active = selectedAttack?.id === atk.id;
                  return (
                    <div
                      key={atk.id}
                      onClick={() => setSelectedAttackId(atk.id)}
                      role="button"
                      tabIndex={0}
                      onKeyDown={(e) => {
                        if (e.key === "Enter" || e.key === " ") setSelectedAttackId(atk.id);
                      }}
                      className={`cursor-pointer rounded-lg border p-2.5 transition ${
                        active
                          ? "border-cyan-500/70 bg-cyan-950/30"
                          : "border-slate-800 bg-slate-950/60 hover:border-slate-700"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <div className="flex items-center gap-1.5">
                          <span className="rounded bg-slate-800 px-1.5 py-0.5 font-mono text-[10px] font-bold text-cyan-300">
                            {atk.scenario_id}
                          </span>
                          <span className="font-mono text-xs font-semibold text-slate-100">
                            {atk.name}
                          </span>
                        </div>
                        <StatusBadge variant={statusVariant(atk.status)} label={atk.status} />
                      </div>
                      <div className="mt-1 flex items-center justify-between font-mono text-[10px] text-slate-400">
                        <span>{atk.id}</span>
                        <ProvenanceBadge
                          mode={atk.mode === "simulated" ? "simulated" : "real"}
                        />
                      </div>
                      {atk.watchdog_tripped && (
                        <div className="mt-1 rounded border border-rose-500/50 bg-rose-950/60 px-2 py-0.5 font-mono text-[10px] text-rose-200">
                          WATCHDOG TRIPPED: {atk.watchdog_reason}
                        </div>
                      )}
                      {atk.status === "running" && (
                        <div className="mt-2 flex justify-end gap-2">
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              void handleRefreshSelected(atk.id);
                            }}
                            className="rounded border border-slate-700 bg-slate-900 px-2 py-0.5 font-mono text-[10px] text-slate-200"
                          >
                            Refresh
                          </button>
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              void handleStopAttack(atk.id);
                            }}
                            className="rounded border border-rose-500/60 bg-rose-950/70 px-2 py-0.5 font-mono text-[10px] text-rose-200"
                          >
                            Stop Attack
                          </button>
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
          </Panel>
        </div>

        <div className="lg:col-span-7">
          <Panel
            title={
              selectedAttack
                ? `${selectedAttack.scenario_id} — ${selectedAttack.name} (${selectedAttack.id})`
                : "Attack Telemetry & Results Inspector"
            }
            actions={
              selectedAttack ? (
                <div className="flex items-center gap-2">
                  <ProvenanceBadge
                    mode={selectedAttack.mode === "simulated" ? "simulated" : "real"}
                  />
                  <StatusBadge
                    variant={statusVariant(selectedAttack.status)}
                    label={selectedAttack.status}
                  />
                </div>
              ) : undefined
            }
          >
            {!selectedAttack ? (
              <div className="py-8 text-center font-mono text-xs text-slate-400">
                Select an executed attack to inspect its safety checks, measurements, statistical
                tests, and mandatory Limitations block.
              </div>
            ) : (
              <div className="space-y-3 text-xs">
                <p className="text-slate-300">{selectedAttack.objective}</p>

                {selectedAttack.watchdog_tripped && (
                  <div className="rounded border border-rose-500/60 bg-rose-950/60 p-2.5 font-mono text-xs text-rose-100">
                    <strong>WATCHDOG AUTO-HALT:</strong> {selectedAttack.watchdog_reason}
                  </div>
                )}

                {/* Relay Compromise metrics */}
                {selectedAttack.kind === "relay_compromise" && (
                  <div className="grid grid-cols-2 gap-2 md:grid-cols-4">
                    <div className="rounded border border-slate-800 bg-slate-950 p-2 font-mono">
                      <div className="text-[10px] text-slate-400">Client Circuits</div>
                      <div className="mt-0.5 text-sm font-bold text-slate-100">
                        {String(selectedMeasurements.total_client_circuits ?? 0)}
                      </div>
                    </div>
                    <div className="rounded border border-slate-800 bg-slate-950 p-2 font-mono">
                      <div className="text-[10px] text-slate-400">Via Guard</div>
                      <div className="mt-0.5 text-sm font-bold text-rose-300">
                        {fmtPct(selectedMeasurements.fraction_via_compromised_guard)}
                      </div>
                    </div>
                    <div className="rounded border border-slate-800 bg-slate-950 p-2 font-mono">
                      <div className="text-[10px] text-slate-400">Via Any Hop</div>
                      <div className="mt-0.5 text-sm font-bold text-amber-300">
                        {fmtPct(selectedMeasurements.fraction_via_compromised_any)}
                      </div>
                    </div>
                    <div className="rounded border border-slate-800 bg-slate-950 p-2 font-mono">
                      <div className="text-[10px] text-slate-400">End-to-End (G+E)</div>
                      <div className="mt-0.5 text-sm font-bold text-cyan-300">
                        {fmtPct(selectedMeasurements.fraction_end_to_end_compromised)}
                      </div>
                    </div>
                  </div>
                )}

                {circCheck && (
                  <div className="rounded border border-cyan-500/30 bg-cyan-950/20 p-2.5 font-mono text-[11px] text-cyan-100">
                    <strong>CIRC Event Direct Cross-Check:</strong>{" "}
                    {String(circCheck.guard_compromised_from_events ?? 0)} /{" "}
                    {String(circCheck.total_circuits_from_events ?? 0)} guard-compromised (
                    {fmtPct(circCheck.fraction_guard_from_events)}) ·{" "}
                    {circCheck.consistent_with_circuit_table ? "CONSISTENT" : "DIVERGENT"}
                  </div>
                )}

                {/* S22 Statistical Significance results */}
                {s22Stats && (
                  <div className="rounded border border-amber-500/30 bg-amber-950/20 p-2.5 font-mono text-xs">
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-amber-200">
                        S22 Statistical Significance Test (Fisher Exact + Wilson 95% CI)
                      </span>
                      <StatusBadge
                        variant={s22Stats.statistically_significant ? "ok" : "warning"}
                        label={
                          s22Stats.statistically_significant
                            ? "SIGNIFICANT (p < 0.05)"
                            : "NOT SIGNIFICANT"
                        }
                      />
                    </div>
                    <div className="mt-2 grid grid-cols-2 gap-2 md:grid-cols-4">
                      <div>
                        <span className="text-[10px] text-slate-400">Baseline Fail Rate</span>
                        <div className="text-slate-100">
                          {fmtPct(s22Stats.baseline_failure_rate)} (
                          {String(s22Stats.baseline_failures)}/{String(s22Stats.baseline_total)})
                        </div>
                      </div>
                      <div>
                        <span className="text-[10px] text-slate-400">Attack Fail Rate</span>
                        <div className="text-rose-300">
                          {fmtPct(s22Stats.attack_failure_rate)} (
                          {String(s22Stats.attack_failures)}/{String(s22Stats.attack_total)})
                        </div>
                      </div>
                      <div>
                        <span className="text-[10px] text-slate-400">Fisher p-value (1-sided)</span>
                        <div className="text-cyan-300">
                          {fmtNum(s22Stats.p_value_one_sided_increase, 6)}
                        </div>
                      </div>
                      <div>
                        <span className="text-[10px] text-slate-400">Kernel Dropped Pkts</span>
                        <div className="text-amber-300">
                          {String(selectedMeasurements.dropped_packets ?? 0)}
                        </div>
                      </div>
                    </div>
                  </div>
                )}

                {/* Safety validation checks */}
                {selectedSafety.checks && selectedSafety.checks.length > 0 && (
                  <div>
                    <div className="font-mono text-[10px] font-semibold uppercase text-slate-400">
                      Safety Validation
                    </div>
                    <div className="mt-1 space-y-1">
                      {selectedSafety.checks.map((chk, idx) => (
                        <div
                          key={`${chk.check}-${idx}`}
                          className="flex items-center justify-between gap-2 rounded border border-slate-800 bg-slate-950 px-2 py-1 font-mono text-[11px]"
                        >
                          <span className="text-slate-200">{chk.check}</span>
                          <span className={chk.passed ? "text-emerald-300" : "text-rose-300"}>
                            {chk.passed ? "PASS" : "FAIL"} — {chk.detail}
                          </span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {/* Structured Measurements & Observations Table */}
                {Object.keys(selectedAttack.measurements ?? {}).length > 0 && (
                  <div className="rounded border border-slate-800 bg-slate-950/70 p-2.5">
                    <div className="mb-1.5 font-mono text-[10px] font-semibold uppercase tracking-wider text-cyan-300">
                      Structured Attack Measurements &amp; Telemetry Breakdown
                    </div>
                    <div className="grid grid-cols-2 gap-1.5 font-mono text-[11px] sm:grid-cols-3">
                      {Object.entries(selectedAttack.measurements ?? {}).map(([k, v]) => (
                        <div
                          key={k}
                          className="rounded border border-slate-800/80 bg-onyx-bg px-2 py-1"
                        >
                          <div className="truncate text-[9px] uppercase text-slate-400">{k}</div>
                          <div className="truncate font-semibold text-cyan-200">
                            {typeof v === "number"
                              ? Number.isInteger(v)
                                ? String(v)
                                : v.toFixed(3)
                              : typeof v === "boolean"
                                ? v
                                  ? "TRUE"
                                  : "FALSE"
                                : String(v ?? "—")}
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {/* Raw Measurements & Results JSON */}
                <details className="rounded border border-slate-800 bg-slate-950/70 p-2">
                  <summary className="cursor-pointer font-mono text-[11px] text-slate-300">
                    Inspect Raw Measurements &amp; Observations JSON
                  </summary>
                  <pre className="mt-2 max-h-48 overflow-auto font-mono text-[10px] text-slate-300">
                    {JSON.stringify(
                      {
                        measurements: selectedAttack.measurements,
                        observations: selectedAttack.observations,
                        results: selectedAttack.results,
                      },
                      null,
                      2
                    )}
                  </pre>
                </details>

                {/* Mandatory Limitations Block */}
                <div className="rounded border border-amber-500/30 bg-amber-950/20 p-2.5">
                  <div className="font-mono text-[10px] font-semibold uppercase text-amber-300">
                    Mandatory Limitations &amp; Caveats
                  </div>
                  <ul className="mt-1 list-disc space-y-1 pl-4 text-xs text-amber-100/90">
                    {(selectedAttack.limitations ?? []).map((lim, i) => (
                      <li key={i}>{lim}</li>
                    ))}
                  </ul>
                </div>
              </div>
            )}
          </Panel>
        </div>
      </div>

      {/* Attack & Infrastructure Impact Breakdown (Per-Node, Cable, Satellite, Country) */}
      {/* Full Interactive Tunnel Attack, Compromise & Resilience Suite */}
      <TunnelAttackSuitePanel />

      <FailureImpactPanel />

      {/* Live Per-Packet / Header Breakdown Preview */}
      {recentPackets.length > 0 && (
        <Panel
          title="Per-Packet & Wire Header Breakdown (Latest Capture)"
          subtitle={recentCaptureLabel}
          mode="real"
          source="capture.service:tshark"
          actions={
            <button
              type="button"
              onClick={() => navigateWithContext("packet-intelligence")}
              className="rounded border border-cyan-600/70 bg-cyan-950/50 px-2 py-0.5 font-mono text-[10px] text-cyan-200 hover:bg-cyan-900"
            >
              Open Full Packet Intelligence →
            </button>
          }
        >
          <DataTable
            rows={recentPackets}
            rowKey={(p) => String(p.frame_number)}
            maxHeightClassName="max-h-56"
            searchPlaceholder="Filter IP, protocol, or TCP/TLS length…"
            searchFilter={(p, q) =>
              `${p.ip_src ?? ""} ${p.ip_dst ?? ""} ${p.frame_protocols ?? ""} ${p.info ?? ""}`
                .toLowerCase()
                .includes(q)
            }
            columns={
              [
                {
                  key: "frame",
                  header: "#",
                  align: "right",
                  sortValue: (p) => p.frame_number,
                  render: (p) => <span className="font-mono text-slate-400">{p.frame_number}</span>,
                },
                {
                  key: "src",
                  header: "Source → Dest",
                  render: (p) => {
                    const srcPort = p.tcp_srcport ?? p.udp_srcport;
                    const dstPort = p.tcp_dstport ?? p.udp_dstport;
                    return (
                      <span className="font-mono text-cyan-200">
                        {p.ip_src || "—"}{srcPort != null ? `:${srcPort}` : ""} → {p.ip_dst || "—"}{dstPort != null ? `:${dstPort}` : ""}
                      </span>
                    );
                  },
                },
                {
                  key: "proto",
                  header: "Protocol",
                  sortValue: (p) => p.frame_protocols ?? "",
                  render: (p) => (
                    <StatusBadge
                      variant="info"
                      label={String((p.frame_protocols || "tcp").split(":").pop() || "TCP").toUpperCase()}
                    />
                  ),
                },
                {
                  key: "len",
                  header: "Frame / TCP Len",
                  align: "right",
                  sortValue: (p) => p.frame_len ?? 0,
                  render: (p) => (
                    <span className="font-mono text-emerald-300">
                      {p.frame_len ?? 0} B / {p.tcp_len ?? 0} B
                    </span>
                  ),
                },
                {
                  key: "info",
                  header: "Header Info",
                  render: (p) => (
                    <span className="truncate font-mono text-[10px] text-slate-300">
                      {p.info || "—"}
                    </span>
                  ),
                },
              ] as Column<AttackPacketRow>[]
            }
          />
        </Panel>
      )}

      {/* Sortable Recorded Attacks & Packet Capture Ledger */}
      <Panel
        title="Recorded Attack Executions & Telemetry Summary"
        subtitle="Sortable table of all S13–S23 attacks, safety gates, and deep links into Packet Intelligence."
        mode="real"
        source="api:/attacks"
        actions={
          <button
            type="button"
            onClick={() => navigateWithContext("packet-intelligence")}
            className="rounded border border-indigo-600/70 bg-indigo-950/50 px-2.5 py-1 font-mono text-[11px] text-indigo-200 hover:bg-indigo-900/60"
          >
            Inspect Packet Headers →
          </button>
        }
      >
        <DataTable
          rows={attacks}
          rowKey={(r) => r.id}
          selectedKey={selectedAttackId}
          onRowClick={(r) => setSelectedAttackId(r.id)}
          searchPlaceholder="Filter scenario, attack kind, or status…"
          searchFilter={(r, q) =>
            `${r.scenario_id} ${r.kind} ${r.name} ${r.status}`.toLowerCase().includes(q)
          }
          maxHeightClass="max-h-64"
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
                header: "Attack Execution",
                sortValue: (r) => r.name,
                render: (r) => (
                  <div>
                    <div className="font-medium text-slate-100">{r.name}</div>
                    <div className="font-mono text-[10px] text-slate-400">{r.kind} · {r.id}</div>
                  </div>
                ),
              },
              {
                key: "status",
                header: "Status",
                sortValue: (r) => r.status,
                render: (r) => <StatusBadge variant={statusVariant(r.status)} label={r.status.toUpperCase()} />,
              },
              {
                key: "mode",
                header: "Mode",
                sortValue: (r) => r.mode,
                render: (r) => (
                  <ProvenanceBadge mode={(r.mode as "real" | "simulated" | "inferred") ?? "real"} />
                ),
              },
              {
                key: "watchdog",
                header: "Watchdog",
                sortValue: (r) => (r.watchdog_tripped ? 1 : 0),
                render: (r) => (
                  <StatusBadge
                    variant={r.watchdog_tripped ? "failed" : "ok"}
                    label={r.watchdog_tripped ? "TRIPPED" : "CLEAR"}
                  />
                ),
              },
            ] as Column<AttackRecordResponse>[]
          }
        />
      </Panel>
    </div>
  );
}
