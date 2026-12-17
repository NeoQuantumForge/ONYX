import type {
  AdversaryObservationsResponse,
  AdversaryProfileDeleteResponse,
  AdversaryProfileDetailResponse,
  AdversaryProfileListResponse,
  AdversaryProfileModel,
  AttackCatalogueResponse,
  AttackListResponse,
  AttackRecordResponse,
  AttackStartRequest,
  AttackWatchdogStatusResponse,
  AuthStatusResponse,
  BridgeLineValidationReport,
  CapabilityReport,
  CaptureDeleteResponse,
  CaptureFlowsResponse,
  CaptureListResponse,
  CapturePacketsResponse,
  CaptureRecordResponse,
  CaptureStartRequest,
  CaptureSummaryResponse,
  CaptureTimelineResponse,
  CaptureValidateFilterResponse,
  CircuitDetailResponse,
  CircuitListResponse,
  ConfigAuditRequest,
  ConfigAuditResponse,
  ConsensusResponse,
  DefenceActivateRequest,
  DefenceCatalogueResponse,
  DefenceComparisonListResponse,
  DefenceComparisonRequest,
  DefenceComparisonResponse,
  DefenceListResponse,
  DefenceRecordResponse,
  DeploymentDetailResponse,
  DeploymentListResponse,
  DeploymentNodesListResponse,
  DiagnosticsSnapshot,
  DirectedCircuitCreateRequest,
  EmulationLinkClearResponse,
  EmulationLinkConditionRequest,
  EmulationLinkConditionResponse,
  EmulationNodeFailRequest,
  EmulationNodeFailResponse,
  EmulationNodeRecoverResponse,
  EmulationPartitionHealResponse,
  EmulationPartitionRequest,
  EmulationPartitionResponse,
  EmulationStateResponse,
  EnvironmentSnapshot,
  EventsListResponse,
  FailureImpactReportResponse,
  GeoActionResponse,
  ProtocolApplyRequest,
  ProtocolApplyResponse,
  TunnelActionRequest,
  TunnelActionResponse,
  TunnelAttackRequest,
  TunnelAttackResponse,
  TunnelCountermeasureId,
  TunnelLabStateResponse,
  ShowcaseScenarioListResponse,
  ShowcaseScenarioRunResponse,
  GeoAsymmetricRaptorRequest,
  GeoBgpClearRequest,
  GeoBgpHijackRequest,
  GeoBuildTopologyRequest,
  GeoCableToggleRequest,
  GeoCensorshipBypassRequest,
  GeoCensorshipRequest,
  GeoCommandClearRequest,
  GeoCommandRequest,
  GeoConfluxEnableRequest,
  GeoCountriesListResponse,
  GeoNodeTransportRequest,
  GeoOnionFloodRequest,
  GeoOnionPowDefenseRequest,
  GeoCircuitPaddingRequest,
  GeoResearchBundleExportRequest,
  GeoLiveWorldToggleRequest,
  GeoAgencyProfileRequest,
  GeoAgencyOperationRequest,
  GeoPinNodeCountryRequest,
  GeoRpkiToggleRequest,
  GeoSatelliteToggleRequest,
  GeoStateResponse,
  HealthResponse,
  InterfaceCountersResponse,
  LabdSelfTestResponse,
  LabdStatusResponse,
  LinkCreateRequest,
  LinkDeleteResponse,
  LinkMutationResponse,
  LinkUpdateRequest,
  LogoutResponse,
  MeasurementsListResponse,
  NodeCreateRequest,
  NodeDeleteResponse,
  NodeMutationResponse,
  NodeRestartResponse,
  NodeUpdateRequest,
  PanicResponse,
  PreflightResponse,
  ProfileUpdateResponse,
  RawCircuitStatusResponse,
  RelayHealthResponse,
  ResourceProfile,
  ResourceSnapshot,
  SocksProbeRequest,
  SocksProbeResponse,
  StreamListResponse,
  SybilModelResponse,
  SybilMonteCarloRequest,
  TokenExchangeResponse,
  TokenRotateResponse,
  TopologyCreateRequest,
  TopologyDeleteResponse,
  TopologyImportResponse,
  TopologyListResponse,
  TopologyResponse,
  TopologyRevisionDetailResponse,
  TopologyRevisionListResponse,
  TopologyUpdateRequest,
  TopologyValidationResponse,
  TorInstallationResponse,
  TorNewnymResponse,
  TorNodeStatusResponse,
  TorNodeTorrcResponse,
  TorOptionAllowlistResponse,
  TorOptionsValidationReport,
  TorrcAuditReport,
  TrafficGeneratorCreateRequest,
  TrafficGeneratorCreateResponse,
  TrafficGeneratorListResponse,
  TrafficGeneratorStopResponse,
  TrafficProbeRequest,
  TrafficProbeResponse,
  TransportCatalogueResponse,
  TunnelObservatoryResponse,
  VisibilityCheckRequest,
  VisibilityCheckResponse,
  WebTunnelPlanRequest,
  WebTunnelPlanResponse,
  AnalysisDatasetsResponse,
  AnalysisJobCreateRequest,
  AnalysisJobListResponse,
  AnalysisJobResponse,
  AnalysisReproduceResponse,
  AnalysisResultListResponse,
  AnalysisResultResponse,
  CatalogueScenarioListResponse,
  CatalogueScenarioResponse,
  ExperimentCreateRequest,
  ExperimentDuplicateRequest,
  ExperimentFromTemplateRequest,
  ExperimentImportRequest,
  ExperimentListResponse,
  ExperimentResponse,
  ExperimentUpdateRequest,
  ExperimentValidationResponse,
  ExperimentVersionListResponse,
  ExperimentVersionResponse,
  ReportCreateRequest,
  ReportListResponse,
  ReportResponse,
  RunBatchStartResponse,
  RunComparisonCreateRequest,
  RunComparisonListResponse,
  RunComparisonResponse,
  RunEventsResponse,
  RunListResponse,
  RunMeasurementsResponse,
  RunPlaybackResponse,
  RunRerunRequest,
  RunResponse,
  RunStartRequest,
} from "../types/api";

const API_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? "/api/v1";

let csrfTokenCache: string | null = null;

export function setCsrfToken(token: string | null | undefined): void {
  csrfTokenCache = token ?? null;
}

export function getCsrfToken(): string | null {
  return csrfTokenCache;
}

export class ApiError extends Error {
  readonly status: number;
  readonly code: string | null;
  readonly extra: Record<string, unknown>;

  constructor(
    message: string,
    status: number,
    code: string | null = null,
    extra: Record<string, unknown> = {}
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.extra = extra;
  }
}

async function parseErrorResponse(response: Response): Promise<ApiError> {
  let detail = `${response.status} ${response.statusText}`;
  let code: string | null = null;
  let extra: Record<string, unknown> = {};
  try {
    const errBody = (await response.json()) as Record<string, unknown>;
    if (typeof errBody.detail === "string") {
      detail = errBody.detail;
    } else if (typeof errBody.title === "string") {
      detail = errBody.title;
    }
    if (typeof errBody.code === "string") {
      code = errBody.code;
    }
    extra = errBody;
  } catch {
    // preserve HTTP status text when error body is non-JSON
  }
  return new ApiError(detail, response.status, code, extra);
}

async function requestJson<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const method = (init.method ?? "GET").toUpperCase();
  if (method !== "GET" && method !== "HEAD" && csrfTokenCache) {
    headers.set("X-ONYX-CSRF", csrfTokenCache);
  }

  const response = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers,
    credentials: "include",
  });

  if (!response.ok) {
    throw await parseErrorResponse(response);
  }
  return (await response.json()) as T;
}

export interface TopologyExportResult {
  content: string;
  sha256: string | null;
  format: "json" | "yaml";
  filename: string;
}

export const onyxApi = {
  getAuthStatus: async (): Promise<AuthStatusResponse> => {
    const status = await requestJson<AuthStatusResponse>("/auth/status");
    setCsrfToken(status.csrf_token);
    return status;
  },
  exchangeToken: async (token: string): Promise<AuthStatusResponse> => {
    const res = await requestJson<TokenExchangeResponse>("/auth/exchange", {
      method: "POST",
      body: JSON.stringify({ token: token.trim() }),
    });
    setCsrfToken(res.csrf_token);
    return onyxApi.getAuthStatus();
  },
  rotateBootstrapToken: async (): Promise<TokenRotateResponse> => {
    const res = await requestJson<TokenRotateResponse>("/auth/rotate", {
      method: "POST",
    });
    setCsrfToken(res.csrf_token);
    return res;
  },
  logout: async (): Promise<LogoutResponse> => {
    const res = await requestJson<LogoutResponse>("/auth/logout", { method: "POST" });
    setCsrfToken(null);
    return res;
  },
  getHealth: () => requestJson<HealthResponse>("/system/health"),
  getCapabilities: () => requestJson<CapabilityReport>("/system/capabilities"),
  getResources: () => requestJson<ResourceSnapshot>("/system/resources"),
  getEnvironment: () => requestJson<EnvironmentSnapshot>("/system/environment"),
  getDiagnostics: () => requestJson<DiagnosticsSnapshot>("/system/diagnostics"),
  updateProfile: (profile: ResourceProfile) =>
    requestJson<ProfileUpdateResponse>("/system/profile", {
      method: "PUT",
      body: JSON.stringify({ profile }),
    }),
  triggerPanic: (reason = "UI operator emergency stop") =>
    requestJson<PanicResponse>("/system/panic", {
      method: "POST",
      body: JSON.stringify({ reason }),
    }),
  getEvents: (params?: {
    since_seq?: number;
    category?: string;
    severity?: string;
    mode?: string;
    experiment_id?: string;
    limit?: number;
  }) => {
    const qs = new URLSearchParams();
    if (params?.since_seq !== undefined) qs.set("since_seq", String(params.since_seq));
    if (params?.category) qs.set("category", params.category);
    if (params?.severity) qs.set("severity", params.severity);
    if (params?.mode) qs.set("mode", params.mode);
    if (params?.experiment_id) qs.set("experiment_id", params.experiment_id);
    if (params?.limit) qs.set("limit", String(params.limit));
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return requestJson<EventsListResponse>(`/events${suffix}`);
  },

  // --- Phase 4: Topologies / Network Architect ---
  listTopologies: (includeVerification = false) =>
    requestJson<TopologyListResponse>(
      includeVerification ? "/topologies?include_verification=true" : "/topologies"
    ),
  getTopology: (topologyId: string) => requestJson<TopologyResponse>(`/topologies/${topologyId}`),
  createTopology: (body: TopologyCreateRequest) =>
    requestJson<TopologyResponse>("/topologies", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  updateTopology: (topologyId: string, version: number, body: TopologyUpdateRequest) =>
    requestJson<TopologyResponse>(`/topologies/${topologyId}`, {
      method: "PATCH",
      headers: { "If-Match": String(version) },
      body: JSON.stringify(body),
    }),
  deleteTopology: (topologyId: string, version: number) =>
    requestJson<TopologyDeleteResponse>(`/topologies/${topologyId}`, {
      method: "DELETE",
      headers: { "If-Match": String(version) },
    }),
  createNode: (topologyId: string, version: number, body: NodeCreateRequest) =>
    requestJson<NodeMutationResponse>(`/topologies/${topologyId}/nodes`, {
      method: "POST",
      headers: { "If-Match": String(version) },
      body: JSON.stringify(body),
    }),
  updateNode: (topologyId: string, nodeId: string, version: number, body: NodeUpdateRequest) =>
    requestJson<NodeMutationResponse>(`/topologies/${topologyId}/nodes/${nodeId}`, {
      method: "PATCH",
      headers: { "If-Match": String(version) },
      body: JSON.stringify(body),
    }),
  deleteNode: (topologyId: string, nodeId: string, version: number) =>
    requestJson<NodeDeleteResponse>(`/topologies/${topologyId}/nodes/${nodeId}`, {
      method: "DELETE",
      headers: { "If-Match": String(version) },
    }),
  createLink: (topologyId: string, version: number, body: LinkCreateRequest) =>
    requestJson<LinkMutationResponse>(`/topologies/${topologyId}/links`, {
      method: "POST",
      headers: { "If-Match": String(version) },
      body: JSON.stringify(body),
    }),
  updateLink: (topologyId: string, linkId: string, version: number, body: LinkUpdateRequest) =>
    requestJson<LinkMutationResponse>(`/topologies/${topologyId}/links/${linkId}`, {
      method: "PATCH",
      headers: { "If-Match": String(version) },
      body: JSON.stringify(body),
    }),
  deleteLink: (topologyId: string, linkId: string, version: number) =>
    requestJson<LinkDeleteResponse>(`/topologies/${topologyId}/links/${linkId}`, {
      method: "DELETE",
      headers: { "If-Match": String(version) },
    }),
  validateTopology: (topologyId: string) =>
    requestJson<TopologyValidationResponse>(`/topologies/${topologyId}/validate`, {
      method: "POST",
    }),
  saveTopologyRevision: (topologyId: string, version: number, label?: string) =>
    requestJson<TopologyRevisionDetailResponse>(`/topologies/${topologyId}/revisions`, {
      method: "POST",
      headers: { "If-Match": String(version) },
      body: JSON.stringify({ label: label ?? null }),
    }),
  listTopologyRevisions: (topologyId: string) =>
    requestJson<TopologyRevisionListResponse>(`/topologies/${topologyId}/revisions`),
  getTopologyRevision: (topologyId: string, revision: number) =>
    requestJson<TopologyRevisionDetailResponse>(`/topologies/${topologyId}/revisions/${revision}`),
  duplicateTopology: (topologyId: string, name?: string) =>
    requestJson<TopologyResponse>(`/topologies/${topologyId}/duplicate`, {
      method: "POST",
      body: JSON.stringify({ name: name ?? null }),
    }),
  exportTopology: async (
    topologyId: string,
    format: "json" | "yaml"
  ): Promise<TopologyExportResult> => {
    const response = await fetch(`${API_BASE}/topologies/${topologyId}/export?format=${format}`, {
      credentials: "include",
    });
    if (!response.ok) {
      throw await parseErrorResponse(response);
    }
    const content = await response.text();
    const sha256 = response.headers.get("X-ONYX-Document-SHA256");
    const disposition = response.headers.get("Content-Disposition") ?? "";
    const match = /filename="([^"]+)"/.exec(disposition);
    const filename = match?.[1] ?? `${topologyId}.${format}`;
    return { content, sha256, format, filename };
  },
  importTopology: (format: "json" | "yaml", content: string, name?: string) =>
    requestJson<TopologyImportResponse>("/topologies/import", {
      method: "POST",
      body: JSON.stringify({ format, content, name: name ?? null }),
    }),

  // --- Phase 6: Deployments, Tor Infrastructure, Circuit Explorer, Protocol Lab & Tunnels ---
  listDeployments: () => requestJson<DeploymentListResponse>("/deployments"),
  createDeployment: (topologyId: string, revision?: number | null) =>
    requestJson<DeploymentDetailResponse>("/deployments", {
      method: "POST",
      body: JSON.stringify({ topology_id: topologyId, revision: revision ?? null }),
    }),
  getDeployment: (deploymentId: string) =>
    requestJson<DeploymentDetailResponse>(`/deployments/${deploymentId}`),
  stopDeployment: (deploymentId: string) =>
    requestJson<DeploymentDetailResponse>(`/deployments/${deploymentId}/stop`, {
      method: "POST",
    }),
  listDeploymentNodes: (deploymentId: string) =>
    requestJson<DeploymentNodesListResponse>(`/deployments/${deploymentId}/nodes`),
  restartDeploymentNode: (deploymentId: string, nodeId: string) =>
    requestJson<NodeRestartResponse>(`/deployments/${deploymentId}/nodes/${nodeId}/restart`, {
      method: "POST",
    }),

  getTorInstallation: () => requestJson<TorInstallationResponse>("/tor/installation"),
  createLoopbackPreset: (presetId: "lab-min" | "lab-small" | "lab-min-ns" | "lab-small-ns") =>
    requestJson<TopologyResponse>(`/tor/presets/${presetId}`, { method: "POST" }),
  getTorNodeStatus: (nodeId: string, deploymentId?: string) => {
    const qs = deploymentId ? `?deployment_id=${encodeURIComponent(deploymentId)}` : "";
    return requestJson<TorNodeStatusResponse>(`/tor/nodes/${nodeId}/status${qs}`);
  },
  getTorNodeTorrc: (nodeId: string, deploymentId?: string) => {
    const qs = deploymentId ? `?deployment_id=${encodeURIComponent(deploymentId)}` : "";
    return requestJson<TorNodeTorrcResponse>(`/tor/nodes/${nodeId}/torrc${qs}`);
  },
  getRawCircuitStatus: (nodeId: string, deploymentId?: string) => {
    const qs = deploymentId ? `?deployment_id=${encodeURIComponent(deploymentId)}` : "";
    return requestJson<RawCircuitStatusResponse>(`/tor/nodes/${nodeId}/raw-circuit-status${qs}`);
  },
  sendTorNewnym: (nodeId: string, deploymentId?: string) => {
    const qs = deploymentId ? `?deployment_id=${encodeURIComponent(deploymentId)}` : "";
    return requestJson<TorNewnymResponse>(`/tor/nodes/${nodeId}/newnym${qs}`, {
      method: "POST",
    });
  },
  listTorCircuits: (params?: {
    deployment_id?: string;
    status?: string;
    controller_node_id?: string;
    purpose?: string;
    relay_node_id?: string;
    path_selection?: string;
  }) => {
    const qs = new URLSearchParams();
    if (params?.deployment_id) qs.set("deployment_id", params.deployment_id);
    if (params?.status) qs.set("status", params.status);
    if (params?.controller_node_id) qs.set("controller_node_id", params.controller_node_id);
    if (params?.purpose) qs.set("purpose", params.purpose);
    if (params?.relay_node_id) qs.set("relay_node_id", params.relay_node_id);
    if (params?.path_selection) qs.set("path_selection", params.path_selection);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return requestJson<CircuitListResponse>(`/tor/circuits${suffix}`);
  },
  getTorCircuit: (circuitId: string) =>
    requestJson<CircuitDetailResponse>(`/tor/circuits/${circuitId}`),
  createDirectedCircuit: (body: DirectedCircuitCreateRequest) =>
    requestJson<CircuitDetailResponse>("/tor/circuits", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  listTorStreams: (params?: { deployment_id?: string; circuit_id?: string; status?: string }) => {
    const qs = new URLSearchParams();
    if (params?.deployment_id) qs.set("deployment_id", params.deployment_id);
    if (params?.circuit_id) qs.set("circuit_id", params.circuit_id);
    if (params?.status) qs.set("status", params.status);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return requestJson<StreamListResponse>(`/tor/streams${suffix}`);
  },
  getTorConsensus: (deploymentId?: string) => {
    const qs = deploymentId ? `?deployment_id=${encodeURIComponent(deploymentId)}` : "";
    return requestJson<ConsensusResponse>(`/tor/consensus${qs}`);
  },
  runSocksProbe: (body: SocksProbeRequest) =>
    requestJson<SocksProbeResponse>("/tor/probes/socks", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  getTunnelObservatory: (deploymentId?: string) => {
    const qs = deploymentId ? `?deployment_id=${encodeURIComponent(deploymentId)}` : "";
    return requestJson<TunnelObservatoryResponse>(`/tor/tunnels${qs}`);
  },

  listTransports: () => requestJson<TransportCatalogueResponse>("/protocols/transports"),
  listTorOptions: () => requestJson<TorOptionAllowlistResponse>("/protocols/options"),
  validateTorOptions: (options: Record<string, string>) =>
    requestJson<TorOptionsValidationReport>("/protocols/validate-options", {
      method: "POST",
      body: JSON.stringify({ options }),
    }),
  validateBridgeLine: (bridgeLine: string, labCidr?: string) =>
    requestJson<BridgeLineValidationReport>("/protocols/validate-bridge-line", {
      method: "POST",
      body: JSON.stringify({ bridge_line: bridgeLine, lab_cidr: labCidr ?? null }),
    }),
  auditTorrc: (torrc: string, labCidr?: string) =>
    requestJson<TorrcAuditReport>("/protocols/audit-torrc", {
      method: "POST",
      body: JSON.stringify({ torrc, lab_cidr: labCidr ?? null }),
    }),
  planWebTunnelOffline: (body: WebTunnelPlanRequest) =>
    requestJson<WebTunnelPlanResponse>("/protocols/webtunnel/plan", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  // --- Phase 7: Preflight, labd, Emulation, Traffic Probes, Generators & Measurements ---
  getLabdStatus: () => requestJson<LabdStatusResponse>("/system/labd"),
  runLabdSelfTest: () =>
    requestJson<LabdSelfTestResponse>("/system/labd/self-test", { method: "POST" }),
  runDeploymentPreflight: (topologyId: string, revision?: number | null, runSelfTest = true) =>
    requestJson<PreflightResponse>("/deployments/preflight", {
      method: "POST",
      body: JSON.stringify({
        topology_id: topologyId,
        revision: revision ?? null,
        run_self_test: runSelfTest,
      }),
    }),

  getEmulationState: (deploymentId?: string) => {
    const qs = deploymentId ? `?deployment_id=${encodeURIComponent(deploymentId)}` : "";
    return requestJson<EmulationStateResponse>(`/emulation/state${qs}`);
  },
  applyLinkConditions: (linkId: string, body: EmulationLinkConditionRequest) =>
    requestJson<EmulationLinkConditionResponse>(`/emulation/links/${linkId}/conditions`, {
      method: "PUT",
      body: JSON.stringify(body),
    }),
  clearLinkConditions: (linkId: string, deploymentId?: string) => {
    const qs = deploymentId ? `?deployment_id=${encodeURIComponent(deploymentId)}` : "";
    return requestJson<EmulationLinkClearResponse>(`/emulation/links/${linkId}/conditions${qs}`, {
      method: "DELETE",
    });
  },
  createPartition: (body: EmulationPartitionRequest) =>
    requestJson<EmulationPartitionResponse>("/emulation/partitions", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  healPartition: (partitionId: string, deploymentId?: string) => {
    const qs = deploymentId ? `?deployment_id=${encodeURIComponent(deploymentId)}` : "";
    return requestJson<EmulationPartitionHealResponse>(`/emulation/partitions/${partitionId}${qs}`, {
      method: "DELETE",
    });
  },
  failNode: (nodeId: string, body: EmulationNodeFailRequest) =>
    requestJson<EmulationNodeFailResponse>(`/emulation/nodes/${nodeId}/fail`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  recoverNode: (nodeId: string, deploymentId?: string) =>
    requestJson<EmulationNodeRecoverResponse>(`/emulation/nodes/${nodeId}/recover`, {
      method: "POST",
      body: JSON.stringify({ deployment_id: deploymentId ?? null }),
    }),

  runTrafficProbe: (body: TrafficProbeRequest) =>
    requestJson<TrafficProbeResponse>("/traffic/probes", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  startTrafficGenerator: (body: TrafficGeneratorCreateRequest) =>
    requestJson<TrafficGeneratorCreateResponse>("/traffic/generators", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  listTrafficGenerators: () => requestJson<TrafficGeneratorListResponse>("/traffic/generators"),
  stopTrafficGenerator: (generatorId: string) =>
    requestJson<TrafficGeneratorStopResponse>(`/traffic/generators/${generatorId}`, {
      method: "DELETE",
    }),
  listMeasurements: (params?: { deployment_id?: string; metric?: string; limit?: number }) => {
    const qs = new URLSearchParams();
    if (params?.deployment_id) qs.set("deployment_id", params.deployment_id);
    if (params?.metric) qs.set("metric", params.metric);
    if (params?.limit) qs.set("limit", String(params.limit));
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return requestJson<MeasurementsListResponse>(`/traffic/measurements${suffix}`);
  },
  getInterfaceCounters: (deploymentId?: string) => {
    const qs = deploymentId ? `?deployment_id=${encodeURIComponent(deploymentId)}` : "";
    return requestJson<InterfaceCountersResponse>(`/traffic/interface-counters${qs}`);
  },

  // --- Phase 8: Packet Intelligence ---
  validateCaptureBpf: (bpfFilter: string) =>
    requestJson<CaptureValidateFilterResponse>("/captures/validate-filter", {
      method: "POST",
      body: JSON.stringify({ bpf_filter: bpfFilter }),
    }),
  startCapture: (body: CaptureStartRequest) =>
    requestJson<CaptureRecordResponse>("/captures", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  stopCapture: (captureId: string) =>
    requestJson<CaptureRecordResponse>(`/captures/${captureId}/stop`, {
      method: "POST",
    }),
  deleteCapture: (captureId: string) =>
    requestJson<CaptureDeleteResponse>(`/captures/${captureId}`, {
      method: "DELETE",
    }),
  listCaptures: (params?: {
    deployment_id?: string;
    run_id?: string;
    node_id?: string;
    source?: "live" | "imported";
    status?: string;
    limit?: number;
  }) => {
    const qs = new URLSearchParams();
    if (params?.deployment_id) qs.set("deployment_id", params.deployment_id);
    if (params?.run_id) qs.set("run_id", params.run_id);
    if (params?.node_id) qs.set("node_id", params.node_id);
    if (params?.source) qs.set("source", params.source);
    if (params?.status) qs.set("status", params.status);
    if (params?.limit) qs.set("limit", String(params.limit));
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return requestJson<CaptureListResponse>(`/captures${suffix}`);
  },
  getCapture: (captureId: string) =>
    requestJson<CaptureRecordResponse>(`/captures/${captureId}`),
  importCapture: async (file: File): Promise<CaptureRecordResponse> => {
    const form = new FormData();
    form.append("file", file, file.name);
    const headers = new Headers();
    if (csrfTokenCache) {
      headers.set("X-ONYX-CSRF", csrfTokenCache);
    }
    const response = await fetch(`${API_BASE}/captures/import`, {
      method: "POST",
      headers,
      body: form,
      credentials: "include",
    });
    if (!response.ok) {
      throw await parseErrorResponse(response);
    }
    return (await response.json()) as CaptureRecordResponse;
  },
  getCaptureSummary: (captureId: string, burstGapMs?: number) => {
    const qs =
      burstGapMs !== undefined ? `?burst_gap_ms=${encodeURIComponent(String(burstGapMs))}` : "";
    return requestJson<CaptureSummaryResponse>(`/captures/${captureId}/summary${qs}`);
  },
  getCaptureFlows: (captureId: string) =>
    requestJson<CaptureFlowsResponse>(`/captures/${captureId}/flows`),
  getCapturePackets: (
    captureId: string,
    params?: { offset?: number; limit?: number; filter?: string }
  ) => {
    const qs = new URLSearchParams();
    if (params?.offset !== undefined) qs.set("offset", String(params.offset));
    if (params?.limit !== undefined) qs.set("limit", String(params.limit));
    if (params?.filter) qs.set("filter", params.filter);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return requestJson<CapturePacketsResponse>(`/captures/${captureId}/packets${suffix}`);
  },
  getCaptureTimeline: (captureId: string) =>
    requestJson<CaptureTimelineResponse>(`/captures/${captureId}/timeline`),
  getCaptureDownloadUrl: (captureId: string, format: "pcap" | "pcapng") =>
    `${API_BASE}/captures/${encodeURIComponent(captureId)}/download?format=${format}`,

  // Phase 9: Adversary Model Engine & Attack Laboratory
  listAdversaryProfiles: () =>
    requestJson<AdversaryProfileListResponse>("/adversary-profiles"),
  getAdversaryProfile: (profileId: string) =>
    requestJson<AdversaryProfileDetailResponse>(
      `/adversary-profiles/${encodeURIComponent(profileId)}`
    ),
  createAdversaryProfile: (payload: AdversaryProfileModel) =>
    requestJson<AdversaryProfileDetailResponse>("/adversary-profiles", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateAdversaryProfile: (profileId: string, payload: AdversaryProfileModel) =>
    requestJson<AdversaryProfileDetailResponse>(
      `/adversary-profiles/${encodeURIComponent(profileId)}`,
      {
        method: "PATCH",
        body: JSON.stringify(payload),
      }
    ),
  deleteAdversaryProfile: (profileId: string) =>
    requestJson<AdversaryProfileDeleteResponse>(
      `/adversary-profiles/${encodeURIComponent(profileId)}`,
      {
        method: "DELETE",
      }
    ),
  checkAdversaryVisibility: (profileId: string, payload: VisibilityCheckRequest) =>
    requestJson<VisibilityCheckResponse>(
      `/adversary-profiles/${encodeURIComponent(profileId)}/visibility-check`,
      {
        method: "POST",
        body: JSON.stringify(payload),
      }
    ),
  getAdversaryObservations: (
    profileId: string,
    params?: { deployment_id?: string; limit?: number }
  ) => {
    const qs = new URLSearchParams();
    if (params?.deployment_id) qs.set("deployment_id", params.deployment_id);
    if (params?.limit) qs.set("limit", String(params.limit));
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return requestJson<AdversaryObservationsResponse>(
      `/adversary-profiles/${encodeURIComponent(profileId)}/observations${suffix}`
    );
  },
  getAttackCatalogue: () => requestJson<AttackCatalogueResponse>("/attacks/catalogue"),
  getAttackWatchdogStatus: () => requestJson<AttackWatchdogStatusResponse>("/attacks/watchdog"),
  listAttacks: (params?: {
    deployment_id?: string;
    scenario_id?: string;
    status?: string;
    limit?: number;
  }) => {
    const qs = new URLSearchParams();
    if (params?.deployment_id) qs.set("deployment_id", params.deployment_id);
    if (params?.scenario_id) qs.set("scenario_id", params.scenario_id);
    if (params?.status) qs.set("status", params.status);
    if (params?.limit) qs.set("limit", String(params.limit));
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return requestJson<AttackListResponse>(`/attacks${suffix}`);
  },
  startAttack: (payload: AttackStartRequest) =>
    requestJson<AttackRecordResponse>("/attacks", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getAttack: (attackId: string) =>
    requestJson<AttackRecordResponse>(`/attacks/${encodeURIComponent(attackId)}`),
  stopAttack: (attackId: string, reason = "operator_stopped") =>
    requestJson<AttackRecordResponse>(`/attacks/${encodeURIComponent(attackId)}/stop`, {
      method: "POST",
      body: JSON.stringify({ reason }),
    }),
  runSybilModel: (payload: SybilMonteCarloRequest) =>
    requestJson<SybilModelResponse>("/models/sybil", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  // Phase 10: Defence Laboratory, Config Audit/Drift, Relay Health & S29 Comparisons
  getDefenceCatalogue: () => requestJson<DefenceCatalogueResponse>("/defences/catalogue"),
  listDefences: (params?: {
    deployment_id?: string;
    kind?: string;
    status?: string;
    limit?: number;
  }) => {
    const qs = new URLSearchParams();
    if (params?.deployment_id) qs.set("deployment_id", params.deployment_id);
    if (params?.kind) qs.set("kind", params.kind);
    if (params?.status) qs.set("status", params.status);
    if (params?.limit) qs.set("limit", String(params.limit));
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return requestJson<DefenceListResponse>(`/defences${suffix}`);
  },
  activateDefence: (payload: DefenceActivateRequest) =>
    requestJson<DefenceRecordResponse>("/defences", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getDefence: (defenceId: string) =>
    requestJson<DefenceRecordResponse>(`/defences/${encodeURIComponent(defenceId)}`),
  deactivateDefence: (defenceId: string, reason = "operator_deactivated") =>
    requestJson<DefenceRecordResponse>(
      `/defences/${encodeURIComponent(defenceId)}/deactivate`,
      {
        method: "POST",
        body: JSON.stringify({ reason }),
      }
    ),
  runConfigAudit: (payload?: ConfigAuditRequest) =>
    requestJson<ConfigAuditResponse>("/defences/config-audit", {
      method: "POST",
      body: JSON.stringify(payload ?? {}),
    }),
  getRelayHealth: (deploymentId?: string) => {
    const qs = deploymentId ? `?deployment_id=${encodeURIComponent(deploymentId)}` : "";
    return requestJson<RelayHealthResponse>(`/defences/health${qs}`);
  },
  listDefenceComparisons: (params?: {
    deployment_id?: string;
    template_kind?: string;
    limit?: number;
  }) => {
    const qs = new URLSearchParams();
    if (params?.deployment_id) qs.set("deployment_id", params.deployment_id);
    if (params?.template_kind) qs.set("template_kind", params.template_kind);
    if (params?.limit) qs.set("limit", String(params.limit));
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return requestJson<DefenceComparisonListResponse>(`/defences/comparisons${suffix}`);
  },
  runDefenceComparison: (payload: DefenceComparisonRequest) =>
    requestJson<DefenceComparisonResponse>("/defences/comparisons", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getDefenceComparison: (comparisonId: string) =>
    requestJson<DefenceComparisonResponse>(
      `/defences/comparisons/${encodeURIComponent(comparisonId)}`
    ),

  // Phase 11: Research Engine & Traffic Research
  listResearchDatasets: () => requestJson<AnalysisDatasetsResponse>("/analysis/datasets"),
  submitAnalysisJob: (payload: AnalysisJobCreateRequest, wait = false) =>
    requestJson<AnalysisJobResponse>(`/analysis/jobs${wait ? "?wait=true" : ""}`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  listAnalysisJobs: (params?: { kind?: string; status?: string; limit?: number }) => {
    const qs = new URLSearchParams();
    if (params?.kind) qs.set("kind", params.kind);
    if (params?.status) qs.set("status", params.status);
    if (params?.limit) qs.set("limit", String(params.limit));
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return requestJson<AnalysisJobListResponse>(`/analysis/jobs${suffix}`);
  },
  getAnalysisJob: (jobId: string) =>
    requestJson<AnalysisJobResponse>(`/analysis/jobs/${encodeURIComponent(jobId)}`),
  listAnalysisResults: (params?: { kind?: string; limit?: number }) => {
    const qs = new URLSearchParams();
    if (params?.kind) qs.set("kind", params.kind);
    if (params?.limit) qs.set("limit", String(params.limit));
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return requestJson<AnalysisResultListResponse>(`/analysis/results${suffix}`);
  },
  getAnalysisResult: (resultId: string) =>
    requestJson<AnalysisResultResponse>(`/analysis/results/${encodeURIComponent(resultId)}`),
  reproduceAnalysisResult: (resultId: string) =>
    requestJson<AnalysisReproduceResponse>(
      `/analysis/results/${encodeURIComponent(resultId)}/reproduce`,
      { method: "POST", body: JSON.stringify({}) }
    ),

  // Phase 12: Experiment Management, Catalogue S01-S30, Runs, Playback, Comparisons & Reports
  listCatalogueScenarios: (category?: string) => {
    const qs = category ? `?category=${encodeURIComponent(category)}` : "";
    return requestJson<CatalogueScenarioListResponse>(`/catalogue/scenarios${qs}`);
  },
  getCatalogueScenario: (scenarioRef: string) =>
    requestJson<CatalogueScenarioResponse>(
      `/catalogue/scenarios/${encodeURIComponent(scenarioRef)}`
    ),
  listExperiments: (params?: { status?: string; catalogue_ref?: string; limit?: number }) => {
    const qs = new URLSearchParams();
    if (params?.status) qs.set("status", params.status);
    if (params?.catalogue_ref) qs.set("catalogue_ref", params.catalogue_ref);
    if (params?.limit) qs.set("limit", String(params.limit));
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return requestJson<ExperimentListResponse>(`/experiments${suffix}`);
  },
  getExperiment: (experimentId: string) =>
    requestJson<ExperimentResponse>(`/experiments/${encodeURIComponent(experimentId)}`),
  createExperiment: (payload: ExperimentCreateRequest) =>
    requestJson<ExperimentResponse>("/experiments", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  createExperimentFromTemplate: (payload: ExperimentFromTemplateRequest) =>
    requestJson<ExperimentResponse>("/experiments/from-template", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  importExperiment: (payload: ExperimentImportRequest) =>
    requestJson<ExperimentResponse>("/experiments/import", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateExperiment: (
    experimentId: string,
    payload: ExperimentUpdateRequest,
    expectedVersion?: number
  ) =>
    requestJson<ExperimentResponse>(`/experiments/${encodeURIComponent(experimentId)}`, {
      method: "PUT",
      headers: expectedVersion !== undefined ? { "If-Match": `"${expectedVersion}"` } : undefined,
      body: JSON.stringify(payload),
    }),
  deleteExperiment: async (experimentId: string): Promise<void> => {
    await requestJson<unknown>(`/experiments/${encodeURIComponent(experimentId)}`, {
      method: "DELETE",
    });
  },
  duplicateExperiment: (experimentId: string, payload?: ExperimentDuplicateRequest) =>
    requestJson<ExperimentResponse>(
      `/experiments/${encodeURIComponent(experimentId)}/duplicate`,
      {
        method: "POST",
        body: JSON.stringify(payload ?? {}),
      }
    ),
  listExperimentVersions: (experimentId: string) =>
    requestJson<ExperimentVersionListResponse>(
      `/experiments/${encodeURIComponent(experimentId)}/versions`
    ),
  getExperimentVersion: (experimentId: string, version: number) =>
    requestJson<ExperimentVersionResponse>(
      `/experiments/${encodeURIComponent(experimentId)}/versions/${version}`
    ),
  getExperimentExportUrl: (experimentId: string, format: "yaml" | "json" = "yaml") =>
    `${API_BASE}/experiments/${encodeURIComponent(experimentId)}/export?format=${format}`,
  validateExperiment: (experimentId: string) =>
    requestJson<ExperimentValidationResponse>(
      `/experiments/${encodeURIComponent(experimentId)}/validate`,
      { method: "POST", body: JSON.stringify({}) }
    ),
  startExperimentRuns: (experimentId: string, payload?: RunStartRequest) =>
    requestJson<RunBatchStartResponse>(
      `/experiments/${encodeURIComponent(experimentId)}/runs`,
      {
        method: "POST",
        body: JSON.stringify(payload ?? {}),
      }
    ),
  listRuns: (params?: {
    experiment_id?: string;
    batch_id?: string;
    status?: string;
    limit?: number;
  }) => {
    const qs = new URLSearchParams();
    if (params?.experiment_id) qs.set("experiment_id", params.experiment_id);
    if (params?.batch_id) qs.set("batch_id", params.batch_id);
    if (params?.status) qs.set("status", params.status);
    if (params?.limit) qs.set("limit", String(params.limit));
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return requestJson<RunListResponse>(`/runs${suffix}`);
  },
  getRun: (runId: string) => requestJson<RunResponse>(`/runs/${encodeURIComponent(runId)}`),
  stopRun: (runId: string) =>
    requestJson<RunResponse>(`/runs/${encodeURIComponent(runId)}/stop`, {
      method: "POST",
      body: JSON.stringify({}),
    }),
  rerunRun: (runId: string, payload?: RunRerunRequest) =>
    requestJson<RunBatchStartResponse>(`/runs/${encodeURIComponent(runId)}/rerun`, {
      method: "POST",
      body: JSON.stringify(payload ?? {}),
    }),
  getRunMeasurements: (runId: string, metric?: string) => {
    const qs = metric ? `?metric=${encodeURIComponent(metric)}` : "";
    return requestJson<RunMeasurementsResponse>(
      `/runs/${encodeURIComponent(runId)}/measurements${qs}`
    );
  },
  getRunEvents: (runId: string) =>
    requestJson<RunEventsResponse>(`/runs/${encodeURIComponent(runId)}/events`),
  getRunPlayback: (runId: string) =>
    requestJson<RunPlaybackResponse>(`/runs/${encodeURIComponent(runId)}/playback`),
  listRunComparisons: (limit = 100) =>
    requestJson<RunComparisonListResponse>(`/comparisons?limit=${limit}`),
  createRunComparison: (payload: RunComparisonCreateRequest) =>
    requestJson<RunComparisonResponse>("/comparisons", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getRunComparison: (comparisonId: string) =>
    requestJson<RunComparisonResponse>(`/comparisons/${encodeURIComponent(comparisonId)}`),

  // Phase 12: Reports (PDF, CSV, JSON + PCAP/PCAPNG bundle)
  createReport: (payload: ReportCreateRequest, wait = false) =>
    requestJson<ReportResponse>(`/reports${wait ? "?wait=true" : ""}`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  listReports: (params?: { format?: string; status?: string; limit?: number }) => {
    const qs = new URLSearchParams();
    if (params?.format) qs.set("format", params.format);
    if (params?.status) qs.set("status", params.status);
    if (params?.limit) qs.set("limit", String(params.limit));
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return requestJson<ReportListResponse>(`/reports${suffix}`);
  },
  getReport: (reportId: string) =>
    requestJson<ReportResponse>(`/reports/${encodeURIComponent(reportId)}`),
  getReportDownloadUrl: (reportId: string) =>
    `${API_BASE}/reports/${encodeURIComponent(reportId)}/download`,
  getReportPcapBundleUrl: (reportId: string) =>
    `${API_BASE}/reports/${encodeURIComponent(reportId)}/pcap-bundle`,
  deleteReport: async (reportId: string): Promise<void> => {
    await requestJson<unknown>(`/reports/${encodeURIComponent(reportId)}`, {
      method: "DELETE",
    });
  },

  // Phase 14: Geo-Infrastructure, Subsea Cables, Satellites, Censorship, Conflux & Command Dock
  getGeoState: (topologyId?: string | null) => {
    const qs = topologyId ? `?topology_id=${encodeURIComponent(topologyId)}` : "";
    return requestJson<GeoStateResponse>(`/geo/state${qs}`);
  },
  listGeoCountries: () => requestJson<GeoCountriesListResponse>("/geo/countries"),
  buildMultiCountryTopology: (payload: GeoBuildTopologyRequest) =>
    requestJson<GeoActionResponse>("/geo/topologies/build", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  pinNodeCountry: (topologyId: string, nodeId: string, payload: GeoPinNodeCountryRequest) =>
    requestJson<GeoActionResponse>(
      `/geo/topologies/${encodeURIComponent(topologyId)}/nodes/${encodeURIComponent(nodeId)}/country`,
      {
        method: "PATCH",
        body: JSON.stringify(payload),
      }
    ),
  applyTopologyPhysics: (topologyId: string) =>
    requestJson<GeoActionResponse>(
      `/geo/topologies/${encodeURIComponent(topologyId)}/apply-physics`,
      {
        method: "POST",
        body: JSON.stringify({}),
      }
    ),
  toggleSubmarineCable: (cableId: string, payload?: GeoCableToggleRequest) =>
    requestJson<GeoActionResponse>(`/geo/cables/${encodeURIComponent(cableId)}/toggle`, {
      method: "POST",
      body: JSON.stringify(payload ?? {}),
    }),
  toggleSatellite: (satelliteId: string, payload?: GeoSatelliteToggleRequest) =>
    requestJson<GeoActionResponse>(`/geo/satellites/${encodeURIComponent(satelliteId)}/toggle`, {
      method: "POST",
      body: JSON.stringify(payload ?? {}),
    }),
  toggleSatelliteShell: (shell: "LEO" | "MEO" | "GEO", payload?: GeoSatelliteToggleRequest) =>
    requestJson<GeoActionResponse>(`/geo/satellites/shell/${encodeURIComponent(shell)}/toggle`, {
      method: "POST",
      body: JSON.stringify(payload ?? {}),
    }),
  setNodeTransport: (nodeId: string, payload: GeoNodeTransportRequest) =>
    requestJson<GeoActionResponse>(`/geo/nodes/${encodeURIComponent(nodeId)}/transport`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  setCountryCensorship: (countryCode: string, payload: GeoCensorshipRequest) =>
    requestJson<GeoActionResponse>(`/geo/censorship/${encodeURIComponent(countryCode)}`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  setCountryCensorshipBypass: (countryCode: string, payload: GeoCensorshipBypassRequest) =>
    requestJson<GeoActionResponse>(
      `/geo/censorship/${encodeURIComponent(countryCode)}/bypass`,
      {
        method: "POST",
        body: JSON.stringify(payload),
      }
    ),
  enableConflux: (payload?: GeoConfluxEnableRequest) =>
    requestJson<GeoActionResponse>("/geo/conflux/enable", {
      method: "POST",
      body: JSON.stringify(payload ?? {}),
    }),
  disableConflux: () =>
    requestJson<GeoActionResponse>("/geo/conflux/disable", {
      method: "POST",
      body: JSON.stringify({}),
    }),
  executeGlobeCommand: (payload: GeoCommandRequest) =>
    requestJson<GeoActionResponse>("/geo/command", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  clearGlobeCommand: (payload?: GeoCommandClearRequest) =>
    requestJson<GeoActionResponse>("/geo/command/clear", {
      method: "POST",
      body: JSON.stringify(payload ?? {}),
    }),
  // Phase 15: BGP Prefix Hijacking, Asymmetric RAPTOR & RPKI/Counter-RAPTOR
  triggerBgpHijack: (payload?: GeoBgpHijackRequest) =>
    requestJson<GeoActionResponse>("/geo/bgp/hijack", {
      method: "POST",
      body: JSON.stringify(payload ?? {}),
    }),
  setAsymmetricRaptor: (payload: GeoAsymmetricRaptorRequest) =>
    requestJson<GeoActionResponse>("/geo/bgp/raptor", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  clearBgpHijack: (payload?: GeoBgpClearRequest) =>
    requestJson<GeoActionResponse>("/geo/bgp/clear", {
      method: "POST",
      body: JSON.stringify(payload ?? {}),
    }),
  setRpkiCounterRaptor: (payload: GeoRpkiToggleRequest) =>
    requestJson<GeoActionResponse>("/geo/rpki/toggle", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  // Phase 16: Tor v3 Onion Service Equi-X Proof-of-Work & Intro-Point DoS Defense
  setOnionIntroFlood: (payload: GeoOnionFloodRequest) =>
    requestJson<GeoActionResponse>("/geo/onion-pow/flood", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  setOnionPowDefense: (payload: GeoOnionPowDefenseRequest) =>
    requestJson<GeoActionResponse>("/geo/onion-pow/defense", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  // Phase 17: Adaptive Circuit Padding Machine, Onion-Peel X-Ray & Research Bundle Export
  setCircuitPadding: (payload: GeoCircuitPaddingRequest) =>
    requestJson<GeoActionResponse>("/geo/circuit-padding/toggle", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getCircuitXrays: (topologyId?: string | null) =>
    requestJson<GeoActionResponse>(
      topologyId ? `/geo/circuits/xray?topology_id=${encodeURIComponent(topologyId)}` : "/geo/circuits/xray"
    ),
  exportResearchBundle: (payload?: GeoResearchBundleExportRequest) =>
    requestJson<GeoActionResponse>("/geo/research-bundle/export", {
      method: "POST",
      body: JSON.stringify(payload ?? {}),
    }),
  // Phase 18: Explicit Live World (Tor Onionoo) & Intelligence Agency Tradecraft Simulator
  getLiveWorld: () => requestJson<Record<string, unknown>>("/geo/live-world"),
  toggleLiveWorld: (payload: GeoLiveWorldToggleRequest) =>
    requestJson<GeoActionResponse>("/geo/live-world/toggle", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  setAgencyProfile: (payload: GeoAgencyProfileRequest) =>
    requestJson<GeoActionResponse>("/geo/agency/profile", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  triggerAgencyOperation: (payload: GeoAgencyOperationRequest) =>
    requestJson<GeoActionResponse>("/geo/agency/operation", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  resetGeoInfrastructure: () =>
    requestJson<GeoStateResponse>("/geo/reset", {
      method: "POST",
      body: JSON.stringify({}),
    }),
  getFailureImpact: (topologyId?: string | null) =>
    requestJson<FailureImpactReportResponse>(
      topologyId ? `/geo/impact?topology_id=${encodeURIComponent(topologyId)}` : "/geo/impact"
    ),
  listShowcaseScenarios: () =>
    requestJson<ShowcaseScenarioListResponse>("/experiments/showcase"),
  runShowcaseScenario: (scenarioId: string) =>
    requestJson<ShowcaseScenarioRunResponse>(
      `/experiments/showcase/${encodeURIComponent(scenarioId)}/run`,
      { method: "POST" }
    ),
  applyProtocolProfile: (payload: ProtocolApplyRequest) =>
    requestJson<ProtocolApplyResponse>("/protocols/apply", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getTunnelLabState: () =>
    requestJson<TunnelLabStateResponse>("/protocols/tunnels/state"),
  runTunnelLabAction: (payload: TunnelActionRequest) =>
    requestJson<TunnelActionResponse>("/protocols/tunnels/action", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  launchTunnelAttack: (payload: TunnelAttackRequest) =>
    requestJson<TunnelAttackResponse>("/protocols/tunnels/attack", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  stopTunnelAttack: (
    attackId: string,
    payload?: { countermeasure?: TunnelCountermeasureId; topology_id?: string | null }
  ) =>
    requestJson<TunnelAttackResponse>(
      `/protocols/tunnels/attack/${encodeURIComponent(attackId)}/stop`,
      {
        method: "POST",
        body: JSON.stringify(payload ?? {}),
      }
    ),
  runBaselineTelemetrySuite: (payload?: { topology_id?: string | null; deployment_id?: string | null }) =>
    requestJson<Record<string, unknown>>("/traffic/probes/baseline", {
      method: "POST",
      body: JSON.stringify(payload ?? {}),
    }),
};
