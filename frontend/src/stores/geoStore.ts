import { create } from "zustand";
import { onyxApi } from "../services/api";
import { emitLabMutation } from "./labMutationBus";
import type {
  ActiveGlobeCommandModel,
  AgencyOperationAction,
  AgencyOperationId,
  AgencyProfileId,
  AgencyTradecraftStateModel,
  BgpHijackStateModel,
  BgpTargetRole,
  BypassMethod,
  CensorshipMode,
  CircuitOnionXRayModel,
  CircuitPaddingStateModel,
  ConfluxStateModel,
  CountryCensorshipModel,
  EventEnvelope,
  GeoBuildTopologyRequest,
  GeoCountryItem,
  GeoLinkPhysicsModel,
  GeoNodeMetaModel,
  GeoStateResponse,
  GlobeCommandId,
  GlobeThemeId,
  JurisdictionRiskModel,
  LiveWorldStateModel,
  OnionPowStateModel,
  OrbitalShell,
  PaddingMachineProfile,
  ResearchBundleExportModel,
  RpkiCounterRaptorStateModel,
  SatelliteAttackMode,
  SatelliteModel,
  SatelliteShellSummary,
  SubmarineCableModel,
  TransportPreference,
} from "../types/api";

export interface CameraFocusEvent {
  lat: number;
  lon: number;
  label?: string;
  nonce: number;
}

export interface GeoStoreState {
  loaded: boolean;
  loading: boolean;
  mutating: boolean;
  error: string | null;
  topologyId: string | null;
  deploymentId: string | null;
  namespacedActive: boolean;
  theme: GlobeThemeId;
  showSubseaCables: boolean;
  showSatellites: boolean;
  showJurisdictionOverlay: boolean;
  showConfluxOverlay: boolean;

  countries: GeoCountryItem[];
  cables: SubmarineCableModel[];
  satellites: SatelliteModel[];
  satelliteShells: Record<OrbitalShell, SatelliteShellSummary>;
  censorship: Record<string, CountryCensorshipModel>;
  nodes: Record<string, GeoNodeMetaModel>;
  linkPhysics: Record<string, GeoLinkPhysicsModel>;
  jurisdictionRisks: JurisdictionRiskModel[];
  conflux: ConfluxStateModel;
  activeCommands: ActiveGlobeCommandModel[];
  recentFailovers: Record<string, unknown>[];
  bgpHijack: BgpHijackStateModel;
  rpkiDefense: RpkiCounterRaptorStateModel;
  onionPow: OnionPowStateModel;
  circuitPadding: CircuitPaddingStateModel;
  circuitXrays: CircuitOnionXRayModel[];
  liveWorld: LiveWorldStateModel;
  agencyTradecraft: AgencyTradecraftStateModel;
  lastResearchBundle: ResearchBundleExportModel | null;
  exportingBundle: boolean;
  selectedRogueCountry: string;
  selectedBgpTargetRole: BgpTargetRole;
  lastCameraFocus: CameraFocusEvent | null;
  lastSeq: number;

  setTheme: (theme: GlobeThemeId) => void;
  setShowSubseaCables: (v: boolean) => void;
  setShowSatellites: (v: boolean) => void;
  setShowJurisdictionOverlay: (v: boolean) => void;
  setShowConfluxOverlay: (v: boolean) => void;
  setSelectedRogueCountry: (cc: string) => void;
  setSelectedBgpTargetRole: (role: BgpTargetRole) => void;
  focusCamera: (lat: number, lon: number, label?: string) => void;
  clearError: () => void;

  hydrateFromResponse: (res: GeoStateResponse) => void;
  loadGeoState: (topologyId?: string | null) => Promise<void>;
  buildMultiCountryTopology: (payload: GeoBuildTopologyRequest) => Promise<string | null>;
  pinNodeCountry: (topologyId: string, nodeId: string, countryCode: string) => Promise<void>;
  applyDistancePhysics: (topologyId: string) => Promise<void>;
  toggleCable: (
    cableId: string,
    status?: "operational" | "severed",
    topologyId?: string | null
  ) => Promise<void>;
  toggleSatellite: (
    satId: string,
    status?: "operational" | "offline",
    topologyId?: string | null
  ) => Promise<void>;
  toggleSatelliteShell: (
    shell: OrbitalShell,
    status?: "operational" | "offline",
    topologyId?: string | null
  ) => Promise<void>;
  setNodeTransport: (
    nodeId: string,
    transport: TransportPreference,
    topologyId?: string | null
  ) => Promise<void>;
  setCountryCensorship: (
    countryCode: string,
    mode: CensorshipMode,
    topologyId?: string | null
  ) => Promise<void>;
  setCountryBypass: (
    countryCode: string,
    method: BypassMethod,
    topologyId?: string | null
  ) => Promise<void>;
  enableConflux: (
    topologyId?: string | null,
    clientNodeId?: string | null,
    exitNodeId?: string | null
  ) => Promise<void>;
  disableConflux: () => Promise<void>;
  executeCommand: (
    commandId: GlobeCommandId,
    topologyId?: string | null,
    targetNodeId?: string | null
  ) => Promise<void>;
  clearCommand: (commandId?: GlobeCommandId | null) => Promise<void>;
  triggerBgpHijack: (opts?: {
    rogueCountryCode?: string;
    rogueAs?: string;
    targetRole?: BgpTargetRole;
    targetNodeId?: string | null;
    asymmetricRaptor?: boolean;
    topologyId?: string | null;
  }) => Promise<void>;
  setAsymmetricRaptor: (enabled: boolean, topologyId?: string | null) => Promise<void>;
  clearBgpHijack: (topologyId?: string | null) => Promise<void>;
  setRpkiCounterRaptor: (enabled: boolean, topologyId?: string | null) => Promise<void>;
  setOnionIntroFlood: (opts: {
    active: boolean;
    floodRateRps?: number;
    legitClientRateRps?: number;
    botnetSources?: number;
    targetOnionNodeId?: string | null;
    topologyId?: string | null;
  }) => Promise<void>;
  setOnionPowDefense: (opts: {
    powEnabled?: boolean;
    powQueueRate?: number;
    powQueueBurst?: number;
    introDosEnabled?: boolean;
    introDosRatePerSec?: number;
    introDosBurstPerSec?: number;
    targetOnionNodeId?: string | null;
    topologyId?: string | null;
  }) => Promise<void>;
  setCircuitPadding: (opts: {
    enabled: boolean;
    profile?: PaddingMachineProfile;
    gapThresholdMs?: number;
    maxPaddingOverheadPct?: number;
    targetHsObfuscation?: boolean;
    topologyId?: string | null;
  }) => Promise<void>;
  exportResearchBundle: (
    topologyId?: string | null,
    triggerDownload?: boolean
  ) => Promise<ResearchBundleExportModel | null>;
  toggleLiveWorld: (enabled: boolean, forceRefresh?: boolean) => Promise<void>;
  setAgencyProfile: (
    profileId: AgencyProfileId,
    customCountries?: string[] | null,
    topologyId?: string | null
  ) => Promise<void>;
  triggerAgencyOperation: (opts: {
    operationId: AgencyOperationId;
    action: AgencyOperationAction;
    cableId?: string | null;
    satelliteId?: string | null;
    spoofMode?: SatelliteAttackMode | null;
    topologyId?: string | null;
  }) => Promise<void>;
  resetAll: () => Promise<void>;
  applyGeoEvent: (event: EventEnvelope) => void;
}

const DEFAULT_SHELLS: Record<OrbitalShell, SatelliteShellSummary> = {
  LEO: { shell: "LEO", total: 6, operational: 6, status: "operational" },
  MEO: { shell: "MEO", total: 4, operational: 4, status: "operational" },
  GEO: { shell: "GEO", total: 3, operational: 3, status: "operational" },
};

export const DEFAULT_BGP_HIJACK: BgpHijackStateModel = {
  active: false,
  status: "idle",
  hijack_id: "bgp-hijack-1",
  topology_id: null,
  rogue_as: "AS12389",
  rogue_org: "Rostelecom",
  rogue_country: "RU",
  rogue_country_name: "Russia",
  rogue_lat: 55.7558,
  rogue_lon: 37.6173,
  target_role: "guard",
  target_node_id: null,
  target_node_name: null,
  target_as: null,
  target_country: null,
  legitimate_prefix: "10.66.0.0/24",
  announced_prefix: "10.66.0.0/25",
  asymmetric_raptor: false,
  detour_added_rtt_ms: 0,
  affected_link_ids: [],
  diverted_path_node_ids: [],
  asymmetric_return_node_ids: [],
  correlation_risk_alert: null,
  enforced_namespaces: [],
  mode: "simulated",
  rov_verdict: null,
  rov_reason: null,
  updated_at: "",
};

export const DEFAULT_RPKI_DEFENSE: RpkiCounterRaptorStateModel = {
  enabled: false,
  rpki_rov_enabled: false,
  counter_raptor_enabled: false,
  roa_entries: [],
  guard_weights: [],
  deflected_announcements: [],
  evacuated_circuit: null,
  updated_at: "",
};

export const DEFAULT_ONION_POW: OnionPowStateModel = {
  flood_active: false,
  status: "idle",
  topology_id: null,
  target_onion_node_id: null,
  target_onion_node_name: null,
  onion_address: null,
  onion_country: null,
  onion_lat: null,
  onion_lon: null,
  intro_point_node_ids: [],
  legit_client_node_ids: [],
  flood_sources: [],
  flood_rate_rps: 1200,
  legit_client_rate_rps: 15,
  botnet_sources: 6,
  pow_enabled: false,
  pow_queue_rate: 250,
  pow_queue_burst: 2500,
  intro_dos_enabled: false,
  intro_dos_rate_per_sec: 25,
  intro_dos_burst_per_sec: 200,
  pow_supported: false,
  pow_support_reason: "",
  tor_verify_config_ok: null,
  tor_verify_message: null,
  tor_reload_sent: false,
  torrc_directives: [],
  suggested_effort: 0,
  equix_solve_ms: 0,
  pqueue_depth: 0,
  pqueue_utilization_pct: 0,
  flood_throttled_pct: 0,
  legit_survival_pct: 100,
  legit_survival_latency_ms: 310,
  baseline_latency_ms: 310,
  telemetry_series: [],
  mode: "simulated",
  telemetry_mode: "simulated",
  updated_at: "",
};

export const DEFAULT_CIRCUIT_PADDING: CircuitPaddingStateModel = {
  enabled: false,
  status: "idle",
  current_state: "IDLE",
  profile: "interspace_wf_hs",
  machine_id: "CIRCPAD_MACHINE_INTERSPACE_WF_HS",
  machine_label: "Interspace Adaptive WF + HS Intro/Rend",
  negotiated_command: "NONE",
  gap_threshold_ms: 38,
  max_padding_overhead_pct: 42,
  target_hs_obfuscation: true,
  topology_id: null,
  target_circuit_hops: [],
  tor_conf_applied: false,
  tor_directives: ["CircuitPadding 0", "ReducedCircuitPadding 1", "ConnectionPadding auto"],
  real_cells_sent: 0,
  padding_cells_sent: 0,
  padding_overhead_pct: 0,
  hs_intro_rend_masked_pct: 0,
  state_counts: { IDLE: 0, BURST_OBSERVED: 0, GAP_INJECTION: 0 },
  transitions: [],
  classifier_comparison: null,
  baseline_gaps_ms: [],
  defended_gaps_ms: [],
  mode: "simulated",
  telemetry_mode: "simulated",
  updated_at: "",
};

export const DEFAULT_LIVE_WORLD: LiveWorldStateModel = {
  enabled: false,
  source: "demo",
  fetched_at: null,
  cache_path: null,
  total_relays: 0,
  total_bridges: 0,
  sampled_details_count: 0,
  country_weights: {},
  asn_shares: [],
  last_error: null,
  mode: "simulated",
  updated_at: "",
};

export const DEFAULT_AGENCY_TRADECRAFT: AgencyTradecraftStateModel = {
  active_profile: "five_eyes",
  profile_name: "Five Eyes (FVEY SIGINT Alliance)",
  profile_short_label: "Five Eyes",
  profile_description:
    "Upstream subsea cable collection, XKeyscore metadata fusion & Tier-1 IXP tapping across US/GB/CA/AU/NZ.",
  profile_color: "#f43f5e",
  agencies: ["NSA", "GCHQ", "CSE", "ASD", "GCSB"],
  active_country_codes: ["US", "GB", "CA", "AU", "NZ"],
  custom_countries: ["US", "DE", "SG", "AU"],
  profiles: [],
  operations: {
    subsea_tap: {
      operation_id: "subsea_tap",
      title: "Subsea Cable Passive Tapping (Upstream)",
      attack_label: "Place Fiber Splitter Tap",
      defense_label: "Disjoint / LEO Satellite Route",
      status: "idle",
      attack_active: false,
      mitigated: false,
      target_cable_id: null,
      target_cable_name: null,
      target_satellite_id: null,
      target_satellite_name: null,
      spoof_mode: null,
      target_node_ids: [],
      guard_node_id: null,
      middle_node_id: null,
      exit_node_id: null,
      onion_node_id: null,
      vanguard_layer2_node_ids: [],
      vanguard_layer3_node_ids: [],
      focus: { lat: 40, lon: -25 },
      correlation_confidence_pct: 0,
      packet_loss_pct: 0,
      added_rtt_ms: 0,
      watermark_snr_db: -12,
      guard_discovery_prob_pct: 0,
      cleartext_leak_alerts: 0,
      enforced_namespaces: [],
      summary: "Idle",
      mitigation_summary: "",
      mode: "simulated",
      updated_at: "",
    },
    satellite_jam_spoof: {
      operation_id: "satellite_jam_spoof",
      title: "Satellite Jamming, Spoofing & Orbital Hijack",
      attack_label: "Jam / Spoof Orbital Link",
      defense_label: "Multi-Constellation / Subsea Failover",
      status: "idle",
      attack_active: false,
      mitigated: false,
      target_cable_id: null,
      target_cable_name: null,
      target_satellite_id: null,
      target_satellite_name: null,
      spoof_mode: null,
      target_node_ids: [],
      guard_node_id: null,
      middle_node_id: null,
      exit_node_id: null,
      onion_node_id: null,
      vanguard_layer2_node_ids: [],
      vanguard_layer3_node_ids: [],
      focus: { lat: 42, lon: -40 },
      correlation_confidence_pct: 0,
      packet_loss_pct: 0,
      added_rtt_ms: 0,
      watermark_snr_db: -12,
      guard_discovery_prob_pct: 0,
      cleartext_leak_alerts: 0,
      enforced_namespaces: [],
      summary: "Idle",
      mitigation_summary: "",
      mode: "simulated",
      updated_at: "",
    },
    flow_watermark: {
      operation_id: "flow_watermark",
      title: "Active Flow Watermarking (Cadence Injection)",
      attack_label: "Inject Ingress Watermark",
      defense_label: "S26 Kernel Shaping + CIRCPAD",
      status: "idle",
      attack_active: false,
      mitigated: false,
      target_cable_id: null,
      target_cable_name: null,
      target_satellite_id: null,
      target_satellite_name: null,
      spoof_mode: null,
      target_node_ids: [],
      guard_node_id: null,
      middle_node_id: null,
      exit_node_id: null,
      onion_node_id: null,
      vanguard_layer2_node_ids: [],
      vanguard_layer3_node_ids: [],
      focus: { lat: 50, lon: 8 },
      correlation_confidence_pct: 0,
      packet_loss_pct: 0,
      added_rtt_ms: 0,
      watermark_snr_db: -12,
      guard_discovery_prob_pct: 0,
      cleartext_leak_alerts: 0,
      enforced_namespaces: [],
      summary: "Idle",
      mitigation_summary: "",
      mode: "simulated",
      updated_at: "",
    },
    onion_guard_discovery: {
      operation_id: "onion_guard_discovery",
      title: "Onion Intro-Point Intersection & Guard Discovery",
      attack_label: "Launch Guard Intersection Hunt",
      defense_label: "Pin Layer-2/Layer-3 Vanguards",
      status: "idle",
      attack_active: false,
      mitigated: false,
      target_cable_id: null,
      target_cable_name: null,
      target_satellite_id: null,
      target_satellite_name: null,
      spoof_mode: null,
      target_node_ids: [],
      guard_node_id: null,
      middle_node_id: null,
      exit_node_id: null,
      onion_node_id: null,
      vanguard_layer2_node_ids: [],
      vanguard_layer3_node_ids: [],
      focus: { lat: 47, lon: 8 },
      correlation_confidence_pct: 0,
      packet_loss_pct: 0,
      added_rtt_ms: 0,
      watermark_snr_db: -12,
      guard_discovery_prob_pct: 0,
      cleartext_leak_alerts: 0,
      enforced_namespaces: [],
      summary: "Idle",
      mitigation_summary: "",
      mode: "simulated",
      updated_at: "",
    },
    rogue_exit_tamper: {
      operation_id: "rogue_exit_tamper",
      title: "Rogue Agency Exit SSL-Stripping & DNS Tampering",
      attack_label: "Activate Rogue Exit Tampering",
      defense_label: "End-to-End .onion Isolation",
      status: "idle",
      attack_active: false,
      mitigated: false,
      target_cable_id: null,
      target_cable_name: null,
      target_satellite_id: null,
      target_satellite_name: null,
      spoof_mode: null,
      target_node_ids: [],
      guard_node_id: null,
      middle_node_id: null,
      exit_node_id: null,
      onion_node_id: null,
      vanguard_layer2_node_ids: [],
      vanguard_layer3_node_ids: [],
      focus: { lat: 39, lon: -77 },
      correlation_confidence_pct: 0,
      packet_loss_pct: 0,
      added_rtt_ms: 0,
      watermark_snr_db: -12,
      guard_discovery_prob_pct: 0,
      cleartext_leak_alerts: 0,
      enforced_namespaces: [],
      summary: "Idle",
      mitigation_summary: "",
      mode: "simulated",
      updated_at: "",
    },
  },
  tapped_cable_ids: [],
  jammed_satellite_ids: [],
  watched_node_ids: [],
  dual_end_exposed_circuits: 0,
  active_attack_count: 0,
  mitigated_count: 0,
  overall_correlation_risk_pct: 8,
  updated_at: "",
};

let cameraFocusNonce = 0;

export const useGeoStore = create<GeoStoreState>((set, get) => ({
  loaded: false,
  loading: false,
  mutating: false,
  error: null,
  topologyId: null,
  deploymentId: null,
  namespacedActive: false,
  theme: "obsidian-monochrome",
  showSubseaCables: true,
  showSatellites: true,
  showJurisdictionOverlay: false,
  showConfluxOverlay: true,

  countries: [],
  cables: [],
  satellites: [],
  satelliteShells: DEFAULT_SHELLS,
  censorship: {},
  nodes: {},
  linkPhysics: {},
  jurisdictionRisks: [],
  conflux: { enabled: false },
  activeCommands: [],
  recentFailovers: [],
  bgpHijack: DEFAULT_BGP_HIJACK,
  rpkiDefense: DEFAULT_RPKI_DEFENSE,
  onionPow: DEFAULT_ONION_POW,
  circuitPadding: DEFAULT_CIRCUIT_PADDING,
  circuitXrays: [],
  liveWorld: DEFAULT_LIVE_WORLD,
  agencyTradecraft: DEFAULT_AGENCY_TRADECRAFT,
  lastResearchBundle: null,
  exportingBundle: false,
  selectedRogueCountry: "RU",
  selectedBgpTargetRole: "guard",
  lastCameraFocus: null,
  lastSeq: 0,

  setTheme: (theme) => set({ theme }),
  setShowSubseaCables: (showSubseaCables) => set({ showSubseaCables }),
  setShowSatellites: (showSatellites) => set({ showSatellites }),
  setShowJurisdictionOverlay: (showJurisdictionOverlay) => set({ showJurisdictionOverlay }),
  setShowConfluxOverlay: (showConfluxOverlay) => set({ showConfluxOverlay }),
  setSelectedRogueCountry: (selectedRogueCountry) => set({ selectedRogueCountry }),
  setSelectedBgpTargetRole: (selectedBgpTargetRole) => set({ selectedBgpTargetRole }),
  focusCamera: (lat, lon, label) => {
    cameraFocusNonce = Math.max(cameraFocusNonce + 1, Date.now());
    set({ lastCameraFocus: { lat, lon, label, nonce: cameraFocusNonce } });
  },
  clearError: () => set({ error: null }),

  hydrateFromResponse: (res) => {
    set({
      loaded: true,
      loading: false,
      error: null,
      topologyId: res.topology_id ?? null,
      deploymentId: res.deployment_id ?? null,
      namespacedActive: Boolean(res.namespaced_active),
      countries: (res.countries ?? []) as unknown as GeoCountryItem[],
      cables: (res.cables ?? []) as unknown as SubmarineCableModel[],
      satellites: (res.satellites ?? []) as unknown as SatelliteModel[],
      satelliteShells:
        (res.satellite_shells as unknown as Record<OrbitalShell, SatelliteShellSummary>) ??
        DEFAULT_SHELLS,
      censorship: (res.censorship ?? {}) as unknown as Record<string, CountryCensorshipModel>,
      nodes: (res.nodes ?? {}) as unknown as Record<string, GeoNodeMetaModel>,
      linkPhysics: (res.link_physics ?? {}) as unknown as Record<string, GeoLinkPhysicsModel>,
      jurisdictionRisks: (res.jurisdiction_risks ?? []) as unknown as JurisdictionRiskModel[],
      conflux: (res.conflux ?? { enabled: false }) as unknown as ConfluxStateModel,
      activeCommands: (res.active_commands ?? []) as unknown as ActiveGlobeCommandModel[],
      recentFailovers: (res.recent_failovers ?? []) as Record<string, unknown>[],
      bgpHijack:
        (res.bgp_hijack as unknown as BgpHijackStateModel | undefined) ?? DEFAULT_BGP_HIJACK,
      rpkiDefense:
        (res.rpki_defense as unknown as RpkiCounterRaptorStateModel | undefined) ??
        DEFAULT_RPKI_DEFENSE,
      onionPow: {
        ...DEFAULT_ONION_POW,
        ...((res.onion_pow as unknown as Partial<OnionPowStateModel> | undefined) ?? {}),
      },
      circuitPadding: {
        ...DEFAULT_CIRCUIT_PADDING,
        ...((res.circuit_padding as unknown as Partial<CircuitPaddingStateModel> | undefined) ?? {}),
      },
      circuitXrays: (res.circuit_xrays ?? []) as unknown as CircuitOnionXRayModel[],
      liveWorld: {
        ...DEFAULT_LIVE_WORLD,
        ...((res.live_world as unknown as Partial<LiveWorldStateModel> | undefined) ?? {}),
      },
      agencyTradecraft: {
        ...DEFAULT_AGENCY_TRADECRAFT,
        ...((res.agency_tradecraft as unknown as Partial<AgencyTradecraftStateModel> | undefined) ?? {}),
        operations: {
          ...DEFAULT_AGENCY_TRADECRAFT.operations,
          ...(((res.agency_tradecraft as unknown as Partial<AgencyTradecraftStateModel> | undefined)
            ?.operations ?? {}) as Partial<AgencyTradecraftStateModel["operations"]>),
        },
      },
      lastSeq: Math.max(get().lastSeq, res.as_of_seq ?? 0),
    });
  },

  loadGeoState: async (topologyId) => {
    set({ loading: true, error: null });
    try {
      const res = await onyxApi.getGeoState(topologyId);
      get().hydrateFromResponse(res);
    } catch (err) {
      set({
        loading: false,
        error: err instanceof Error ? err.message : "Failed to load geo-infrastructure state",
      });
    }
  },

  buildMultiCountryTopology: async (payload) => {
    set({ mutating: true, error: null });
    try {
      const res = await onyxApi.buildMultiCountryTopology(payload);
      const geoState = (res as Record<string, unknown>).geo_state as GeoStateResponse | undefined;
      if (geoState) {
        get().hydrateFromResponse(geoState);
      }
      const topo = (res as Record<string, unknown>).topology as { id?: string } | undefined;
      set({ mutating: false });
      return topo?.id ?? null;
    } catch (err) {
      set({
        mutating: false,
        error: err instanceof Error ? err.message : "Failed to build multi-country topology",
      });
      return null;
    }
  },

  pinNodeCountry: async (topologyId, nodeId, countryCode) => {
    set({ mutating: true, error: null });
    try {
      await onyxApi.pinNodeCountry(topologyId, nodeId, {
        country_code: countryCode,
        apply_physics: true,
      });
      await get().loadGeoState(topologyId);
    } catch (err) {
      set({ error: err instanceof Error ? err.message : "Failed to pin node country" });
    } finally {
      set({ mutating: false });
    }
  },

  applyDistancePhysics: async (topologyId) => {
    set({ mutating: true, error: null });
    try {
      await onyxApi.applyTopologyPhysics(topologyId);
      await get().loadGeoState(topologyId);
      emitLabMutation({ source: "geo_control", action: "apply_distance_physics", topologyId });
    } catch (err) {
      set({ error: err instanceof Error ? err.message : "Failed to apply distance physics" });
    } finally {
      set({ mutating: false });
    }
  },

  toggleCable: async (cableId, status, topologyId) => {
    set({ mutating: true, error: null });
    try {
      const targetTopo = topologyId ?? get().topologyId;
      const res = await onyxApi.toggleSubmarineCable(cableId, {
        status: status ?? null,
        topology_id: targetTopo,
      });
      const focus = (res as Record<string, unknown>).focus as
        | { lat?: number; lon?: number }
        | undefined;
      if (focus && typeof focus.lat === "number" && typeof focus.lon === "number") {
        get().focusCamera(focus.lat, focus.lon, `Cable ${cableId}`);
      }
      await get().loadGeoState(targetTopo);
      emitLabMutation({
        source: "geo_control",
        action: "toggle_cable",
        target: cableId,
        topologyId: targetTopo,
      });
    } catch (err) {
      set({ error: err instanceof Error ? err.message : "Failed to toggle submarine cable" });
    } finally {
      set({ mutating: false });
    }
  },

  toggleSatellite: async (satId, status, topologyId) => {
    set({ mutating: true, error: null });
    try {
      const targetTopo = topologyId ?? get().topologyId;
      const res = await onyxApi.toggleSatellite(satId, {
        status: status ?? null,
        topology_id: targetTopo,
      });
      const focus = (res as Record<string, unknown>).focus as
        | { lat?: number; lon?: number }
        | undefined;
      if (focus && typeof focus.lat === "number" && typeof focus.lon === "number") {
        get().focusCamera(focus.lat, focus.lon, `Satellite ${satId}`);
      }
      await get().loadGeoState(targetTopo);
      emitLabMutation({
        source: "geo_control",
        action: "toggle_satellite",
        target: satId,
        topologyId: targetTopo,
      });
    } catch (err) {
      set({ error: err instanceof Error ? err.message : "Failed to toggle satellite" });
    } finally {
      set({ mutating: false });
    }
  },

  toggleSatelliteShell: async (shell, status, topologyId) => {
    set({ mutating: true, error: null });
    try {
      const targetTopo = topologyId ?? get().topologyId;
      await onyxApi.toggleSatelliteShell(shell, {
        status: status ?? null,
        topology_id: targetTopo,
      });
      await get().loadGeoState(targetTopo);
      emitLabMutation({
        source: "geo_control",
        action: "toggle_satellite_shell",
        target: shell,
        topologyId: targetTopo,
      });
    } catch (err) {
      set({ error: err instanceof Error ? err.message : "Failed to toggle satellite shell" });
    } finally {
      set({ mutating: false });
    }
  },

  setNodeTransport: async (nodeId, transport, topologyId) => {
    set({ mutating: true, error: null });
    try {
      const targetTopo = topologyId ?? get().topologyId;
      await onyxApi.setNodeTransport(nodeId, {
        transport,
        topology_id: targetTopo,
      });
      await get().loadGeoState(targetTopo);
      emitLabMutation({
        source: "geo_control",
        action: "set_node_transport",
        target: `${nodeId}:${transport}`,
        topologyId: targetTopo,
      });
    } catch (err) {
      set({ error: err instanceof Error ? err.message : "Failed to update node transport" });
    } finally {
      set({ mutating: false });
    }
  },

  setCountryCensorship: async (countryCode, mode, topologyId) => {
    set({ mutating: true, error: null });
    try {
      const targetTopo = topologyId ?? get().topologyId;
      const res = await onyxApi.setCountryCensorship(countryCode, {
        mode,
        topology_id: targetTopo,
      });
      const focus = (res as Record<string, unknown>).focus as
        | { lat?: number; lon?: number }
        | undefined;
      if (focus && typeof focus.lat === "number" && typeof focus.lon === "number") {
        get().focusCamera(focus.lat, focus.lon, `DPI ${countryCode}`);
      }
      await get().loadGeoState(targetTopo);
      emitLabMutation({
        source: "geo_control",
        action: "set_country_censorship",
        target: `${countryCode}:${mode}`,
        topologyId: targetTopo,
      });
    } catch (err) {
      set({ error: err instanceof Error ? err.message : "Failed to update national firewall" });
    } finally {
      set({ mutating: false });
    }
  },

  setCountryBypass: async (countryCode, method, topologyId) => {
    set({ mutating: true, error: null });
    try {
      const targetTopo = topologyId ?? get().topologyId;
      const res = await onyxApi.setCountryCensorshipBypass(countryCode, {
        method,
        topology_id: targetTopo,
      });
      const focus = (res as Record<string, unknown>).focus as
        | { lat?: number; lon?: number }
        | undefined;
      if (focus && typeof focus.lat === "number" && typeof focus.lon === "number") {
        get().focusCamera(focus.lat, focus.lon, `Bypass ${countryCode}`);
      }
      await get().loadGeoState(targetTopo);
      emitLabMutation({
        source: "geo_control",
        action: "set_country_bypass",
        target: `${countryCode}:${method}`,
        topologyId: targetTopo,
      });
    } catch (err) {
      set({ error: err instanceof Error ? err.message : "Failed to apply censorship bypass" });
    } finally {
      set({ mutating: false });
    }
  },

  enableConflux: async (topologyId, clientNodeId, exitNodeId) => {
    set({ mutating: true, error: null });
    try {
      const targetTopo = topologyId ?? get().topologyId;
      await onyxApi.enableConflux({
        topology_id: targetTopo,
        client_node_id: clientNodeId ?? null,
        exit_node_id: exitNodeId ?? null,
      });
      await get().loadGeoState(targetTopo);
      emitLabMutation({
        source: "performance_lab",
        action: "enable_conflux",
        topologyId: targetTopo,
      });
    } catch (err) {
      set({ error: err instanceof Error ? err.message : "Failed to enable Conflux multipath" });
    } finally {
      set({ mutating: false });
    }
  },

  disableConflux: async () => {
    set({ mutating: true, error: null });
    try {
      await onyxApi.disableConflux();
      await get().loadGeoState(get().topologyId);
      emitLabMutation({
        source: "performance_lab",
        action: "disable_conflux",
        topologyId: get().topologyId,
      });
    } catch (err) {
      set({ error: err instanceof Error ? err.message : "Failed to disable Conflux" });
    } finally {
      set({ mutating: false });
    }
  },

  executeCommand: async (commandId, topologyId, targetNodeId) => {
    set({ mutating: true, error: null });
    try {
      const targetTopo = topologyId ?? get().topologyId;
      const res = await onyxApi.executeGlobeCommand({
        command_id: commandId,
        topology_id: targetTopo,
        target_node_id: targetNodeId ?? null,
      });
      const cmd = (res as Record<string, unknown>).command as ActiveGlobeCommandModel | undefined;
      if (cmd?.focus) {
        get().focusCamera(cmd.focus.lat, cmd.focus.lon, cmd.label);
      }
      await get().loadGeoState(targetTopo);
      emitLabMutation({
        source: "command_dock",
        action: "execute_command",
        target: commandId,
        topologyId: targetTopo,
      });
    } catch (err) {
      set({ error: err instanceof Error ? err.message : "Failed to execute globe command" });
    } finally {
      set({ mutating: false });
    }
  },

  clearCommand: async (commandId) => {
    set({ mutating: true, error: null });
    try {
      await onyxApi.clearGlobeCommand({ command_id: commandId ?? null });
      await get().loadGeoState(get().topologyId);
      emitLabMutation({
        source: "command_dock",
        action: "clear_command",
        target: commandId ?? "all",
        topologyId: get().topologyId,
      });
    } catch (err) {
      set({ error: err instanceof Error ? err.message : "Failed to clear command" });
    } finally {
      set({ mutating: false });
    }
  },

  triggerBgpHijack: async (opts) => {
    set({ mutating: true, error: null });
    try {
      const state = get();
      const targetTopo = opts?.topologyId ?? state.topologyId;
      const res = await onyxApi.triggerBgpHijack({
        rogue_country_code: opts?.rogueCountryCode ?? state.selectedRogueCountry,
        rogue_as: opts?.rogueAs ?? null,
        target_role: opts?.targetRole ?? state.selectedBgpTargetRole,
        target_node_id: opts?.targetNodeId ?? null,
        asymmetric_raptor: opts?.asymmetricRaptor ?? state.bgpHijack.asymmetric_raptor,
        topology_id: targetTopo,
      });
      const focus = (res as Record<string, unknown>).focus as
        | { lat?: number; lon?: number }
        | undefined;
      if (focus && typeof focus.lat === "number" && typeof focus.lon === "number") {
        get().focusCamera(focus.lat, focus.lon, "BGP Prefix Hijack");
      }
      await get().loadGeoState(targetTopo);
      emitLabMutation({
        source: "command_dock",
        action: "trigger_bgp_hijack",
        target: opts?.rogueCountryCode ?? state.selectedRogueCountry,
        topologyId: targetTopo,
      });
    } catch (err) {
      set({ error: err instanceof Error ? err.message : "Failed to trigger BGP prefix hijack" });
    } finally {
      set({ mutating: false });
    }
  },

  setAsymmetricRaptor: async (enabled, topologyId) => {
    set({ mutating: true, error: null });
    try {
      const targetTopo = topologyId ?? get().topologyId;
      await onyxApi.setAsymmetricRaptor({
        enabled,
        topology_id: targetTopo,
      });
      await get().loadGeoState(targetTopo);
      emitLabMutation({
        source: "command_dock",
        action: "set_asymmetric_raptor",
        target: enabled ? "enabled" : "disabled",
        topologyId: targetTopo,
      });
    } catch (err) {
      set({ error: err instanceof Error ? err.message : "Failed to toggle Asymmetric RAPTOR" });
    } finally {
      set({ mutating: false });
    }
  },

  clearBgpHijack: async (topologyId) => {
    set({ mutating: true, error: null });
    try {
      const targetTopo = topologyId ?? get().topologyId;
      await onyxApi.clearBgpHijack({
        topology_id: targetTopo,
      });
      await get().loadGeoState(targetTopo);
      emitLabMutation({
        source: "command_dock",
        action: "clear_bgp_hijack",
        topologyId: targetTopo,
      });
    } catch (err) {
      set({ error: err instanceof Error ? err.message : "Failed to clear BGP prefix hijack" });
    } finally {
      set({ mutating: false });
    }
  },

  setRpkiCounterRaptor: async (enabled, topologyId) => {
    set({ mutating: true, error: null });
    try {
      const targetTopo = topologyId ?? get().topologyId;
      const res = await onyxApi.setRpkiCounterRaptor({
        enabled,
        topology_id: targetTopo,
      });
      const focus = (res as Record<string, unknown>).focus as
        | { lat?: number; lon?: number }
        | undefined;
      if (focus && typeof focus.lat === "number" && typeof focus.lon === "number") {
        get().focusCamera(focus.lat, focus.lon, "RPKI / Counter-RAPTOR");
      }
      await get().loadGeoState(targetTopo);
      emitLabMutation({
        source: "command_dock",
        action: "set_rpki_counter_raptor",
        target: enabled ? "enabled" : "disabled",
        topologyId: targetTopo,
      });
    } catch (err) {
      set({
        error: err instanceof Error ? err.message : "Failed to toggle RPKI / Counter-RAPTOR defense",
      });
    } finally {
      set({ mutating: false });
    }
  },

  setOnionIntroFlood: async (opts) => {
    set({ mutating: true, error: null });
    try {
      const state = get();
      const targetTopo = opts.topologyId ?? state.topologyId;
      const res = await onyxApi.setOnionIntroFlood({
        active: opts.active,
        flood_rate_rps: opts.floodRateRps ?? null,
        legit_client_rate_rps: opts.legitClientRateRps ?? null,
        botnet_sources: opts.botnetSources ?? null,
        target_onion_node_id: opts.targetOnionNodeId ?? null,
        topology_id: targetTopo,
      });
      const focus = (res as Record<string, unknown>).focus as
        | { lat?: number; lon?: number }
        | undefined;
      if (focus && typeof focus.lat === "number" && typeof focus.lon === "number") {
        get().focusCamera(focus.lat, focus.lon, "Onion Intro-Point Flood");
      }
      await get().loadGeoState(targetTopo);
      emitLabMutation({
        source: "command_dock",
        action: "set_onion_intro_flood",
        target: opts.active ? "active" : "stopped",
        topologyId: targetTopo,
      });
    } catch (err) {
      set({
        error: err instanceof Error ? err.message : "Failed to update Onion Intro-Point Flood",
      });
    } finally {
      set({ mutating: false });
    }
  },

  setOnionPowDefense: async (opts) => {
    set({ mutating: true, error: null });
    try {
      const state = get();
      const targetTopo = opts.topologyId ?? state.topologyId;
      const res = await onyxApi.setOnionPowDefense({
        pow_enabled: opts.powEnabled ?? null,
        pow_queue_rate: opts.powQueueRate ?? null,
        pow_queue_burst: opts.powQueueBurst ?? null,
        intro_dos_enabled: opts.introDosEnabled ?? null,
        intro_dos_rate_per_sec: opts.introDosRatePerSec ?? null,
        intro_dos_burst_per_sec: opts.introDosBurstPerSec ?? null,
        target_onion_node_id: opts.targetOnionNodeId ?? null,
        topology_id: targetTopo,
      });
      const focus = (res as Record<string, unknown>).focus as
        | { lat?: number; lon?: number }
        | undefined;
      if (focus && typeof focus.lat === "number" && typeof focus.lon === "number") {
        get().focusCamera(focus.lat, focus.lon, "Equi-X PoW Defense");
      }
      await get().loadGeoState(targetTopo);
      emitLabMutation({
        source: "command_dock",
        action: "set_onion_pow_defense",
        target: opts.powEnabled ? "pow_on" : "pow_off",
        topologyId: targetTopo,
      });
    } catch (err) {
      set({
        error: err instanceof Error ? err.message : "Failed to update Equi-X PoW defense",
      });
    } finally {
      set({ mutating: false });
    }
  },

  setCircuitPadding: async (opts) => {
    set({ mutating: true, error: null });
    try {
      const state = get();
      const targetTopo = opts.topologyId ?? state.topologyId;
      const res = await onyxApi.setCircuitPadding({
        enabled: opts.enabled,
        profile: opts.profile ?? null,
        gap_threshold_ms: opts.gapThresholdMs ?? null,
        max_padding_overhead_pct: opts.maxPaddingOverheadPct ?? null,
        target_hs_obfuscation: opts.targetHsObfuscation ?? null,
        topology_id: targetTopo,
      });
      const focus = (res as Record<string, unknown>).focus as
        | { lat?: number; lon?: number }
        | undefined;
      if (focus && typeof focus.lat === "number" && typeof focus.lon === "number") {
        get().focusCamera(focus.lat, focus.lon, "Circuit Padding Machine");
      }
      await get().loadGeoState(targetTopo);
      emitLabMutation({
        source: "command_dock",
        action: "set_circuit_padding",
        target: opts.enabled ? (opts.profile ?? "enabled") : "disabled",
        topologyId: targetTopo,
      });
    } catch (err) {
      set({
        error: err instanceof Error ? err.message : "Failed to toggle Circuit Padding Machine",
      });
    } finally {
      set({ mutating: false });
    }
  },

  exportResearchBundle: async (topologyId, triggerDownload = true) => {
    set({ exportingBundle: true, error: null });
    try {
      const res = await onyxApi.exportResearchBundle({
        topology_id: topologyId ?? get().topologyId,
      });
      const bundle = (res as Record<string, unknown>).bundle as
        | ResearchBundleExportModel
        | undefined;
      if (bundle) {
        set({ lastResearchBundle: bundle });
        if (triggerDownload && typeof document !== "undefined") {
          const anchor = document.createElement("a");
          anchor.href = bundle.download_url;
          anchor.download = bundle.filename;
          anchor.rel = "noopener";
          document.body.appendChild(anchor);
          anchor.click();
          document.body.removeChild(anchor);
        }
        return bundle;
      }
      return null;
    } catch (err) {
      set({
        error: err instanceof Error ? err.message : "Failed to export Wireshark Research Bundle",
      });
      return null;
    } finally {
      set({ exportingBundle: false });
    }
  },

  toggleLiveWorld: async (enabled, forceRefresh = false) => {
    set({ mutating: true, error: null });
    try {
      const res = await onyxApi.toggleLiveWorld({
        enabled,
        force_refresh: forceRefresh,
      });
      const lw = (res as Record<string, unknown>).live_world as LiveWorldStateModel | undefined;
      if (lw) {
        set({ liveWorld: { ...DEFAULT_LIVE_WORLD, ...lw } });
      }
      await get().loadGeoState(get().topologyId);
    } catch (err) {
      set({
        error: err instanceof Error ? err.message : "Failed to switch Live World (Tor Onionoo) mode",
      });
    } finally {
      set({ mutating: false });
    }
  },

  setAgencyProfile: async (profileId, customCountries, topologyId) => {
    set({ mutating: true, error: null });
    try {
      await onyxApi.setAgencyProfile({
        profile_id: profileId,
        custom_countries: customCountries ?? null,
        topology_id: topologyId ?? get().topologyId,
      });
      await get().loadGeoState(topologyId ?? get().topologyId);
    } catch (err) {
      set({
        error: err instanceof Error ? err.message : "Failed to update intelligence agency profile",
      });
    } finally {
      set({ mutating: false });
    }
  },

  triggerAgencyOperation: async (opts) => {
    set({ mutating: true, error: null });
    try {
      const state = get();
      const res = await onyxApi.triggerAgencyOperation({
        operation_id: opts.operationId,
        action: opts.action,
        cable_id: opts.cableId ?? null,
        satellite_id: opts.satelliteId ?? null,
        spoof_mode: opts.spoofMode ?? null,
        topology_id: opts.topologyId ?? state.topologyId,
      });
      const focus = (res as Record<string, unknown>).focus as
        | { lat?: number; lon?: number }
        | undefined;
      if (focus && typeof focus.lat === "number" && typeof focus.lon === "number") {
        get().focusCamera(focus.lat, focus.lon, opts.operationId);
      }
      await get().loadGeoState(opts.topologyId ?? state.topologyId);
      emitLabMutation({
        source: "command_dock",
        action: `agency:${opts.operationId}`,
        target: opts.action,
        topologyId: opts.topologyId ?? state.topologyId,
      });
    } catch (err) {
      set({
        error: err instanceof Error ? err.message : "Failed to execute agency operation",
      });
    } finally {
      set({ mutating: false });
    }
  },

  resetAll: async () => {
    set({ mutating: true, error: null });
    try {
      const res = await onyxApi.resetGeoInfrastructure();
      get().hydrateFromResponse(res);
      emitLabMutation({
        source: "geo_control",
        action: "reset_all",
        topologyId: get().topologyId,
      });
    } catch (err) {
      set({ error: err instanceof Error ? err.message : "Failed to reset geo infrastructure" });
    } finally {
      set({ mutating: false });
    }
  },

  applyGeoEvent: (event) => {
    if (!event.event_type.startsWith("geo.")) return;
    if (event.seq <= get().lastSeq) return;
    const payload = (event.payload ?? {}) as Record<string, unknown>;
    const focus = payload.focus as { lat?: number; lon?: number } | undefined;
    if (focus && typeof focus.lat === "number" && typeof focus.lon === "number") {
      get().focusCamera(focus.lat, focus.lon, event.event_type);
    }
    const cmd = payload.command as ActiveGlobeCommandModel | undefined;
    if (cmd?.focus) {
      get().focusCamera(cmd.focus.lat, cmd.focus.lon, cmd.label);
    }
    void get().loadGeoState(event.topology_id ?? get().topologyId);
  },
}));
