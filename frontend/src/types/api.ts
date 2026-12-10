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

export type AuthStatusResponse = Schema["AuthStatusResponse"];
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
export type LinkConditions = Schema["LinkConditions"];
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

export type SectionId =
  | "overview"
  | "network-architect"
  | "globe-mode"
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

export type WsServerMessage =
  | { op: "event"; event: EventEnvelope }
  | { op: "metrics"; series: MetricWireSeries[] }
  | { op: "snapshot_required"; reason: string; as_of_seq?: number }
  | { op: "subscribed"; topics: string[]; as_of_seq: number }
  | { op: "pong"; server_time: string }
  | { op: "error"; detail: string };
