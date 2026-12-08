import type {
  AuthStatusResponse,
  CapabilityReport,
  DiagnosticsSnapshot,
  EnvironmentSnapshot,
  EventsListResponse,
  HealthResponse,
  LinkCreateRequest,
  LinkDeleteResponse,
  LinkMutationResponse,
  LinkUpdateRequest,
  LogoutResponse,
  NodeCreateRequest,
  NodeDeleteResponse,
  NodeMutationResponse,
  NodeUpdateRequest,
  PanicResponse,
  ProfileUpdateResponse,
  ResourceProfile,
  ResourceSnapshot,
  TokenExchangeResponse,
  TopologyCreateRequest,
  TopologyDeleteResponse,
  TopologyImportResponse,
  TopologyListResponse,
  TopologyResponse,
  TopologyRevisionDetailResponse,
  TopologyRevisionListResponse,
  TopologyUpdateRequest,
  TopologyValidationResponse,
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
  listTopologies: () => requestJson<TopologyListResponse>("/topologies"),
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
};
