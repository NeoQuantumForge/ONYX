import { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  ArrowUpRight,
  Compass,
  Globe2,
  MapPin,
  RefreshCw,
  Save,
  Search,
  Zap,
} from "lucide-react";
import { ProvenanceBadge } from "../components/ProvenanceBadge";
import {
  buildStageTelemetryDeltas,
  captureLiveGeoSnapshot,
  CircuitPaddingTelemetryCharts,
  FailureImpactPanel,
  GlobeGeoSidebar,
  LiveCommandDock,
  LiveWorldToggle,
  MASTER_14_VIVA_STAGES,
  MultiCountryBuilderPanel,
  NodeGeoControls,
  ProtocolQuickManager,
  TunnelAttackSuitePanel,
  UnifiedScenarioRunner,
  VivaShowcaseBar,
  VivaTeleprompterCard,
  type GlobeSidebarTab,
  type StageTelemetrySnapshot,
  type VivaPresetId,
} from "../features/geo-lab";
import { NODE_KIND_META } from "../features/topology-editor/palette";
import {
  GLOBE_KIND_VISUALS,
  GlobeViewport,
  NODE_STATUS_VISUALS,
  resolveNodeGlobeGeo,
  type InspectedGlobeEntity,
} from "../network-visualization";
import { useOperatorAuth } from "../hooks/useOperatorAuth";
import { useGeoStore } from "../stores/geoStore";
import { useRuntimeStore } from "../stores/runtimeStore";
import { useSystemStore } from "../stores/systemStore";
import { useTopologyStore } from "../stores/topologyStore";
import { useUiStore } from "../stores/uiStore";
import type { GeoBuildTopologyRequest, NodeModel, NodeRuntimeStatus } from "../types/api";

interface GlobeCoordEditorProps {
  node: NodeModel;
  topologyVersion: number;
  disabled: boolean;
  repositionMode: boolean;
  onToggleRepositionMode: () => void;
  onSaveGeo: (
    nodeId: string,
    lat: number,
    lon: number,
    basis: "illustrative" | "declared",
    baseVersion: number
  ) => Promise<void>;
  onOpenInArchitect: () => void;
}

function GlobeCoordEditor({
  node,
  topologyVersion,
  disabled,
  repositionMode,
  onToggleRepositionMode,
  onSaveGeo,
  onOpenInArchitect,
}: GlobeCoordEditorProps) {
  const { geo, isFallback } = resolveNodeGlobeGeo(node);
  const [latInput, setLatInput] = useState(String(geo.lat));
  const [lonInput, setLonInput] = useState(String(geo.lon));
  const [basis, setBasis] = useState<"illustrative" | "declared">(geo.basis);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    const parsedLat = Number(latInput);
    const parsedLon = Number(lonInput);
    if (
      Number.isNaN(parsedLat) ||
      Number.isNaN(parsedLon) ||
      parsedLat < -90 ||
      parsedLat > 90 ||
      parsedLon < -180 ||
      parsedLon > 180
    ) {
      setError("Latitude must be in [-90, 90] and longitude in [-180, 180].");
      return;
    }
    try {
      await onSaveGeo(node.id, parsedLat, parsedLon, basis, topologyVersion);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save globe coordinates");
    }
  };

  return (
    <form onSubmit={(e) => void handleSubmit(e)} className="space-y-2 text-xs">
      <div className="flex items-center justify-between gap-2">
        <span className="font-mono text-[10px] font-semibold uppercase tracking-wider text-cyan-300">
          Globe Placement
        </span>
        {isFallback && (
          <span className="rounded border border-amber-600/60 bg-amber-950/50 px-1.5 py-0.5 font-mono text-[9px] text-amber-200">
            AUTO-ILLUSTRATIVE
          </span>
        )}
      </div>

      <div className="grid grid-cols-2 gap-2">
        <label className="block">
          <span className="font-mono text-[10px] text-slate-400">Latitude</span>
          <input
            aria-label="Globe Latitude"
            type="number"
            step="0.01"
            min={-90}
            max={90}
            value={latInput}
            onChange={(e) => setLatInput(e.target.value)}
            className="mt-0.5 w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1 font-mono text-xs text-slate-100 focus:border-cyan-500 focus:outline-none"
          />
        </label>
        <label className="block">
          <span className="font-mono text-[10px] text-slate-400">Longitude</span>
          <input
            aria-label="Globe Longitude"
            type="number"
            step="0.01"
            min={-180}
            max={180}
            value={lonInput}
            onChange={(e) => setLonInput(e.target.value)}
            className="mt-0.5 w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1 font-mono text-xs text-slate-100 focus:border-cyan-500 focus:outline-none"
          />
        </label>
      </div>

      <label className="block">
        <span className="font-mono text-[10px] text-slate-400">Coordinate Basis</span>
        <select
          aria-label="Coordinate Basis"
          value={basis}
          onChange={(e) => setBasis(e.target.value as "illustrative" | "declared")}
          className="mt-0.5 w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1 font-mono text-xs text-slate-100 focus:border-cyan-500 focus:outline-none"
        >
          <option value="illustrative">illustrative (lab placement)</option>
          <option value="declared">declared (explicit coordinates)</option>
        </select>
      </label>

      {error && (
        <div className="rounded border border-rose-700/70 bg-rose-950/60 p-2 font-mono text-[10px] text-rose-200">
          {error}
        </div>
      )}

      <div className="flex flex-wrap items-center gap-1.5">
        <button
          type="submit"
          disabled={disabled}
          className="inline-flex flex-1 items-center justify-center gap-1 rounded border border-cyan-600 bg-cyan-950/70 px-2.5 py-1.5 font-mono text-[11px] font-medium text-cyan-200 hover:bg-cyan-900 disabled:opacity-50"
        >
          <Save className="h-3.5 w-3.5" />
          Save Position
        </button>
        <button
          type="button"
          disabled={disabled}
          onClick={onToggleRepositionMode}
          className={`inline-flex items-center gap-1 rounded border px-2 py-1.5 font-mono text-[11px] disabled:opacity-50 ${
            repositionMode
              ? "border-emerald-400 bg-emerald-950/80 text-emerald-200"
              : "border-onyx-border bg-onyx-bg text-slate-200 hover:border-cyan-500/60"
          }`}
        >
          <MapPin className="h-3.5 w-3.5" />
          {repositionMode ? "Placing…" : "Pick on Globe"}
        </button>
      </div>

      <button
        type="button"
        onClick={onOpenInArchitect}
        className="inline-flex w-full items-center justify-center gap-1 rounded border border-slate-700 bg-onyx-bg px-2.5 py-1.5 font-mono text-[11px] text-slate-200 hover:border-cyan-500/60 hover:text-cyan-200"
      >
        Open Selected in Architect
        <ArrowUpRight className="h-3.5 w-3.5" />
      </button>
    </form>
  );
}

export function GlobeModePage() {
  const health = useSystemStore((s) => s.health);
  const resources = useSystemStore((s) => s.resources);

  const selectedNodeId = useUiStore((s) => s.selectedNodeId);
  const setSelectedNodeId = useUiStore((s) => s.setSelectedNodeId);
  const setActiveSection = useUiStore((s) => s.setActiveSection);
  const zenPresentationMode = useUiStore((s) => s.zenPresentationMode);
  const toggleZenPresentationMode = useUiStore((s) => s.toggleZenPresentationMode);

  const topologies = useTopologyStore((s) => s.topologies);
  const activeTopology = useTopologyStore((s) => s.activeTopology);
  const activeTopologyId = useTopologyStore((s) => s.activeTopologyId);
  const version = useTopologyStore((s) => s.version);
  const nodesMap = useTopologyStore((s) => s.nodes);
  const linksMap = useTopologyStore((s) => s.links);
  const selectedLinkId = useTopologyStore((s) => s.selectedLinkId);
  const mutating = useTopologyStore((s) => s.mutating);
  const conflictNotice = useTopologyStore((s) => s.conflictNotice);
  const lastError = useTopologyStore((s) => s.lastError);
  const loadTopologyList = useTopologyStore((s) => s.loadTopologyList);
  const loadTopology = useTopologyStore((s) => s.loadTopology);
  const updateNode = useTopologyStore((s) => s.updateNode);
  const clearConflictNotice = useTopologyStore((s) => s.clearConflictNotice);
  const clearError = useTopologyStore((s) => s.clearError);

  const nodeRuntime = useRuntimeStore((s) => s.nodeRuntime);
  const circuits = useRuntimeStore((s) => s.circuits);
  const partitions = useRuntimeStore((s) => s.partitions);
  const linkThroughputBps = useRuntimeStore((s) => s.linkThroughputBps);

  // Phase 14 Geo-Infrastructure Store
  const geoTheme = useGeoStore((s) => s.theme);
  const setGeoTheme = useGeoStore((s) => s.setTheme);
  const showSubseaCables = useGeoStore((s) => s.showSubseaCables);
  const setShowSubseaCables = useGeoStore((s) => s.setShowSubseaCables);
  const showSatellites = useGeoStore((s) => s.showSatellites);
  const setShowSatellites = useGeoStore((s) => s.setShowSatellites);
  const showJurisdictionOverlay = useGeoStore((s) => s.showJurisdictionOverlay);
  const setShowJurisdictionOverlay = useGeoStore((s) => s.setShowJurisdictionOverlay);
  const showConfluxOverlay = useGeoStore((s) => s.showConfluxOverlay);
  const setShowConfluxOverlay = useGeoStore((s) => s.setShowConfluxOverlay);
  const geoCountries = useGeoStore((s) => s.countries);
  const geoCables = useGeoStore((s) => s.cables);
  const geoSatellites = useGeoStore((s) => s.satellites);
  const geoSatelliteShells = useGeoStore((s) => s.satelliteShells);
  const geoCensorship = useGeoStore((s) => s.censorship);
  const geoNodes = useGeoStore((s) => s.nodes);
  const geoLinkPhysics = useGeoStore((s) => s.linkPhysics);
  const geoRisks = useGeoStore((s) => s.jurisdictionRisks);
  const geoConflux = useGeoStore((s) => s.conflux);
  const geoCommands = useGeoStore((s) => s.activeCommands);
  const geoBgpHijack = useGeoStore((s) => s.bgpHijack);
  const geoRpkiDefense = useGeoStore((s) => s.rpkiDefense);
  const geoOnionPow = useGeoStore((s) => s.onionPow);
  const geoCircuitPadding = useGeoStore((s) => s.circuitPadding);
  const geoCircuitXrays = useGeoStore((s) => s.circuitXrays);
  const geoLiveWorld = useGeoStore((s) => s.liveWorld);
  const geoAgencyTradecraft = useGeoStore((s) => s.agencyTradecraft);
  const geoMutating = useGeoStore((s) => s.mutating);
  const geoError = useGeoStore((s) => s.error);
  const lastCameraFocus = useGeoStore((s) => s.lastCameraFocus);
  const loadGeoState = useGeoStore((s) => s.loadGeoState);
  const focusCamera = useGeoStore((s) => s.focusCamera);
  const clearGeoError = useGeoStore((s) => s.clearError);
  const buildMultiCountryTopology = useGeoStore((s) => s.buildMultiCountryTopology);
  const pinNodeCountry = useGeoStore((s) => s.pinNodeCountry);
  const applyDistancePhysics = useGeoStore((s) => s.applyDistancePhysics);
  const toggleCable = useGeoStore((s) => s.toggleCable);
  const toggleSatellite = useGeoStore((s) => s.toggleSatellite);
  const toggleSatelliteShell = useGeoStore((s) => s.toggleSatelliteShell);
  const setNodeTransport = useGeoStore((s) => s.setNodeTransport);
  const setCountryCensorship = useGeoStore((s) => s.setCountryCensorship);
  const setCountryBypass = useGeoStore((s) => s.setCountryBypass);
  const enableConflux = useGeoStore((s) => s.enableConflux);
  const disableConflux = useGeoStore((s) => s.disableConflux);
  const executeCommand = useGeoStore((s) => s.executeCommand);
  const clearCommand = useGeoStore((s) => s.clearCommand);
  const triggerBgpHijack = useGeoStore((s) => s.triggerBgpHijack);
  const setRpkiCounterRaptor = useGeoStore((s) => s.setRpkiCounterRaptor);
  const setOnionIntroFlood = useGeoStore((s) => s.setOnionIntroFlood);
  const setOnionPowDefense = useGeoStore((s) => s.setOnionPowDefense);
  const setCircuitPadding = useGeoStore((s) => s.setCircuitPadding);
  const exportResearchBundle = useGeoStore((s) => s.exportResearchBundle);
  const setAgencyProfile = useGeoStore((s) => s.setAgencyProfile);
  const triggerAgencyOperation = useGeoStore((s) => s.triggerAgencyOperation);
  const resetGeoAll = useGeoStore((s) => s.resetAll);

  const [nodeSearch, setNodeSearch] = useState("");
  const [repositionMode, setRepositionMode] = useState(false);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [sidebarTab, setSidebarTab] = useState<GlobeSidebarTab>("nodes");
  const [builderOpen, setBuilderOpen] = useState(false);
  const [scenariosOpen, setScenariosOpen] = useState(true);
  const [impactOpen, setImpactOpen] = useState(true);
  const [protocolsOpen, setProtocolsOpen] = useState(false);
  const [inspectedEntity, setInspectedEntity] = useState<InspectedGlobeEntity | null>(null);
  const [stageBeforeSnapshot, setStageBeforeSnapshot] = useState<StageTelemetrySnapshot | null>(null);
  const [vivaState, setVivaState] = useState<{
    preset: VivaPresetId;
    currentStep: number;
    runningStep: boolean;
    autoPlaying: boolean;
    progressPct: number;
    remainingSec: number;
    runStep: (stepId: number) => void;
  }>({
    preset: "master14",
    currentStep: 0,
    runningStep: false,
    autoPlaying: false,
    progressPct: 0,
    remainingSec: 25,
    runStep: () => undefined,
  });

  useEffect(() => {
    void loadTopologyList(true);
  }, [loadTopologyList]);

  useEffect(() => {
    void loadGeoState(activeTopologyId);
  }, [activeTopologyId, version, loadGeoState]);

  const nodesList = useMemo(() => Object.values(nodesMap), [nodesMap]);
  const linksList = useMemo(() => Object.values(linksMap), [linksMap]);
  const selectedNode = selectedNodeId ? nodesMap[selectedNodeId] ?? null : null;
  const selectedRuntime = selectedNode ? nodeRuntime[selectedNode.id] : undefined;
  const selectedStatus: NodeRuntimeStatus = selectedRuntime?.status ?? "defined";
  const selectedStatusVisual = NODE_STATUS_VISUALS[selectedStatus];
  const { ensureAuthorized: ensureAuth } = useOperatorAuth();
  const navigateWithContext = useUiStore((s) => s.navigateWithContext);

  const activeProfile =
    resources?.admission.profile ?? health?.active_profile ?? "lightweight";
  const lightweightMode = activeProfile === "lightweight";

  const filteredNodes = useMemo(() => {
    const q = nodeSearch.trim().toLowerCase();
    if (!q) return nodesList;
    return nodesList.filter(
      (n) =>
        n.name.toLowerCase().includes(q) ||
        n.kind.toLowerCase().includes(q) ||
        n.id.toLowerCase().includes(q) ||
        (geoNodes[n.id]?.country_code ?? "").toLowerCase().includes(q)
    );
  }, [nodesList, nodeSearch, geoNodes]);

  const handleSaveGlobePosition = async (
    nodeId: string,
    lat: number,
    lon: number,
    basis: "illustrative" | "declared",
    baseVersion?: number
  ) => {
    if (!ensureAuth()) return;
    const existing = nodesMap[nodeId];
    if (!existing) return;
    const updated = await updateNode(
      nodeId,
      {
        layout: {
          architect: existing.layout?.architect ?? null,
          globe: { lat, lon, basis },
        },
      },
      baseVersion
    );
    if (updated) {
      setRepositionMode(false);
      setStatusMessage(
        `Updated globe position for '${updated.name}' to (${lat}, ${lon}) [${basis}].`
      );
    }
  };

  const handleBuildMultiCountry = async (payload: GeoBuildTopologyRequest) => {
    if (!ensureAuth()) return;
    const createdId = await buildMultiCountryTopology(payload);
    if (createdId) {
      await loadTopologyList(false);
      await loadTopology(createdId);
      setBuilderOpen(false);
      setStatusMessage(`Built multi-country topology '${payload.name}' with distance physics.`);
    }
  };

  // Deterministic Viva Showcase runner (Master 14-Stage + Knockout 5-Min + Classic Geo)
  const handleVivaStep = useCallback(
    async (stepId: number, preset: VivaPresetId): Promise<string> => {
      if (!ensureAuth()) {
        return "Authenticate with the ONYX operator token to run Viva Mode.";
      }
      setStageBeforeSnapshot(captureLiveGeoSnapshot(useGeoStore.getState()));

      if (preset === "master14") {
        let topoId = useTopologyStore.getState().activeTopologyId;

        if (stepId === 1) {
          setGeoTheme("obsidian-monochrome");
          setShowJurisdictionOverlay(false);
          const createdId = await buildMultiCountryTopology({
            name: "onyx-master14-global-tor",
            description:
              "Phase 18 Master 14-Stage Multi-Country Topology (RU, CN, AU, BR, AR, DE, SG, US)",
            tor_backend: "namespaced",
            clients: 2,
            bridges: 2,
            guards: 3,
            middles: 3,
            exits: 2,
            onion_services: 1,
            authorities: 2,
            country_codes: ["RU", "CN", "AU", "BR", "AR", "DE", "SG", "US"],
            role_countries: {
              clients: ["CN", "RU"],
              bridges: ["SG", "DE"],
              guards: ["DE", "BR", "SG"],
              middles: ["AR", "AU", "DE"],
              exits: ["US", "AU"],
              onion_services: ["BR"],
            },
            apply_physics: true,
          });
          if (createdId) {
            await loadTopologyList(false);
            await loadTopology(createdId);
          }
          return "Stage 1: Provisioned 8-nation multi-instance Tor topology across RU, CN, AU, BR, AR, DE, SG & US.";
        }

        if (!topoId) {
          const createdId = await buildMultiCountryTopology({
            name: "onyx-master14-global-tor",
            description:
              "Phase 18 Master 14-Stage Multi-Country Topology (RU, CN, AU, BR, AR, DE, SG, US)",
            tor_backend: "namespaced",
            clients: 2,
            bridges: 2,
            guards: 3,
            middles: 3,
            exits: 2,
            onion_services: 1,
            authorities: 2,
            country_codes: ["RU", "CN", "AU", "BR", "AR", "DE", "SG", "US"],
            apply_physics: true,
          });
          if (createdId) {
            topoId = createdId;
            await loadTopologyList(false);
            await loadTopology(createdId);
          }
        }

        if (stepId === 2) {
          if (topoId) await applyDistancePhysics(topoId);
          return "Stage 2: Enforced great-circle & subsea fiber RTT (~200 km/ms) into kernel tc netem.";
        }
        if (stepId === 3) {
          await loadGeoState(topoId);
          const xray = useGeoStore.getState().circuitXrays[0];
          if (xray) {
            setInspectedEntity({ kind: "circuit", xray });
          }
          return "Stage 3: Opened 3-Layer Cryptographic Onion-Peel X-Ray (Client → Guard L3 → Middle L2 → Exit L1).";
        }
        if (stepId === 4) {
          setInspectedEntity(null);
          setSidebarTab("risk");
          await enableConflux(topoId);
          return "Stage 4: Activated Conflux Proposal 329 dual disjoint multipath circuits.";
        }
        if (stepId === 5) {
          setSidebarTab("cables");
          await toggleCable("marea", "severed", topoId);
          return "Stage 5: Severed MAREA subsea cable (100% loss) & triggered automatic failover.";
        }
        if (stepId === 6) {
          await toggleCable("marea", "operational", topoId);
          await setAgencyProfile("five_eyes", null, topoId);
          await triggerAgencyOperation({
            operationId: "subsea_tap",
            action: "attack",
            cableId: "marea",
            topologyId: topoId,
          });
          await triggerAgencyOperation({
            operationId: "subsea_tap",
            action: "mitigate",
            cableId: "marea",
            topologyId: topoId,
          });
          return "Stage 6: Placed Five Eyes subsea cable splitter tap, then mitigated via disjoint/LEO routing.";
        }
        if (stepId === 7) {
          setSidebarTab("satellites");
          await triggerAgencyOperation({
            operationId: "satellite_jam_spoof",
            action: "attack",
            satelliteId: "leo-atlantic-1",
            spoofMode: "jamming",
            topologyId: topoId,
          });
          await triggerAgencyOperation({
            operationId: "satellite_jam_spoof",
            action: "mitigate",
            satelliteId: "leo-atlantic-1",
            topologyId: topoId,
          });
          return "Stage 7: Simulated LEO RF jamming/spoofing hijack & authenticated subsea/multi-shell failover.";
        }
        if (stepId === 8) {
          setSidebarTab("censorship");
          await setAgencyProfile("sovereign_dpi", null, topoId);
          const clientCc =
            Object.values(useGeoStore.getState().nodes).find((n) => n.kind === "tor_client")
              ?.country_code ?? "CN";
          await setCountryCensorship(clientCc, "active_probing_obfs4_block", topoId);
          await setCountryBypass(clientCc, "webtunnel", topoId);
          return `Stage 8: Enforced National DPI firewall in ${clientCc} & pierced via WebTunnel HTTPS bridge.`;
        }
        if (stepId === 9) {
          setShowJurisdictionOverlay(true);
          await executeCommand("timing_correlation", topoId, selectedNodeId);
          await executeCommand("website_fingerprinting", topoId, selectedNodeId);
          return "Stage 9: Launched E2E Timing Correlation & Website Fingerprinting probes.";
        }
        if (stepId === 10) {
          setShowJurisdictionOverlay(false);
          await setCircuitPadding({
            enabled: true,
            profile: "interspace_wf_hs",
            topologyId: topoId,
          });
          await executeCommand("s25_cover_traffic", topoId, selectedNodeId);
          return "Stage 10: Engaged Adaptive Circuit Padding (CIRCPAD) & S25 Cover Traffic defense.";
        }
        if (stepId === 11) {
          await triggerAgencyOperation({
            operationId: "flow_watermark",
            action: "attack",
            topologyId: topoId,
          });
          await triggerAgencyOperation({
            operationId: "flow_watermark",
            action: "mitigate",
            topologyId: topoId,
          });
          return "Stage 11: Injected Active Flow Watermark, then destroyed cadence via S26 Shaping + CIRCPAD.";
        }
        if (stepId === 12) {
          await executeCommand("guard_sybil_eclipse", topoId, selectedNodeId);
          await triggerAgencyOperation({
            operationId: "rogue_exit_tamper",
            action: "attack",
            topologyId: topoId,
          });
          await executeCommand("s24_node_isolation", topoId, selectedNodeId);
          await triggerAgencyOperation({
            operationId: "rogue_exit_tamper",
            action: "mitigate",
            topologyId: topoId,
          });
          return "Stage 12: Neutralized Guard/Sybil Eclipse & Rogue Exit Tampering via S24 + .onion Isolation.";
        }
        if (stepId === 13) {
          setSidebarTab("risk");
          await triggerBgpHijack({
            rogueCountryCode: "RU",
            targetRole: "guard",
            asymmetricRaptor: true,
            topologyId: topoId,
          });
          await setRpkiCounterRaptor(true, topoId);
          return "Stage 13: Launched RAPTOR BGP sub-prefix hijack & deflected via RPKI/ROV + Counter-RAPTOR.";
        }
        if (stepId === 14) {
          await setOnionIntroFlood({
            active: true,
            floodRateRps: 1600,
            topologyId: topoId,
          });
          await triggerAgencyOperation({
            operationId: "onion_guard_discovery",
            action: "attack",
            topologyId: topoId,
          });
          await setOnionPowDefense({
            powEnabled: true,
            powQueueRate: 250,
            powQueueBurst: 2500,
            topologyId: topoId,
          });
          await triggerAgencyOperation({
            operationId: "onion_guard_discovery",
            action: "mitigate",
            topologyId: topoId,
          });
          const bundle = await exportResearchBundle(topoId, true);
          return bundle
            ? `Stage 14: Defended .onion with Equi-X PoW + Vanguards & exported ${bundle.filename}.`
            : "Stage 14: Defended .onion with Equi-X PoW + Vanguards & requested Research Bundle.";
        }
        return "Master 14-Stage Viva Showcase complete.";
      }

      if (stepId === 1) {
        setGeoTheme("obsidian-monochrome");
        setShowJurisdictionOverlay(false);
        const createdId = await buildMultiCountryTopology({
          name: preset === "knockout" ? "onyx-knockout-viva-tor" : "onyx-viva-global-tor",
          description:
            preset === "knockout"
              ? "Deterministic Phase 17 Knockout 5-Minute Viva Multi-Country Topology"
              : "Deterministic Phase 14 Viva Multi-Country Topology",
          tor_backend: "namespaced",
          clients: 1,
          bridges: 1,
          guards: 2,
          middles: 3,
          exits: 2,
          onion_services: 1,
          authorities: 2,
          country_codes: ["PK", "DE", "CH", "US", "GB", "FR", "SG", "JP"],
          apply_physics: true,
        });
        if (createdId) {
          await loadTopologyList(false);
          await loadTopology(createdId);
          await applyDistancePhysics(createdId);
        }
        return "Step 1: Built multi-country Tor topology & applied ~200 km/ms real subsea fiber RTT physics.";
      }

      const topoId = useTopologyStore.getState().activeTopologyId;

      if (preset === "knockout") {
        if (stepId === 2) {
          setSidebarTab("cables");
          await toggleCable("marea", "severed", topoId);
          return "Step 2: Severed MAREA transatlantic subsea cable — pan to break & LEO/satellite failover active.";
        }
        if (stepId === 3) {
          setSidebarTab("censorship");
          const clientCountry =
            Object.values(useGeoStore.getState().nodes).find((n) => n.kind === "tor_client")
              ?.country_code ?? "PK";
          await setCountryCensorship(clientCountry, "active_probing_obfs4_block", topoId);
          await setCountryBypass(clientCountry, "webtunnel", topoId);
          return `Step 3: Activated National DPI on ${clientCountry} & pierced via WebTunnel HTTPS TLS 1.3 bypass.`;
        }
        if (stepId === 4) {
          setSidebarTab("risk");
          setShowJurisdictionOverlay(true);
          await triggerBgpHijack({
            rogueCountryCode: "RU",
            targetRole: "guard",
            asymmetricRaptor: true,
            topologyId: topoId,
          });
          await setRpkiCounterRaptor(true, topoId);
          return "Step 4: Launched BGP Prefix Hijack + RAPTOR, then engaged RPKI/ROV & Counter-RAPTOR evacuation.";
        }
        if (stepId === 5) {
          setShowJurisdictionOverlay(false);
          await setOnionIntroFlood({
            active: true,
            floodRateRps: 1600,
            topologyId: topoId,
          });
          await setOnionPowDefense({
            powEnabled: true,
            powQueueRate: 250,
            powQueueBurst: 2500,
            topologyId: topoId,
          });
          await setCircuitPadding({
            enabled: true,
            profile: "interspace_wf_hs",
            topologyId: topoId,
          });
          return "Step 5: Flooded .onion Intro Points, then engaged Equi-X PoW Defense + CIRCPAD Adaptive Padding.";
        }
        if (stepId === 6) {
          const bundle = await exportResearchBundle(topoId, true);
          if (bundle) {
            return `Step 6: Exported ${bundle.filename} (${bundle.pcapng_files.length} .pcapng + Wireshark profile + Jupyter notebook, SHA-256 ${bundle.sha256.slice(0, 10)}…).`;
          }
          return "Step 6: Research bundle export requested.";
        }
        return "Knockout 5-Minute Viva Showcase complete.";
      }

      // Classic Geo Viva sequence (Phase 14 backwards compatibility)
      if (stepId === 2) {
        setSidebarTab("cables");
        await toggleCable("marea", "severed", topoId);
        return "Step 2: Severed MAREA transatlantic cable — camera panned to break & circuits failed over.";
      }
      if (stepId === 3) {
        setSidebarTab("satellites");
        await toggleSatelliteShell("LEO", "offline", topoId);
        await toggleSatelliteShell("LEO", "operational", topoId);
        return "Step 3: Toggled LEO orbital shell OFF→ON — demonstrated MEO/fiber failover & recovery.";
      }
      if (stepId === 4) {
        setGeoTheme("jurisdiction-risk-heatmap");
        setShowJurisdictionOverlay(true);
        setSidebarTab("risk");
        await executeCommand("timing_correlation", topoId, selectedNodeId);
        return "Step 4: Launched E2E Timing Correlation beam + Jurisdiction Risk Heatmap overlay.";
      }
      if (stepId === 5) {
        setGeoTheme("obsidian-monochrome");
        setShowJurisdictionOverlay(false);
        await executeCommand("s24_node_isolation", topoId, selectedNodeId);
        await executeCommand("s25_cover_traffic", topoId, selectedNodeId);
        return "Step 5: Deployed S24 Node Isolation containment shield & S25 ONYX Cover Traffic stream.";
      }
      if (stepId === 6) {
        setSidebarTab("censorship");
        const clientCountry =
          Object.values(useGeoStore.getState().nodes).find((n) => n.kind === "tor_client")
            ?.country_code ?? "PK";
        await setCountryCensorship(clientCountry, "active_probing_obfs4_block", topoId);
        await setCountryBypass(clientCountry, "webtunnel", topoId);
        await enableConflux(topoId);
        return `Step 6: Enabled National DPI on ${clientCountry}, pierced via WebTunnel TLS 1.3 & activated Conflux 2×.`;
      }
      return "Viva sequence complete.";
    },
    [
      ensureAuth,
      setGeoTheme,
      setShowJurisdictionOverlay,
      buildMultiCountryTopology,
      loadTopologyList,
      loadTopology,
      applyDistancePhysics,
      toggleCable,
      toggleSatelliteShell,
      executeCommand,
      selectedNodeId,
      setCountryCensorship,
      setCountryBypass,
      enableConflux,
      triggerBgpHijack,
      setRpkiCounterRaptor,
      setOnionIntroFlood,
      setOnionPowDefense,
      setCircuitPadding,
      exportResearchBundle,
      loadGeoState,
      setAgencyProfile,
      triggerAgencyOperation,
    ]
  );

  const handleVivaReset = useCallback(async () => {
    if (!ensureAuth()) return;
    setGeoTheme("obsidian-monochrome");
    setShowJurisdictionOverlay(false);
    await resetGeoAll();
    setInspectedEntity(null);
    setSidebarTab("nodes");
  }, [ensureAuth, setGeoTheme, setShowJurisdictionOverlay, resetGeoAll]);

  const nodesInspectorSlot = (
    <>
      {selectedNode && version !== null ? (
        <div className="space-y-2.5 border-b border-onyx-border pb-3">
          <div className="flex items-start justify-between gap-2">
            <div className="min-w-0">
              <div
                data-testid="globe-selected-node-name"
                className="truncate font-mono text-sm font-semibold text-slate-100"
              >
                {selectedNode.name}
              </div>
              <div className="font-mono text-[10px] text-slate-400">
                {NODE_KIND_META[selectedNode.kind].label} ·{" "}
                {GLOBE_KIND_VISUALS[selectedNode.kind].legendLabel}
              </div>
            </div>
            <ProvenanceBadge
              mode={selectedNode.execution === "simulated" ? "simulated" : "real"}
            />
          </div>

          <div className="flex flex-wrap items-center gap-1.5 font-mono text-[10px]">
            <span
              data-testid="globe-selected-status"
              data-runtime-status={selectedStatus}
              data-status-color={selectedStatusVisual.hex}
              className={`rounded border px-1.5 py-0.5 font-semibold ${selectedStatusVisual.badgeClass}`}
            >
              {selectedStatusVisual.label}
            </span>
            {selectedNode.kind === "adversary" && (
              <span className="rounded border border-rose-500/70 bg-rose-950 px-1.5 py-0.5 text-rose-200">
                SIMULATED INTENT
              </span>
            )}
            {selectedRuntime?.simulatedCompromise && (
              <span className="rounded border border-rose-500 bg-rose-950 px-1.5 py-0.5 text-rose-200">
                SIMULATED COMPROMISE
              </span>
            )}
            {selectedRuntime?.introRole && (
              <span className="rounded border border-dashed border-fuchsia-400 bg-fuchsia-950/70 px-1.5 py-0.5 text-fuchsia-200">
                INTRO
              </span>
            )}
            {selectedRuntime?.rendRole && (
              <span className="rounded border border-dashed border-pink-400 bg-pink-950/70 px-1.5 py-0.5 text-pink-200">
                REND
              </span>
            )}
          </div>

          {selectedRuntime && selectedRuntime.torFlags.length > 0 && (
            <div className="font-mono text-[10px] text-slate-400">
              Consensus flags:{" "}
              <span className="text-cyan-300">{selectedRuntime.torFlags.join(", ")}</span>
            </div>
          )}

          {/* Phase 14 Per-Node Country Pinning, AS/Bloc Tag & Satellite/Fiber Transport */}
          {activeTopologyId && geoCountries.length > 0 && (
            <NodeGeoControls
              nodeId={selectedNode.id}
              geoMeta={geoNodes[selectedNode.id]}
              countries={geoCountries}
              mutating={geoMutating || mutating}
              onPinCountry={(cc) => {
                if (!ensureAuth()) return;
                void pinNodeCountry(activeTopologyId, selectedNode.id, cc).then(() =>
                  loadTopology(activeTopologyId)
                );
              }}
              onChangeTransport={(transport) => {
                if (!ensureAuth()) return;
                void setNodeTransport(selectedNode.id, transport, activeTopologyId);
              }}
            />
          )}

          <GlobeCoordEditor
            key={`${selectedNode.id}:${selectedNode.layout?.globe?.lat ?? "auto"}:${selectedNode.layout?.globe?.lon ?? "auto"}:${selectedNode.layout?.globe?.basis ?? "illustrative"}`}
            node={selectedNode}
            topologyVersion={version}
            disabled={mutating}
            repositionMode={repositionMode}
            onToggleRepositionMode={() => setRepositionMode((v) => !v)}
            onSaveGeo={async (nodeId, lat, lon, basis, baseVer) => {
              await handleSaveGlobePosition(nodeId, lat, lon, basis, baseVer);
            }}
            onOpenInArchitect={() => setActiveSection("network-architect")}
          />
        </div>
      ) : (
        <div className="rounded border border-dashed border-onyx-border bg-onyx-bg/60 p-2.5 font-mono text-[11px] text-slate-400">
          Click any node glyph, submarine cable, satellite, or circuit arc on the 3D globe to
          inspect live telemetry, onion layers, or pin countries.
        </div>
      )}

      {/* Synchronized Node & Runtime Directory */}
      <div className="flex min-h-0 flex-1 flex-col gap-2">
        <div className="flex items-center justify-between font-mono text-[10px] font-semibold uppercase tracking-wider text-slate-400">
          <span>Synchronized Nodes ({nodesList.length})</span>
          <span className="text-slate-500">v{version ?? 0}</span>
        </div>

        <div className="relative">
          <Search className="pointer-events-none absolute left-2 top-2 h-3.5 w-3.5 text-slate-500" />
          <input
            aria-label="Filter globe nodes"
            type="text"
            placeholder="Filter by name, kind, or country…"
            value={nodeSearch}
            onChange={(e) => setNodeSearch(e.target.value)}
            className="w-full rounded border border-onyx-border bg-onyx-bg py-1 pl-7 pr-2 font-mono text-xs text-slate-100 placeholder:text-slate-600 focus:border-cyan-500 focus:outline-none"
          />
        </div>

        <div
          data-testid="globe-node-list"
          className="min-h-0 flex-1 space-y-1 overflow-y-auto pr-0.5"
        >
          {filteredNodes.map((node) => {
            const rt = nodeRuntime[node.id];
            const st: NodeRuntimeStatus = rt?.status ?? "defined";
            const stVis = NODE_STATUS_VISUALS[st];
            const meta = NODE_KIND_META[node.kind];
            const gMeta = geoNodes[node.id];
            const isSelected = node.id === selectedNodeId;
            const { geo } = resolveNodeGlobeGeo(node);
            return (
              <button
                key={node.id}
                type="button"
                data-testid={`globe-node-item-${node.name}`}
                data-runtime-status={st}
                data-status-color={stVis.hex}
                onClick={() => setSelectedNodeId(node.id)}
                className={`flex w-full items-center justify-between gap-2 rounded border px-2 py-1.5 text-left font-mono text-[11px] transition ${
                  isSelected
                    ? "border-cyan-400 bg-cyan-950/50 text-cyan-100"
                    : "border-slate-800 bg-onyx-bg/80 text-slate-200 hover:border-slate-600"
                }`}
              >
                <div className="flex min-w-0 items-center gap-2">
                  <span
                    className="h-2.5 w-2.5 shrink-0 rounded-full"
                    style={{ backgroundColor: stVis.hex }}
                    title={`Status: ${stVis.label}`}
                  />
                  <div className="min-w-0">
                    <div className="truncate font-semibold">
                      {node.name}{" "}
                      {gMeta && (
                        <span className="text-[9px] font-normal text-cyan-300">
                          [{gMeta.country_code}]
                        </span>
                      )}
                    </div>
                    <div className="truncate text-[9px] text-slate-400">
                      {meta.shortBadge} · {geo.lat.toFixed(1)}°, {geo.lon.toFixed(1)}°
                      {gMeta ? ` · ${gMeta.as_number}` : ""}
                      {node.execution === "simulated" ? " · SIM" : ""}
                    </div>
                  </div>
                </div>

                <div className="flex shrink-0 items-center gap-1">
                  {rt?.simulatedCompromise && (
                    <span className="rounded bg-rose-950 px-1 py-0.5 text-[8px] text-rose-200">
                      COMP
                    </span>
                  )}
                  <span
                    className={`rounded border px-1 py-0.5 text-[9px] font-semibold ${stVis.badgeClass}`}
                  >
                    {stVis.label}
                  </span>
                </div>
              </button>
            );
          })}
        </div>
      </div>
    </>
  );

  const activeMasterStage = useMemo(() => {
    if (vivaState.preset !== "master14") return null;
    const idx = vivaState.currentStep > 0 ? vivaState.currentStep : 1;
    return MASTER_14_VIVA_STAGES.find((s) => s.id === idx) ?? MASTER_14_VIVA_STAGES[0];
  }, [vivaState.preset, vivaState.currentStep]);

  const activeStageDeltas = useMemo(() => {
    if (!activeMasterStage) return [];
    return buildStageTelemetryDeltas(
      activeMasterStage.id,
      stageBeforeSnapshot,
      useGeoStore.getState()
    );
  }, [
    activeMasterStage,
    stageBeforeSnapshot,
    geoCables,
    geoSatellites,
    geoCensorship,
    geoBgpHijack,
    geoRpkiDefense,
    geoOnionPow,
    geoCircuitPadding,
    geoAgencyTradecraft,
  ]);

  const handleVivaStageStateChange = useCallback(
    (next: {
      preset: VivaPresetId;
      currentStep: number;
      runningStep: boolean;
      autoPlaying: boolean;
      progressPct: number;
      remainingSec: number;
      runStep: (stepId: number) => void;
    }) => {
      setVivaState(next);
    },
    []
  );

  return (
    <div className="flex h-full min-h-0 flex-col gap-2.5">
      {/* Top Globe Mode Toolbar (hidden in Zen Presentation Mode for clean stage view) */}
      {!zenPresentationMode && (
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-onyx-border bg-onyx-panel px-3 py-2">
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex items-center gap-1.5 font-mono text-xs font-semibold text-cyan-300">
            <Compass className="h-4 w-4" />
            <span>Globe Mode</span>
          </div>

          <select
            aria-label="Active Topology"
            value={activeTopologyId ?? ""}
            onChange={(e) => {
              if (e.target.value) void loadTopology(e.target.value);
            }}
            className="rounded border border-onyx-border bg-onyx-bg px-2.5 py-1 font-mono text-xs text-slate-100 focus:border-cyan-500 focus:outline-none"
          >
            {topologies.length === 0 && <option value="">No topologies</option>}
            {topologies.map((t) => (
              <option key={t.id} value={t.id}>
                {t.name} (v{t.version} · {t.node_count}n/{t.link_count}l)
              </option>
            ))}
          </select>

          {activeTopology && (
            <span className="rounded border border-slate-700 bg-onyx-bg px-2 py-0.5 font-mono text-[10px] uppercase text-slate-300">
              {activeTopology.tor_backend}
            </span>
          )}

          {/* Phase 18 Explicit Live World Mode Switch (Default: OFF / Demo Topology) */}
          <LiveWorldToggle />
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            data-testid="globe-open-builder-btn"
            onClick={() => setBuilderOpen((v) => !v)}
            className={`inline-flex items-center gap-1 rounded border px-2.5 py-1 font-mono text-[11px] ${
              builderOpen
                ? "border-cyan-400 bg-cyan-950/75 text-cyan-100"
                : "border-cyan-700/70 bg-cyan-950/35 text-cyan-200 hover:bg-cyan-900/50"
            }`}
          >
            <Globe2 className="h-3.5 w-3.5" />
            Multi-Country Builder
          </button>
          {activeTopologyId && (
            <button
              type="button"
              disabled={geoMutating}
              data-testid="globe-apply-physics-btn"
              onClick={() => {
                if (!ensureAuth()) return;
                void applyDistancePhysics(activeTopologyId).then(() =>
                  setStatusMessage("Enforced great-circle & subsea fiber propagation RTT physics.")
                );
              }}
              className="inline-flex items-center gap-1 rounded border border-emerald-700/70 bg-emerald-950/40 px-2.5 py-1 font-mono text-[11px] text-emerald-200 hover:bg-emerald-900/50 disabled:opacity-50"
            >
              <Zap className="h-3.5 w-3.5" />
              Apply Physics
            </button>
          )}
          <button
            type="button"
            onClick={() => setScenariosOpen((v) => !v)}
            className={`inline-flex items-center gap-1 rounded border px-2.5 py-1 font-mono text-[11px] ${
              scenariosOpen
                ? "border-cyan-400 bg-cyan-950/75 text-cyan-100"
                : "border-slate-700 bg-onyx-bg text-slate-300 hover:border-cyan-500/70"
            }`}
          >
            Scenarios
          </button>
          <button
            type="button"
            onClick={() => setProtocolsOpen((v) => !v)}
            className={`inline-flex items-center gap-1 rounded border px-2.5 py-1 font-mono text-[11px] ${
              protocolsOpen
                ? "border-indigo-400 bg-indigo-950/75 text-indigo-100"
                : "border-slate-700 bg-onyx-bg text-slate-300 hover:border-indigo-500/70"
            }`}
          >
            Protocols
          </button>
          <button
            type="button"
            onClick={() => setImpactOpen((v) => !v)}
            className={`inline-flex items-center gap-1 rounded border px-2.5 py-1 font-mono text-[11px] ${
              impactOpen
                ? "border-amber-400 bg-amber-950/75 text-amber-100"
                : "border-slate-700 bg-onyx-bg text-slate-300 hover:border-amber-500/70"
            }`}
          >
            Failure Impact
          </button>
          <button
            type="button"
            onClick={() =>
              navigateWithContext("experiment-builder", { experimentTab: "comparisons" })
            }
            className="inline-flex items-center gap-1 rounded border border-indigo-700/70 bg-indigo-950/40 px-2.5 py-1 font-mono text-[11px] text-indigo-200 hover:bg-indigo-900/50"
          >
            Run Comparisons
          </button>
          <button
            type="button"
            onClick={() => setActiveSection("network-architect")}
            className="inline-flex items-center gap-1 rounded border border-slate-700 bg-onyx-bg px-2.5 py-1 font-mono text-[11px] text-slate-200 hover:border-cyan-500/70 hover:text-cyan-200"
          >
            Network Architect
            <ArrowUpRight className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>
      )}

      {/* Presentation-Polished 14-Stage Master Viva Showcase Bar */}
      <VivaShowcaseBar
        defaultPreset="master14"
        mutating={geoMutating || mutating}
        zenMode={zenPresentationMode}
        onToggleZenMode={toggleZenPresentationMode}
        onExecuteStep={handleVivaStep}
        onResetShowcase={handleVivaReset}
        onStageStateChange={handleVivaStageStateChange}
      />

      {/* Live Teleprompter & Teacher Explainer Card (Master 14-Stage Mode) */}
      {activeMasterStage && (
        <VivaTeleprompterCard
          stage={activeMasterStage}
          totalStages={MASTER_14_VIVA_STAGES.length}
          running={vivaState.runningStep || geoMutating}
          autoPlaying={vivaState.autoPlaying}
          progressPct={vivaState.progressPct}
          remainingSec={vivaState.remainingSec}
          deltas={activeStageDeltas}
          zenMode={zenPresentationMode}
          onToggleZenMode={toggleZenPresentationMode}
          onPrevStage={() => vivaState.runStep(Math.max(1, activeMasterStage.id - 1))}
          onReplayStage={() => vivaState.runStep(activeMasterStage.id)}
          onNextStage={() =>
            vivaState.runStep(Math.min(MASTER_14_VIVA_STAGES.length, activeMasterStage.id + 1))
          }
        />
      )}

      {/* Collapsible Dynamic Multi-Country Node Builder */}
      {builderOpen && (
        <MultiCountryBuilderPanel
          countries={geoCountries}
          mutating={geoMutating}
          onBuild={handleBuildMultiCountry}
          onClose={() => setBuilderOpen(false)}
        />
      )}

      {/* 409 Conflict Banner */}
      {conflictNotice && (
        <div
          role="alert"
          data-testid="globe-conflict-banner"
          className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-amber-600/80 bg-amber-950/75 px-3 py-2 font-mono text-xs text-amber-100"
        >
          <div className="flex items-center gap-2">
            <AlertTriangle className="h-4 w-4 shrink-0 text-amber-300" />
            <span>
              <strong>409 {conflictNotice.code}:</strong> {conflictNotice.detail} Refetched latest
              authoritative state.
            </span>
          </div>
          <div className="flex items-center gap-2">
            {activeTopologyId && (
              <button
                type="button"
                onClick={() => void loadTopology(activeTopologyId)}
                className="inline-flex items-center gap-1 rounded border border-amber-500/70 bg-amber-900/50 px-2 py-0.5 text-[11px] hover:bg-amber-900"
              >
                <RefreshCw className="h-3 w-3" />
                Refetch
              </button>
            )}
            <button
              type="button"
              onClick={clearConflictNotice}
              className="text-amber-300 hover:underline"
            >
              Dismiss
            </button>
          </div>
        </div>
      )}

      {(lastError || geoError) && (
        <div className="flex items-center justify-between rounded-lg border border-rose-700/70 bg-rose-950/60 px-3 py-2 font-mono text-xs text-rose-200">
          <span>{lastError ?? geoError}</span>
          <button
            type="button"
            onClick={() => {
              clearError();
              clearGeoError();
            }}
            className="text-rose-300 hover:underline"
          >
            Dismiss
          </button>
        </div>
      )}

      {statusMessage && (
        <div
          data-testid="globe-status-banner"
          className="flex items-center justify-between rounded border border-cyan-900/70 bg-cyan-950/30 px-3 py-1.5 font-mono text-[11px] text-cyan-200"
        >
          <span>{statusMessage}</span>
          <button
            type="button"
            onClick={() => setStatusMessage(null)}
            className="text-cyan-400 hover:underline"
          >
            Dismiss
          </button>
        </div>
      )}

      {!activeTopology ? (
        <div className="flex flex-1 flex-col items-center justify-center rounded-lg border border-dashed border-onyx-border bg-onyx-panel/60 p-8 text-center">
          <h2 className="font-mono text-sm font-semibold text-slate-100">
            Globe Mode — No Topology Loaded
          </h2>
          <p className="mt-1.5 max-w-lg text-xs text-slate-400">
            Use the Multi-Country Builder above or Network Architect to create a topology and
            visualize subsea cables, LEO/MEO/GEO satellites, national DPI censorship, and live
            attack/defence flows on the 3D Earth.
          </p>
          <div className="mt-4 flex flex-wrap items-center justify-center gap-2">
            <button
              type="button"
              onClick={() => setBuilderOpen(true)}
              className="inline-flex items-center gap-1.5 rounded border border-cyan-500 bg-cyan-950/80 px-3 py-1.5 font-mono text-xs text-cyan-100 hover:bg-cyan-900"
            >
              <Globe2 className="h-3.5 w-3.5" />
              Open Multi-Country Builder
            </button>
            <button
              type="button"
              onClick={() => setActiveSection("network-architect")}
              className="inline-flex items-center gap-1.5 rounded border border-slate-700 bg-onyx-bg px-3 py-1.5 font-mono text-xs text-slate-200 hover:border-cyan-500"
            >
              Open Network Architect
              <ArrowUpRight className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>
      ) : (
        <>
          <div
            className={`grid min-h-[480px] flex-1 grid-cols-1 gap-3 ${
              zenPresentationMode ? "" : "lg:grid-cols-[minmax(0,1fr)_345px]"
            }`}
          >
            {/* Center 3D React Three Fiber Globe Viewport */}
            <GlobeViewport
              topologyName={activeTopology.name}
              topologyVersion={version}
              nodes={nodesList}
              links={linksList}
              nodeRuntime={nodeRuntime}
              circuits={circuits}
              partitions={partitions}
              linkThroughputBps={linkThroughputBps}
              selectedNodeId={selectedNodeId}
              selectedLinkId={selectedLinkId}
              lightweightMode={lightweightMode}
              repositionMode={repositionMode}
              themeId={geoTheme}
              onThemeChange={setGeoTheme}
              showSubseaCables={showSubseaCables}
              onToggleSubseaCables={() => setShowSubseaCables(!showSubseaCables)}
              showSatellites={showSatellites}
              onToggleSatellites={() => setShowSatellites(!showSatellites)}
              showJurisdictionOverlay={showJurisdictionOverlay}
              onToggleJurisdictionOverlay={() =>
                setShowJurisdictionOverlay(!showJurisdictionOverlay)
              }
              showConfluxOverlay={showConfluxOverlay}
              onToggleConfluxOverlay={() => setShowConfluxOverlay(!showConfluxOverlay)}
              cables={geoCables}
              satellites={geoSatellites}
              satelliteShells={geoSatelliteShells}
              censorship={geoCensorship}
              geoNodes={geoNodes}
              linkPhysics={geoLinkPhysics}
              conflux={geoConflux}
              activeCommands={geoCommands}
              bgpHijack={geoBgpHijack}
              rpkiDefense={geoRpkiDefense}
              onionPow={geoOnionPow}
              circuitPadding={geoCircuitPadding}
              circuitXrays={geoCircuitXrays}
              liveWorld={geoLiveWorld}
              agencyTradecraft={geoAgencyTradecraft}
              externalCameraFocus={lastCameraFocus}
              mutatingGeo={geoMutating}
              inspectedEntity={inspectedEntity}
              onInspectEntity={setInspectedEntity}
              onToggleRepositionMode={() => setRepositionMode((v) => !v)}
              onSelectNode={(id) => {
                setSelectedNodeId(id);
                if (!id) setRepositionMode(false);
              }}
              onRepositionNode={(nodeId, lat, lon) => {
                const existing = nodesMap[nodeId];
                const basis = existing?.layout?.globe?.basis ?? "illustrative";
                void handleSaveGlobePosition(nodeId, lat, lon, basis);
              }}
              onToggleCable={(cableId, nextStatus) => {
                if (!ensureAuth()) return;
                void toggleCable(cableId, nextStatus, activeTopologyId);
              }}
              onToggleSatellite={(satId, nextStatus) => {
                if (!ensureAuth()) return;
                void toggleSatellite(satId, nextStatus, activeTopologyId);
              }}
              onToggleSatelliteShell={(shell) => {
                if (!ensureAuth()) return;
                void toggleSatelliteShell(shell, undefined, activeTopologyId);
              }}
            />

            {/* Right Tabbed Geo-Infrastructure & Node Inspector Sidebar (hidden in Zen Mode) */}
            {!zenPresentationMode && (
            <GlobeGeoSidebar
              activeTab={sidebarTab}
              onTabChange={setSidebarTab}
              nodesSlot={nodesInspectorSlot}
              countries={geoCountries}
              cables={geoCables}
              satellites={geoSatellites}
              satelliteShells={geoSatelliteShells}
              censorship={geoCensorship}
              geoNodes={geoNodes}
              linkPhysics={geoLinkPhysics}
              jurisdictionRisks={geoRisks}
              conflux={geoConflux}
              rpkiDefense={geoRpkiDefense}
              mutating={geoMutating || mutating}
              onToggleCable={(cableId, nextStatus) => {
                if (!ensureAuth()) return;
                void toggleCable(cableId, nextStatus, activeTopologyId);
              }}
              onFocusCoords={(lat, lon) => focusCamera(lat, lon)}
              onToggleSatellite={(satId, nextStatus) => {
                if (!ensureAuth()) return;
                void toggleSatellite(satId, nextStatus, activeTopologyId);
              }}
              onToggleShell={(shell) => {
                if (!ensureAuth()) return;
                void toggleSatelliteShell(shell, undefined, activeTopologyId);
              }}
              onSetCensorship={(cc, mode) => {
                if (!ensureAuth()) return;
                void setCountryCensorship(cc, mode, activeTopologyId);
              }}
              onSetBypass={(cc, method) => {
                if (!ensureAuth()) return;
                void setCountryBypass(cc, method, activeTopologyId);
              }}
              onEnableConflux={() => {
                if (!ensureAuth()) return;
                void enableConflux(activeTopologyId);
              }}
              onDisableConflux={() => {
                if (!ensureAuth()) return;
                void disableConflux();
              }}
              onApplyPhysics={() => {
                if (!ensureAuth() || !activeTopologyId) return;
                void applyDistancePhysics(activeTopologyId);
              }}
              onSelectNode={(nid) => {
                setSelectedNodeId(nid);
                setSidebarTab("nodes");
                const meta = geoNodes[nid];
                if (meta) focusCamera(meta.lat, meta.lon, meta.name);
              }}
            />
            )}
          </div>

          {/* Unified Live Attack & Defence Command Dock embedded inside Globe Mode (hidden in Zen Mode) */}
          {!zenPresentationMode && (
            <LiveCommandDock
              activeCommands={geoCommands}
              mutating={geoMutating}
              selectedNodeId={selectedNodeId}
              selectedNodeName={selectedNode?.name ?? null}
              onTrigger={(commandId) => {
                if (!ensureAuth()) return;
                void executeCommand(commandId, activeTopologyId, selectedNodeId);
              }}
              onClear={(commandId) => {
                if (!ensureAuth()) return;
                void clearCommand(commandId);
              }}
            />
          )}

          {!zenPresentationMode && protocolsOpen && (
            <div className="space-y-3">
              <ProtocolQuickManager />
              <TunnelAttackSuitePanel compact />
            </div>
          )}

          {!zenPresentationMode && scenariosOpen && (
            <UnifiedScenarioRunner
              compact
              onScenarioExecuted={(res) =>
                setStatusMessage(`Scenario '${res.scenario.title}' executed & synced across ONYX.`)
              }
            />
          )}

          {!zenPresentationMode && impactOpen && <FailureImpactPanel />}

          {!zenPresentationMode && geoCircuitPadding.enabled && (
            <CircuitPaddingTelemetryCharts />
          )}
        </>
      )}
    </div>
  );
}
