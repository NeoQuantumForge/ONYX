import type {
  AuthStatusResponse,
  CapabilityReport,
  DiagnosticsSnapshot,
  EnvironmentSnapshot,
  EventsListResponse,
  HealthResponse,
  LogoutResponse,
  PanicResponse,
  ProfileUpdateResponse,
  ResourceProfile,
  ResourceSnapshot,
  TokenExchangeResponse,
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

  constructor(message: string, status: number, code: string | null = null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
  }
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
    let detail = `${response.status} ${response.statusText}`;
    let code: string | null = null;
    try {
      const errBody = (await response.json()) as {
        detail?: string;
        title?: string;
        code?: string;
      };
      if (errBody.detail) {
        detail = errBody.detail;
      } else if (errBody.title) {
        detail = errBody.title;
      }
      if (typeof errBody.code === "string") {
        code = errBody.code;
      }
    } catch {
      // preserve HTTP status text when error body is non-JSON
    }
    throw new ApiError(detail, response.status, code);
  }
  return (await response.json()) as T;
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
};
