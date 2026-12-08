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
