/**
 * Canonical frontend API & UI types derived directly from the OpenAPI-generated schema.
 * Regenerate `openapi.generated.ts` via `npm run gen:types` whenever backend schemas change.
 */
import type { components } from "./openapi.generated";

export type Schema = components["schemas"];

export type ProvenanceMode = Schema["Mode"];
export type ResourceProfile = Schema["ResourceProfile"];
export type EventCategory = Schema["EventCategory"];
export type EventSeverity = Schema["EventSeverity"];

export type AuthStatusResponse = Omit<Schema["AuthStatusResponse"], "auth_mode"> & {
  auth_mode?: "local" | "token";
};
export type TokenExchangeResponse = Schema["TokenExchangeResponse"];
export type LogoutResponse = Schema["LogoutResponse"];
export type HealthResponse = Schema["HealthResponse"];
export type DatabaseHealthResponse = Schema["DatabaseHealthResponse"];
export type ToolProbe = Schema["ToolProbe"];
export type FeatureCapability = Schema["FeatureCapability"];
export type CapabilityReport = Schema["CapabilityReportResponse"];
export type DiskUsageSnapshot = Schema["DiskUsageSnapshot"];
export type AdmissionBudget = Schema["AdmissionBudget"];
export type ResourceSnapshot = Schema["ResourceSnapshotResponse"];
export type EnvironmentSnapshot = Schema["EnvironmentSnapshotResponse"];
export type DiagnosticsSnapshot = Schema["DiagnosticsSnapshotResponse"];
export type ProfileUpdateResponse = Schema["ProfileUpdateResponse"];
export type PanicResponse = Schema["PanicResponse"];
export type EventEnvelope = Schema["EventEnvelope"];
export type EventsListResponse = Schema["EventsListResponse"];
export type SubjectRef = Schema["SubjectRef"];

// Phase 4: Network Architect / Topology API types
export type NodeKind = Schema["NodeKind"];
export type ExecutionMode = Schema["Execution"];
export type TorBackend = "loopback" | "namespaced";
export type LinkKind = "lan" | "wan" | "logical";
export type LinkMedium =
  | "auto"
  | "subsea_fiber"
  | "terrestrial_fiber"
  | "leo_satellite"
  | "meo_satellite"
  | "geo_satellite"
  | "bridge_relay";
export type LinkConditions = Schema["LinkConditions"] & { medium?: LinkMedium };
export type GeoPosition = Schema["GeoPosition"];
export type NodeLayout = Schema["NodeLayout"];
export type NodeModel = Schema["NodeModel"];
export type LinkModel = Schema["LinkModel"];
export type TopologyModel = Schema["TopologyModel"];
export type TopologySummaryResponse = Schema["TopologySummaryResponse"];
export type TopologyListResponse = Schema["TopologyListResponse"];
export type TopologyRevisionSummary = Schema["TopologyRevisionSummary"];
export type TopologyRevisionDetailResponse = Schema["TopologyRevisionDetailResponse"];
export type TopologyRevisionListResponse = Schema["TopologyRevisionListResponse"];
export type TopologyResponse = Schema["TopologyResponse"];
export type TopologyDeleteResponse = Schema["TopologyDeleteResponse"];
export type NodeMutationResponse = Schema["NodeMutationResponse"];
export type NodeDeleteResponse = Schema["NodeDeleteResponse"];
export type LinkMutationResponse = Schema["LinkMutationResponse"];
export type LinkDeleteResponse = Schema["LinkDeleteResponse"];
export type ValidationIssue = Schema["ValidationIssue"];
export type TopologyValidationResponse = Schema["TopologyValidationResponse"];
export type TopologyImportResponse = Schema["TopologyImportResponse"];
export type NodeCreateRequest = Schema["NodeCreateRequest"];
export type NodeUpdateRequest = Schema["NodeUpdateRequest"];
export type LinkCreateRequest = Schema["LinkCreateRequest"];
export type LinkUpdateRequest = Schema["LinkUpdateRequest"];
export type TopologyCreateRequest = Schema["TopologyCreateRequest"];
export type TopologyUpdateRequest = Schema["TopologyUpdateRequest"];

// Phase 6: Deployments, Tor Infrastructure, Circuit Explorer, Protocol Lab & Tunnel Observatory
export type DeploymentCreateRequest = Schema["DeploymentCreateRequest"];
export type DeploymentNodeRuntimeResponse = Schema["DeploymentNodeRuntimeResponse"];
export type DeploymentDetailResponse = Schema["DeploymentDetailResponse"];
export type DeploymentSummaryResponse = Schema["DeploymentSummaryResponse"];
export type DeploymentListResponse = Schema["DeploymentListResponse"];
export type DeploymentNodesListResponse = Schema["DeploymentNodesListResponse"];
export type NodeRestartResponse = Schema["NodeRestartResponse"];
export type TorLogWarningEntry = Schema["TorLogWarningEntry"];
export type ChutneyStatus = Schema["ChutneyStatus"];
export type TorInstallationResponse = Schema["TorInstallationResponse"];
export type TorNodeStatusResponse = Schema["TorNodeStatusResponse"];
export type TorrcAuditIssue = Schema["TorrcAuditIssue"];
export type TorrcDeviation = Schema["TorrcDeviation"];
export type TorrcAuditReport = Schema["TorrcAuditReport"];
export type TorNodeTorrcResponse = Schema["TorNodeTorrcResponse"];
export type CircuitHopResponse = Schema["CircuitHopResponse"];
export type CircuitStatusHistoryEntry = Schema["CircuitStatusHistoryEntry"];
export type CircuitStreamSummary = Schema["CircuitStreamSummary"];
export type CircuitDetailResponse = Schema["CircuitDetailResponse"];
export type OnionRoleRelaySummary = Schema["OnionRoleRelaySummary"];
export type InferredRendezvousJoinResponse = Schema["InferredRendezvousJoinResponse"];
export type CircuitListResponse = Schema["CircuitListResponse"];
export type DirectedCircuitCreateRequest = Schema["DirectedCircuitCreateRequest"];
export type StreamItemResponse = Schema["StreamItemResponse"];
export type StreamListResponse = Schema["StreamListResponse"];
export type ConsensusRouterResponse = Schema["ConsensusRouterResponse"];
export type ConsensusResponse = Schema["ConsensusResponse"];
export type TorNewnymResponse = Schema["TorNewnymResponse"];
export type SocksProbeRequest = Schema["SocksProbeRequest"];
export type SocksProbeResponse = Schema["SocksProbeResponse"];
export type RawCircuitStatusResponse = Schema["RawCircuitStatusResponse"];
export type TunnelBridgeEntry = Schema["TunnelBridgeEntry"];
export type TunnelBridgeClientEntry = Schema["TunnelBridgeClientEntry"];
export type TunnelOrconnEntry = Schema["TunnelOrconnEntry"];
export type DaemonBandwidthEntry = Schema["DaemonBandwidthEntry"];
export type TunnelObservatoryResponse = Schema["TunnelObservatoryResponse"];
export type PluggableTransportSpec = Schema["PluggableTransportSpec"];
export type TransportCatalogueResponse = Schema["TransportCatalogueResponse"];
export type TorOptionSpec = Schema["TorOptionSpec"];
export type TorOptionAllowlistResponse = Schema["TorOptionAllowlistResponse"];
export type OptionValidationFinding = Schema["OptionValidationFinding"];
export type TorOptionsValidationReport = Schema["TorOptionsValidationReport"];
export type BridgeLineValidationReport = Schema["BridgeLineValidationReport"];

// Phase 7: Preflight, labd, Emulation, Traffic Probes, Generators & Measurements
export type PreflightCheckResult = Schema["PreflightCheckResult"];
export type PreflightRequest = Schema["PreflightRequest"];
export type PreflightResponse = Schema["PreflightResponse"];
export type LabdStatusResponse = Schema["LabdStatusResponse"];
export type LabdSelfTestResponse = Schema["LabdSelfTestResponse"];
export type EmulationLinkConditionRequest = Schema["EmulationLinkConditionRequest"];
export type EmulationLinkConditionResponse = Schema["EmulationLinkConditionResponse"];
export type EmulationLinkClearResponse = Schema["EmulationLinkClearResponse"];
export type EmulationPartitionRequest = Schema["EmulationPartitionRequest"];
export type EmulationPartitionResponse = Schema["EmulationPartitionResponse"];
export type EmulationPartitionHealResponse = Schema["EmulationPartitionHealResponse"];
export type EmulationNodeFailRequest = Schema["EmulationNodeFailRequest"];
export type EmulationNodeFailResponse = Schema["EmulationNodeFailResponse"];
export type EmulationNodeRecoverResponse = Schema["EmulationNodeRecoverResponse"];
export type EmulationStateResponse = Schema["EmulationStateResponse"];
export type TrafficProbeRequest = Schema["TrafficProbeRequest"];
export type TrafficProbeResponse = Schema["TrafficProbeResponse"];
export type TrafficGeneratorCreateRequest = Schema["TrafficGeneratorCreateRequest"];
export type TrafficGeneratorItem = Schema["TrafficGeneratorItem"];
export type TrafficGeneratorCreateResponse = Schema["TrafficGeneratorCreateResponse"];
export type TrafficGeneratorListResponse = Schema["TrafficGeneratorListResponse"];
export type TrafficGeneratorStopResponse = Schema["TrafficGeneratorStopResponse"];
export type MeasurementItemResponse = Schema["MeasurementItemResponse"];
export type EmulationMarkerItem = Schema["EmulationMarkerItem"];
export type MeasurementsListResponse = Schema["MeasurementsListResponse"];
export type InterfaceCounterItem = Schema["InterfaceCounterItem"];
export type InterfaceCountersResponse = Schema["InterfaceCountersResponse"];

// Phase 8: Packet Intelligence (Captures, TShark Analysis, Flows, Packets & Timeline)
export type CaptureStartRequest = Schema["CaptureStartRequest"];
export type CaptureValidateFilterRequest = Schema["CaptureValidateFilterRequest"];
export type CaptureValidateFilterResponse = Schema["CaptureValidateFilterResponse"];
export type CaptureSegmentInfo = Schema["CaptureSegmentInfo"];
export type CaptureRecordResponse = Schema["CaptureRecordResponse"];
export type CaptureListResponse = Schema["CaptureListResponse"];
export type CaptureDeleteResponse = Schema["CaptureDeleteResponse"];
export type ProtocolHierarchyItem = Schema["ProtocolHierarchyItem"];
export type SizeHistogramBin = Schema["SizeHistogramBin"];
export type SizeHistogramLayer = Schema["SizeHistogramLayer"];
export type LatencyDistributionStats = Schema["LatencyDistributionStats"];
export type CaptureTcpStats = Schema["CaptureTcpStats"];
export type CaptureVolumeBin = Schema["CaptureVolumeBin"];
export type CaptureBurstItem = Schema["CaptureBurstItem"];
export type CaptureTimingStats = Schema["CaptureTimingStats"];
export type CaptureCellCountEstimate = Schema["CaptureCellCountEstimate"];
export type CaptureCounterComparison = Schema["CaptureCounterComparison"];
export type TorChannelMatch = Schema["TorChannelMatch"];
export type TorChannelAggregate = Schema["TorChannelAggregate"];
export type CaptureFlowItem = Schema["CaptureFlowItem"];
export type TsharkTcpConversation = Schema["TsharkTcpConversation"];
export type CaptureSummaryResponse = Schema["CaptureSummaryResponse"];
export type CaptureFlowsResponse = Schema["CaptureFlowsResponse"];
export type CapturePacketRow = Schema["CapturePacketRow"];
export type CapturePacketsResponse = Schema["CapturePacketsResponse"];
export type CaptureTimelineOverlayEvent = Schema["CaptureTimelineOverlayEvent"];
export type CaptureTimelineResponse = Schema["CaptureTimelineResponse"];

// Phase 9: Attack Laboratory & Adversary Model Engine
export type AdversaryObservationPoint = Schema["AdversaryObservationPointSchema"];
export type AdversaryProfileModel = Schema["AdversaryProfileModel"];
export type AdversaryProfileResponse = Schema["AdversaryProfileResponse"];
export type AdversaryProfileListResponse = Schema["AdversaryProfileListResponse"];
export type AdversaryProfileDetailResponse = Schema["AdversaryProfileDetailResponse"];
export type AdversaryProfileDeleteResponse = Schema["AdversaryProfileDeleteResponse"];
export type VisibilityCheckRequest = Schema["VisibilityCheckRequest"];
export type VisibilityCheckResponse = Schema["VisibilityCheckResponse"];
export type AdversaryObservationsResponse = Schema["AdversaryObservationsResponse"];
export type AttackCatalogueItem = Schema["AttackCatalogueItem"];
export type AttackCatalogueResponse = Schema["AttackCatalogueResponse"];
export type AttackWatchdogLimits = Schema["AttackWatchdogLimits"];
export type AttackWatchdogHostTelemetry = Schema["AttackWatchdogHostTelemetry"];
export type AttackWatchdogStatusResponse = Schema["AttackWatchdogStatusResponse"];
export type AttackStartRequest = Schema["AttackStartRequest"];
export type AttackStopRequest = Schema["AttackStopRequest"];
export type AttackRecordResponse = Schema["AttackRecordResponse"];
export type AttackListResponse = Schema["AttackListResponse"];
export type SybilMonteCarloRequest = Schema["SybilMonteCarloRequest"];
export type SybilModelPerCircuitResponse = Schema["SybilModelPerCircuitResponse"];
export type SybilModelTimelinePoint = Schema["SybilModelTimelinePoint"];
export type SybilModelResponse = Schema["SybilModelResponse"];

// Phase 10: Defence Laboratory, Config Audit/Drift & S29 Comparisons
export type DefenceCatalogueItem = Schema["DefenceCatalogueItem"];
export type ComparisonTemplateItem = Schema["ComparisonTemplateItem"];
export type DefenceCatalogueResponse = Schema["DefenceCatalogueResponse"];
export type DefenceActivateRequest = Schema["DefenceActivateRequest"];
export type DefenceDeactivateRequest = Schema["DefenceDeactivateRequest"];
export type DefenceRecordResponse = Schema["DefenceRecordResponse"];
export type DefenceListResponse = Schema["DefenceListResponse"];
export type ConfigAuditRequest = Schema["ConfigAuditRequest"];
export type ConfigAuditOptionCheck = Schema["ConfigAuditOptionCheck"];
export type ConfigAuditNodeReport = Schema["ConfigAuditNodeReport"];
export type ConfigDriftFinding = Schema["ConfigDriftFinding"];
export type BinaryIntegrityEntry = Schema["BinaryIntegrityEntry"];
export type DowngradeIndicatorEntry = Schema["DowngradeIndicatorEntry"];
export type ConfigAuditResponse = Schema["ConfigAuditResponse"];
export type RelayHealthInputs = Schema["RelayHealthInputs"];
export type RelayHealthEntry = Schema["RelayHealthEntry"];
export type RelayHealthResponse = Schema["RelayHealthResponse"];
export type ComparisonHypothesisInput = Schema["ComparisonHypothesisInput"];
export type DefenceComparisonRequest = Schema["DefenceComparisonRequest"];
export type DefenceComparisonResponse = Schema["DefenceComparisonResponse"];
export type DefenceComparisonListResponse = Schema["DefenceComparisonListResponse"];

// Phase 11: Research Engine (Statistics, Correlation, Fingerprinting, Anomaly, Comparison)
export type AnalysisJobCreateRequest = Schema["AnalysisJobCreateRequest"];
export type AnalysisJobResponse = Schema["AnalysisJobResponse"];
export type AnalysisJobListResponse = Schema["AnalysisJobListResponse"];
export type AnalysisResultResponse = Schema["AnalysisResultResponse"];
export type AnalysisResultListResponse = Schema["AnalysisResultListResponse"];
export type AnalysisReproduceResponse = Schema["AnalysisReproduceResponse"];

// Phase 12: Experiment Management, Catalogue S01-S30, Playback, Comparisons & Reports
export type CatalogueScenarioResponse = Schema["CatalogueScenarioResponse"];
export type CatalogueScenarioListResponse = Schema["CatalogueScenarioListResponse"];
export type ExperimentCreateRequest = Schema["ExperimentCreateRequest"];
export type ExperimentFromTemplateRequest = Schema["ExperimentFromTemplateRequest"];
export type ExperimentUpdateRequest = Schema["ExperimentUpdateRequest"];
export type ExperimentDuplicateRequest = Schema["ExperimentDuplicateRequest"];
export type ExperimentImportRequest = Schema["ExperimentImportRequest"];
export type ExperimentResponse = Schema["ExperimentResponse"];
export type ExperimentListResponse = Schema["ExperimentListResponse"];
export type ExperimentVersionResponse = Schema["ExperimentVersionResponse"];
export type ExperimentVersionListResponse = Schema["ExperimentVersionListResponse"];
export type ExperimentValidationIssueResponse = Schema["ExperimentValidationIssueResponse"];
export type ExperimentValidationResponse = Schema["ExperimentValidationResponse"];
export type RunStartRequest = Schema["RunStartRequest"];
export type RunRerunRequest = Schema["RunRerunRequest"];
export type RunResponse = Schema["RunResponse"];
export type SchedulerStatusResponse = Schema["SchedulerStatusResponse"];
export type RunBatchStartResponse = Schema["RunBatchStartResponse"];
export type RunListResponse = Schema["RunListResponse"];
export type RunMeasurementItemResponse = Schema["RunMeasurementItemResponse"];
export type RunMeasurementsResponse = Schema["RunMeasurementsResponse"];
export type RunEventsResponse = Schema["RunEventsResponse"];
export type RunPlaybackResponse = Schema["RunPlaybackResponse"];
export type RunComparisonCreateRequest = Schema["RunComparisonCreateRequest"];
export type RunComparisonResponse = Schema["RunComparisonResponse"];
export type RunComparisonListResponse = Schema["RunComparisonListResponse"];
export type ReportCreateRequest = Schema["ReportCreateRequest"];
export type ReportResponse = Schema["ReportResponse"];
export type ReportListResponse = Schema["ReportListResponse"];
export type AnalysisDatasetItem = Schema["AnalysisDatasetItem"];
export type AnalysisCaptureOption = Schema["AnalysisCaptureOption"];
export type AnalysisDatasetsResponse = Schema["AnalysisDatasetsResponse"];
export type TokenRotateResponse = Schema["TokenRotateResponse"];
export type LabCaSummary = Schema["LabCaSummary"];
export type WebTunnelPlanRequest = Schema["WebTunnelPlanRequest"];
export type WebTunnelPlanResponse = Schema["WebTunnelPlanResponse"];

// Phase 14: Geo-Infrastructure, Subsea Cables, Satellites, Censorship, Conflux & Live Command Dock
export type GeoCountryItem = Schema["GeoCountryItem"];
export type GeoCountriesListResponse = Schema["GeoCountriesListResponse"];
export type GeoStateResponse = Schema["GeoStateResponse"];
export type GeoActionResponse = Schema["GeoActionResponse"];
export type GeoBuildTopologyRequest = Schema["GeoBuildTopologyRequest"];
export type GeoPinNodeCountryRequest = Schema["GeoPinNodeCountryRequest"];
export type GeoCableToggleRequest = Schema["GeoCableToggleRequest"];
export type GeoSatelliteToggleRequest = Schema["GeoSatelliteToggleRequest"];
export type GeoNodeTransportRequest = Schema["GeoNodeTransportRequest"];
export type GeoCensorshipRequest = Schema["GeoCensorshipRequest"];
export type GeoCensorshipBypassRequest = Schema["GeoCensorshipBypassRequest"];
export type GeoConfluxEnableRequest = Schema["GeoConfluxEnableRequest"];
export type GeoCommandRequest = Schema["GeoCommandRequest"];
export type GeoCommandClearRequest = Schema["GeoCommandClearRequest"];
// Phase 15: BGP Prefix Hijacking, Asymmetric RAPTOR & RPKI/Counter-RAPTOR
export type GeoBgpHijackRequest = Schema["GeoBgpHijackRequest"];
export type GeoAsymmetricRaptorRequest = Schema["GeoAsymmetricRaptorRequest"];
export type GeoBgpClearRequest = Schema["GeoBgpClearRequest"];
export type GeoRpkiToggleRequest = Schema["GeoRpkiToggleRequest"];
// Phase 16: Tor v3 Onion Service Equi-X Proof-of-Work & Intro-Point DoS Defense
export type GeoOnionFloodRequest = Schema["GeoOnionFloodRequest"];
export type GeoOnionPowDefenseRequest = Schema["GeoOnionPowDefenseRequest"];
export type GeoCircuitPaddingRequest = Schema["GeoCircuitPaddingRequest"];
export type GeoResearchBundleExportRequest = Schema["GeoResearchBundleExportRequest"];
export type GeoLiveWorldToggleRequest = Schema["GeoLiveWorldToggleRequest"];
export type GeoAgencyProfileRequest = Schema["GeoAgencyProfileRequest"];
export type GeoAgencyOperationRequest = Schema["GeoAgencyOperationRequest"];

export type GlobeThemeId =
  | "obsidian-monochrome"
  | "tactical-cyber-dark"
  | "satellite-topographic"
  | "high-contrast-blueprint"
  | "jurisdiction-risk-heatmap";

export type JurisdictionBloc = "five_eyes" | "nine_eyes" | "fourteen_eyes" | "non_aligned";
export type CensorshipMode =
  | "off"
  | "tls_directory_block"
  | "active_probing_obfs4_block"
  | "full_blackout";
export type BypassMethod = "none" | "webtunnel" | "satellite_bridge";
export type OrbitalShell = "LEO" | "MEO" | "GEO";
export type TransportPreference =
  | "auto"
  | "subsea_fiber"
  | "leo_satellite"
  | "meo_satellite"
  | "geo_satellite";
export type GlobeCommandId =
  | "timing_correlation"
  | "website_fingerprinting"
  | "guard_sybil_eclipse"
  | "relay_dos"
  | "s24_node_isolation"
  | "s25_cover_traffic"
  | "s26_traffic_shaping"
  | "tor_padding";

export interface SubmarineCableModel {
  id: string;
  name: string;
  corridor: string;
  length_km: number;
  base_rtt_ms: number;
  capacity_tbps: number;
  status: "operational" | "severed";
  midpoint: { lat: number; lon: number };
  landing_stations: { name: string; country_code: string; lat: number; lon: number }[];
  waypoints: [number, number][];
  regions: string[];
}

export interface SatelliteModel {
  id: string;
  name: string;
  shell: OrbitalShell;
  altitude_km: number;
  inclination_deg: number;
  base_lon_deg: number;
  base_lat_deg: number;
  orbital_speed_deg_s: number;
  rtt_ms: number;
  handover_jitter_ms: number;
  coverage_radius_deg: number;
  status: "operational" | "offline";
}

export interface SatelliteShellSummary {
  shell: OrbitalShell;
  total: number;
  operational: number;
  status: "operational" | "offline";
}

export interface CountryCensorshipModel {
  country_code: string;
  country_name: string;
  mode: CensorshipMode;
  bypass_method: BypassMethod;
  standard_tor_blocked: boolean;
  effective_blocked: boolean;
  enforced_namespaces: string[];
  webtunnel_bridge_url: string | null;
  webtunnel_ca_fingerprint: string | null;
  satellite_id: string | null;
  updated_at: string;
}

export interface GeoNodeMetaModel {
  node_id: string;
  name: string;
  kind: NodeKind;
  lat: number;
  lon: number;
  basis: "illustrative" | "declared";
  country_code: string;
  country_name: string;
  region: string;
  hub_city: string;
  as_number: string;
  as_org: string;
  jurisdiction_bloc: JurisdictionBloc;
  transport_preference: TransportPreference;
}

export interface GeoLinkPhysicsModel {
  link_id: string;
  a: string;
  b: string;
  node_a_name: string;
  node_b_name: string;
  country_a: string;
  country_b: string;
  great_circle_km: number;
  corridor_km: number;
  transport_medium:
    | "terrestrial_fiber"
    | "subsea_fiber"
    | "leo_satellite"
    | "meo_satellite"
    | "geo_satellite"
    | "severed";
  cable_id: string | null;
  cable_name: string | null;
  satellite_id: string | null;
  satellite_name: string | null;
  satellite_shell: OrbitalShell | null;
  rtt_ms: number;
  jitter_ms: number;
  loss_pct: number;
  failover_active: boolean;
  failover_reason: string | null;
  censorship_blocked: boolean;
  webtunnel_pierced: boolean;
  satellite_pierced: boolean;
}

export interface JurisdictionRiskModel {
  id: string;
  source_kind: "live_circuit" | "topology_pair" | "bgp_hijack";
  circuit_id: string | null;
  guard_node_id: string;
  guard_name: string;
  exit_node_id: string;
  exit_name: string;
  mode: "inferred";
  risk_level: "low" | "moderate" | "high" | "critical";
  reasons: string[];
  guard_country: string | null;
  guard_as: string | null;
  guard_bloc: JurisdictionBloc | null;
  exit_country: string | null;
  exit_as: string | null;
  exit_bloc: JurisdictionBloc | null;
}

export interface ConfluxStateModel {
  enabled: boolean;
  topology_id?: string;
  client_node_id?: string;
  exit_node_id?: string;
  leg_a_node_ids?: string[];
  leg_b_node_ids?: string[];
  leg_a_rtt_ms?: number;
  leg_b_rtt_ms?: number;
  leg_a_throughput_mbps?: number;
  leg_b_throughput_mbps?: number;
  combined_throughput_mbps?: number;
  gain_pct?: number;
  circuit_a_id?: string | null;
  circuit_b_id?: string | null;
  mode?: "real" | "simulated";
  enabled_at?: string;
}

export interface ActiveGlobeCommandModel {
  command_id: GlobeCommandId;
  category: "attack" | "defence";
  label: string;
  scenario_ref: string;
  target_node_ids: string[];
  focus: { lat: number; lon: number };
  mode: "real" | "simulated";
  backend_record_id: string | null;
  summary: string;
  started_at: string;
}

export type BgpHijackStatus = "idle" | "hijacked" | "deflected" | "evacuated";
export type BgpTargetRole = "guard" | "exit";

export interface BgpCorrelationRiskAlertModel {
  severity: "critical" | "high";
  title: string;
  detail: string;
  rogue_as: string;
  rogue_country: string;
  target_node_id: string;
  target_node_name: string;
  asymmetric_raptor: boolean;
  observed_directions: string[];
  detour_added_rtt_ms: number;
}

export interface BgpHijackStateModel {
  active: boolean;
  status: BgpHijackStatus;
  hijack_id: string;
  topology_id: string | null;
  rogue_as: string;
  rogue_org: string;
  rogue_country: string;
  rogue_country_name: string;
  rogue_lat: number;
  rogue_lon: number;
  target_role: BgpTargetRole;
  target_node_id: string | null;
  target_node_name: string | null;
  target_as: string | null;
  target_country: string | null;
  legitimate_prefix: string;
  announced_prefix: string;
  asymmetric_raptor: boolean;
  detour_added_rtt_ms: number;
  affected_link_ids: string[];
  diverted_path_node_ids: string[];
  asymmetric_return_node_ids: string[];
  correlation_risk_alert: BgpCorrelationRiskAlertModel | null;
  enforced_namespaces: string[];
  mode: "real" | "simulated";
  rov_verdict: string | null;
  rov_reason: string | null;
  updated_at: string;
}

export interface RoaEntryModel {
  node_id: string;
  node_name: string;
  node_kind: string;
  origin_as: string;
  country_code: string;
  prefix: string;
  max_length: number;
  roa_protected: boolean;
}

export interface CounterRaptorGuardWeightModel {
  node_id: string;
  node_name: string;
  as_number: string;
  country_code: string;
  jurisdiction_bloc: JurisdictionBloc;
  roa_protected: boolean;
  resilience_score: number;
  selection_weight: number;
  hijack_targeted: boolean;
}

export interface DeflectedBgpAnnouncementModel {
  timestamp: string;
  rogue_as: string;
  rogue_country: string;
  rogue_org: string;
  announced_prefix: string;
  target_node_id: string | null;
  target_node_name: string | null;
  expected_origin_as: string;
  max_length: number;
  verdict: string;
  reason: string;
}

export interface EvacuatedCircuitModel {
  previous_guard_id: string | null;
  previous_guard_name: string | null;
  new_guard_id: string;
  new_guard_name: string;
  new_guard_as: string;
  new_guard_country: string;
  new_guard_resilience_score: number;
  evacuated_path_node_ids: string[];
  circuit_id: string | null;
  evacuation_time_ms: number;
  mode: "real" | "simulated";
  evacuated_at: string;
}

export interface RpkiCounterRaptorStateModel {
  enabled: boolean;
  rpki_rov_enabled: boolean;
  counter_raptor_enabled: boolean;
  roa_entries: RoaEntryModel[];
  guard_weights: CounterRaptorGuardWeightModel[];
  deflected_announcements: DeflectedBgpAnnouncementModel[];
  evacuated_circuit: EvacuatedCircuitModel | null;
  updated_at: string;
}

export type OnionPowStatus =
  | "idle"
  | "under_flood"
  | "pow_mitigating"
  | "intro_dos_mitigating"
  | "defended";

export interface OnionFloodSourceModel {
  id: string;
  country_code: string;
  country_name: string;
  as_number: string;
  lat: number;
  lon: number;
}

export interface OnionPowTelemetryPointModel {
  t_s: number;
  suggested_effort: number;
  equix_solve_ms: number;
  flood_offered_rps: number;
  flood_intro_dropped_rps: number;
  flood_pqueue_throttled_rps: number;
  flood_admitted_rps: number;
  legit_offered_rps: number;
  legit_admitted_rps: number;
  legit_survival_pct: number;
  legit_latency_ms: number;
  pqueue_depth: number;
  pqueue_utilization_pct: number;
}

export interface OnionPowStateModel {
  flood_active: boolean;
  status: OnionPowStatus;
  topology_id: string | null;
  target_onion_node_id: string | null;
  target_onion_node_name: string | null;
  onion_address: string | null;
  onion_country: string | null;
  onion_lat: number | null;
  onion_lon: number | null;
  intro_point_node_ids: string[];
  legit_client_node_ids: string[];
  flood_sources: OnionFloodSourceModel[];
  flood_rate_rps: number;
  legit_client_rate_rps: number;
  botnet_sources: number;
  pow_enabled: boolean;
  pow_queue_rate: number;
  pow_queue_burst: number;
  intro_dos_enabled: boolean;
  intro_dos_rate_per_sec: number;
  intro_dos_burst_per_sec: number;
  pow_supported: boolean;
  pow_support_reason: string;
  tor_verify_config_ok: boolean | null;
  tor_verify_message: string | null;
  tor_reload_sent: boolean;
  torrc_directives: string[];
  suggested_effort: number;
  equix_solve_ms: number;
  pqueue_depth: number;
  pqueue_utilization_pct: number;
  flood_throttled_pct: number;
  legit_survival_pct: number;
  legit_survival_latency_ms: number;
  baseline_latency_ms: number;
  telemetry_series: OnionPowTelemetryPointModel[];
  mode: "real" | "simulated";
  telemetry_mode: "real" | "simulated";
  updated_at: string;
}

// Phase 17: Adaptive Circuit Padding State Machine, Onion-Peel X-Ray & Research Bundle
export type PaddingMachineState = "IDLE" | "BURST_OBSERVED" | "GAP_INJECTION";
export type PaddingMachineProfile =
  | "interspace_wf_hs"
  | "hs_intro_rend_obfuscation"
  | "wf_gap_filler";

export interface PaddingTransitionPointModel {
  step: number;
  t_ms: number;
  from_state: PaddingMachineState;
  to_state: PaddingMachineState;
  trigger: string;
  cell_command: string;
  real_cells: number;
  padding_cells: number;
  inter_packet_gap_ms: number;
  masked_gap_ms: number;
  cumulative_overhead_pct: number;
  hs_signature_masked: boolean;
}

export interface ClassifierMetricsSideModel {
  recall: number;
  fpr: number;
  precision: number;
  f1: number;
  roc_auc: number;
  mean_gap_ms: number;
  mean_gap_ci_95: [number, number] | null;
}

export interface CircuitPaddingClassifierComparisonModel {
  before: ClassifierMetricsSideModel;
  after: ClassifierMetricsSideModel;
  delta_recall: number;
  delta_fpr: number;
  delta_f1: number;
  mann_whitney_u: number | null;
  mann_whitney_p: number | null;
  cliffs_delta: number | null;
  cliffs_magnitude: string;
  gap_diff_ci_95: [number, number] | null;
  statistically_significant: boolean;
  defense_active: boolean;
}

export interface CircuitPaddingStateModel {
  enabled: boolean;
  status: "idle" | "negotiating" | "active";
  current_state: PaddingMachineState;
  profile: PaddingMachineProfile;
  machine_id: string;
  machine_label: string;
  negotiated_command: string;
  gap_threshold_ms: number;
  max_padding_overhead_pct: number;
  target_hs_obfuscation: boolean;
  topology_id: string | null;
  target_circuit_hops: string[];
  tor_conf_applied: boolean;
  tor_directives: string[];
  real_cells_sent: number;
  padding_cells_sent: number;
  padding_overhead_pct: number;
  hs_intro_rend_masked_pct: number;
  state_counts: Record<PaddingMachineState, number>;
  transitions: PaddingTransitionPointModel[];
  classifier_comparison: CircuitPaddingClassifierComparisonModel | null;
  baseline_gaps_ms: number[];
  defended_gaps_ms: number[];
  mode: "real" | "simulated";
  telemetry_mode: "real" | "simulated";
  updated_at: string;
}

export interface OnionPeelLayerModel {
  layer_index: number;
  hop_index: number;
  role: string;
  layer_title: string;
  hop_node_id: string;
  hop_name: string;
  country_code: string;
  country_name: string;
  as_number: string;
  as_org: string;
  jurisdiction_bloc: "five_eyes" | "nine_eyes" | "fourteen_eyes" | "non_aligned";
  jurisdiction_risk_level: "low" | "moderate" | "elevated" | "high" | "critical";
  ephemeral_circ_id: string;
  symmetric_cipher_envelope: string;
  key_agreement: string;
  propagation_rtt_ms: number;
  cumulative_rtt_ms: number;
  cell_size_bytes: number;
  link_v4_cell_bytes: number;
  cell_throughput_cps: number;
  throughput_kbps: number;
  padding_machine_active: boolean;
}

export interface CircuitOnionXRayModel {
  circuit_id: string;
  tor_circ_id: string;
  purpose: string;
  status: string;
  mode: "real" | "simulated";
  client: {
    node_id: string;
    name: string;
    kind: string;
    country_code: string;
    country_name: string;
    as_number: string;
    as_org: string;
    jurisdiction_bloc: "five_eyes" | "nine_eyes" | "fourteen_eyes" | "non_aligned";
    jurisdiction_risk_level: string;
  };
  hop_node_ids: string[];
  total_rtt_ms: number;
  total_cell_rate_cps: number;
  throughput_kbps: number;
  padding_machine_active: boolean;
  layers: OnionPeelLayerModel[];
}

export interface ResearchBundleExportModel {
  bundle_id: string;
  filename: string;
  download_url: string;
  sha256: string;
  size_bytes: number;
  namespaces: string[];
  pcapng_files: Array<{
    namespace: string;
    filename: string;
    ip_address: string;
    peer_ip: string;
    packet_count: number;
    total_bytes: number;
    size_bytes: number;
    provenance: "real" | "simulated";
    sha256: string;
  }>;
  wireshark_files: string[];
  telemetry_file: string;
  notebook_file: string;
  manifest_file: string;
  stats_summary: Record<string, unknown>;
  provenance: "real" | "mixed" | "simulated";
  created_at: string;
}

export interface LiveWorldCountryWeight {
  country_code: string;
  country_name: string;
  lat: number;
  lon: number;
  relay_count: number;
  estimated_total_relays: number;
  guard_count: number;
  exit_count: number;
  consensus_weight_pct: number;
  top_asns: Array<{
    as_number: string;
    as_name: string;
    relay_count: number;
    share_pct: number;
  }>;
  top_as_share_pct: number;
}

export interface LiveWorldAsnShare {
  as_number: string;
  as_name: string;
  primary_country: string;
  relay_count: number;
  consensus_weight_pct: number;
}

export interface LiveWorldStateModel {
  enabled: boolean;
  source: "demo" | "onionoo_live" | "onionoo_cached" | "onionoo_unavailable";
  fetched_at: string | null;
  cache_path: string | null;
  total_relays: number;
  total_bridges: number;
  sampled_details_count: number;
  country_weights: Record<string, LiveWorldCountryWeight>;
  asn_shares: LiveWorldAsnShare[];
  last_error: string | null;
  mode: "real" | "simulated";
  updated_at: string;
}

export type AgencyProfileId =
  | "five_eyes"
  | "nine_eyes"
  | "fourteen_eyes"
  | "sovereign_dpi"
  | "custom";

export type AgencyOperationId =
  | "subsea_tap"
  | "satellite_jam_spoof"
  | "flow_watermark"
  | "onion_guard_discovery"
  | "rogue_exit_tamper";

export type AgencyOperationAction = "attack" | "mitigate" | "clear";
export type SatelliteAttackMode = "jamming" | "spoofing" | "orbital_hijack";

export interface AgencyProfileModel {
  id: AgencyProfileId;
  name: string;
  short_label: string;
  description: string;
  agencies: string[];
  country_codes: string[];
  color_hex: string;
}

export interface AgencyOperationModel {
  operation_id: AgencyOperationId;
  title: string;
  attack_label: string;
  defense_label: string;
  status: "idle" | "attack_active" | "mitigated";
  attack_active: boolean;
  mitigated: boolean;
  target_cable_id: string | null;
  target_cable_name: string | null;
  target_satellite_id: string | null;
  target_satellite_name: string | null;
  spoof_mode: SatelliteAttackMode | null;
  target_node_ids: string[];
  guard_node_id: string | null;
  middle_node_id: string | null;
  exit_node_id: string | null;
  onion_node_id: string | null;
  vanguard_layer2_node_ids: string[];
  vanguard_layer3_node_ids: string[];
  focus: { lat: number; lon: number };
  correlation_confidence_pct: number;
  packet_loss_pct: number;
  added_rtt_ms: number;
  watermark_snr_db: number;
  guard_discovery_prob_pct: number;
  cleartext_leak_alerts: number;
  enforced_namespaces: string[];
  summary: string;
  mitigation_summary: string;
  mode: "real" | "simulated";
  updated_at: string;
}

export interface AgencyTradecraftStateModel {
  active_profile: AgencyProfileId;
  profile_name: string;
  profile_short_label: string;
  profile_description: string;
  profile_color: string;
  agencies: string[];
  active_country_codes: string[];
  custom_countries: string[];
  profiles: AgencyProfileModel[];
  operations: Record<AgencyOperationId, AgencyOperationModel>;
  tapped_cable_ids: string[];
  jammed_satellite_ids: string[];
  watched_node_ids: string[];
  dual_end_exposed_circuits: number;
  active_attack_count: number;
  mitigated_count: number;
  overall_correlation_risk_pct: number;
  updated_at: string;
}

export type SectionId =
  | "overview"
  | "network-architect"
  | "globe-mode"
  | "telemetry-wall"
  | "tor-infrastructure"
  | "circuit-explorer"
  | "attack-laboratory"
  | "defence-laboratory"
  | "protocol-laboratory"
  | "tunnel-observatory"
  | "packet-intelligence"
  | "traffic-research"
  | "performance-laboratory"
  | "adversary-console"
  | "experiment-builder"
  | "event-timeline"
  | "reports"
  | "settings";

export type NodeRuntimeStatus =
  | "defined"
  | "deploying"
  | "starting"
  | "bootstrapping"
  | "running"
  | "degraded"
  | "isolated"
  | "failed"
  | "stopped";

export interface MetricWireSeries {
  metric: string;
  subject: Record<string, string | null>;
  points: [string, number][];
  unit: string;
  mode: ProvenanceMode;
}

export interface FailureImpactSummary {
  total_links: number;
  degraded_links: number;
  rerouted_links: number;
  severed_links: number;
  affected_countries: number;
  affected_circuits: number;
  avg_baseline_rtt_ms: number;
  avg_current_rtt_ms: number;
  latency_delta_ms: number;
  avg_loss_pct: number;
  bandwidth_capacity_pct: number;
  availability_score_pct: number;
}

export interface FailureImpactCableRow {
  cable_id: string;
  name: string;
  corridor: string;
  status: string;
  capacity_tbps: number;
  length_km: number;
  bound_links: number;
  rerouted_links: number;
  severed_links: number;
  avg_latency_delta_ms: number;
  affected_countries: string[];
  affected_circuits: number;
}

export interface FailureImpactSatelliteRow {
  satellite_id: string;
  name: string;
  shell: "LEO" | "MEO" | "GEO";
  status: string;
  altitude_km: number;
  base_rtt_ms: number;
  bound_links: number;
  failover_links: number;
  affected_countries: string[];
}

export interface FailureImpactLinkRow {
  link_id: string;
  a: string;
  b: string;
  a_name: string;
  b_name: string;
  country_a: string;
  country_b: string;
  configured_medium: string;
  active_medium: string;
  cable_name: string | null;
  satellite_name: string | null;
  baseline_rtt_ms: number;
  current_rtt_ms: number;
  rtt_delta_ms: number;
  loss_pct: number;
  bandwidth_mbps: number;
  failover_active: boolean;
  severed: boolean;
  degraded: boolean;
  failover_reason: string | null;
}

export interface FailureImpactNodeRow {
  node_id: string;
  name: string;
  kind: string;
  country_code: string;
  country_name: string;
  status: string;
  transport_preference: string;
  incident_links: number;
  degraded_links: number;
  avg_rtt_ms: number;
  max_loss_pct: number;
  active_circuits: number;
  censorship_mode: string;
  bypass_method: string;
}

export interface FailureImpactCountryRow {
  country_code: string;
  country_name: string;
  region: string;
  node_count: number;
  link_count: number;
  degraded_links: number;
  rerouted_links: number;
  severed_links: number;
  avg_baseline_rtt_ms: number;
  avg_rtt_ms: number;
  avg_loss_pct: number;
  censorship_mode: string;
  bypass_method: string;
  availability_pct: number;
}

export interface FailureImpactReportResponse {
  topology_id: string | null;
  topology_name: string | null;
  summary: FailureImpactSummary;
  cables: FailureImpactCableRow[];
  satellites: FailureImpactSatelliteRow[];
  links: FailureImpactLinkRow[];
  nodes: FailureImpactNodeRow[];
  countries: FailureImpactCountryRow[];
  as_of_seq?: number;
}

export interface ShowcaseScenarioItem {
  id: string;
  title: string;
  category: string;
  summary: string;
  topology_name: string;
  countries: string[];
  target_modules: SectionId[];
  camera_focus: { lat: number; lon: number };
}

export interface ShowcaseScenarioListResponse {
  scenarios: ShowcaseScenarioItem[];
  count: number;
  as_of_seq: number;
}

export interface ShowcaseScenarioRunResponse {
  scenario: ShowcaseScenarioItem;
  topology_id: string;
  actions: string[];
  analysis_job_ids: string[];
  impact_summary: FailureImpactSummary;
  as_of_seq: number;
}

export interface ProtocolApplyRequest {
  topology_id: string;
  transport: "none" | "obfs4" | "webtunnel" | "snowflake" | "meek";
  use_bridges: boolean;
  padding_mode: "default" | "reduced" | "disabled";
  pow_defense_enabled: boolean;
  target_node_ids?: string[] | null;
}

export interface ProtocolApplyResponse {
  topology_id: string;
  version: number;
  transport: string;
  transport_available: boolean;
  binary_name: string | null;
  binary_path: string | null;
  feasibility: string;
  updated_nodes: string[];
  webtunnel_plan: Record<string, unknown> | null;
  honesty_note: string;
  as_of_seq: number;
}

export type TunnelTransportId = "none" | "obfs4" | "webtunnel" | "snowflake" | "meek";
export type TunnelRole =
  | "bridge"
  | "proxy"
  | "guard"
  | "middle"
  | "exit"
  | "client"
  | "onion_service";
export type TunnelActionKind = "start" | "stop" | "probe" | "configure";
export type TunnelAttackKind =
  | "compromised_node"
  | "active_probing_dpi"
  | "mitm_replay_downgrade"
  | "tunnel_disruption_dos"
  | "traffic_correlation_wf";
export type TunnelCountermeasureId =
  | "none"
  | "obfs4_iat2"
  | "webtunnel_lab_ca"
  | "conflux_multipath"
  | "circuit_padding"
  | "equix_pow"
  | "strict_tls_pinning";

export interface TunnelSessionModel {
  transport: TunnelTransportId;
  name: string;
  status: "running" | "stopped" | "degraded" | "blocked";
  execution_mode: "real" | "simulated";
  binary_installed: boolean;
  binary_name: string | null;
  role: TunnelRole;
  target_node_id: string | null;
  target_node_name: string | null;
  country_code: string | null;
  iat_mode: number;
  padding_mode: "default" | "reduced" | "disabled";
  front_domain: string;
  secret_path: string;
  stun_server: string;
  extra_delay_ms: number;
  bandwidth_kbit: number;
  last_rtt_ms: number;
  last_ttfb_ms: number;
  last_goodput_mbps: number;
  last_loss_pct: number;
  last_jitter_ms: number;
  last_circ_build_ms: number;
  dpi_detectability_pct: number;
  wf_accuracy_pct: number;
  correlation_r: number;
  iat_resilience_pct: number;
  active_countermeasure: TunnelCountermeasureId;
  probes_run: number;
  updated_at: string;
}

export interface TunnelComparisonRow {
  transport: TunnelTransportId;
  name: string;
  status: string;
  execution_mode: "real" | "simulated";
  binary_installed: boolean;
  iat_mode: number;
  rtt_ms: number;
  ttfb_ms: number;
  goodput_mbps: number;
  loss_pct: number;
  jitter_ms: number;
  dpi_detectability_pct: number;
  wf_accuracy_pct: number;
  correlation_r: number;
  iat_resilience_pct: number;
  active_attacks: number;
  countermeasure: TunnelCountermeasureId;
}

export interface TunnelWireDiagnosticRow {
  frame_no: number;
  protocol: string;
  role: string;
  frame_bytes: number;
  iat_ms: number;
  flags: string;
  anomaly_score: number;
  verdict: string;
}

export interface TunnelAttackRunModel {
  id: string;
  attack_type: TunnelAttackKind;
  title: string;
  transport: TunnelTransportId;
  role: TunnelRole;
  status: "active" | "mitigated" | "stopped";
  execution_mode: "real" | "simulated";
  intensity: number;
  iat_mode: number;
  countermeasure: TunnelCountermeasureId;
  topology_id: string | null;
  target_node_id: string | null;
  target_node_name: string | null;
  country_code: string | null;
  started_at: string;
  stopped_at: string | null;
  metrics: Record<string, unknown>;
  wire_diagnostics: TunnelWireDiagnosticRow[];
}

export interface TunnelTimelineEntry {
  id: string;
  ts: string;
  kind: "tunnel_action" | "tunnel_attack" | "tunnel_defence";
  action: string;
  transport: TunnelTransportId;
  role: string;
  status: string;
  execution_mode: "real" | "simulated";
  summary: string;
}

export interface TunnelLabStateResponse {
  sessions: TunnelSessionModel[];
  comparison_matrix: TunnelComparisonRow[];
  attack_catalogue: Array<{ id: TunnelAttackKind; title: string; summary: string }>;
  active_attacks: TunnelAttackRunModel[];
  recent_attacks: TunnelAttackRunModel[];
  timeline: TunnelTimelineEntry[];
  wire_diagnostics: TunnelWireDiagnosticRow[];
  as_of_seq: number;
}

export interface TunnelActionRequest {
  transport: TunnelTransportId;
  action: TunnelActionKind;
  role?: TunnelRole | null;
  target_node_id?: string | null;
  target_node_name?: string | null;
  country_code?: string | null;
  iat_mode?: number | null;
  padding_mode?: "default" | "reduced" | "disabled" | null;
  front_domain?: string | null;
  secret_path?: string | null;
  stun_server?: string | null;
  extra_delay_ms?: number | null;
  bandwidth_kbit?: number | null;
  countermeasure?: TunnelCountermeasureId | null;
  topology_id?: string | null;
}

export interface TunnelAttackRequest {
  attack_type: TunnelAttackKind;
  transport: TunnelTransportId;
  role?: TunnelRole;
  intensity?: number;
  iat_mode?: number | null;
  countermeasure?: TunnelCountermeasureId;
  topology_id?: string | null;
  target_node_id?: string | null;
  target_node_name?: string | null;
  country_code?: string | null;
}

export interface TunnelActionResponse {
  session: TunnelSessionModel;
  measurements_recorded: number;
  state: TunnelLabStateResponse;
  as_of_seq: number;
}

export interface TunnelAttackResponse {
  attack: TunnelAttackRunModel;
  session: TunnelSessionModel;
  measurements_recorded: number;
  state: TunnelLabStateResponse;
  as_of_seq: number;
}

export type WsServerMessage =
  | { op: "event"; event: EventEnvelope }
  | { op: "metrics"; series: MetricWireSeries[] }
  | { op: "snapshot_required"; reason: string; as_of_seq?: number }
  | { op: "subscribed"; topics: string[]; as_of_seq: number }
  | { op: "pong"; server_time: string }
  | { op: "error"; detail: string };
