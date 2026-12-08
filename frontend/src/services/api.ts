import type {
  AuthStatusResponse,
  CapabilityReport,
  DiagnosticsSnapshot,
  EnvironmentSnapshot,
  EventsListResponse,
  HealthResponse,
  ResourceProfile,
  ResourceSnapshot,
} from "../types/api";

const API_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? "/api/v1";

let csrfTokenCache: string | null = null;

export function setCsrfToken(token: string | null): void {
  csrfTokenCache = token;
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
    try {
      const errBody = (await response.json()) as { detail?: string; title?: string };
      if (errBody.detail) {
        detail = errBody.detail;
      } else if (errBody.title) {
        detail = errBody.title;
      }
    } catch {
      // keep fallback HTTP status text
    }
    throw new Error(detail);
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
    const res = await requestJson<{ authenticated: boolean; actor: string; csrf_token: string }>(
      "/auth/exchange",
      {
        method: "POST",
        body: JSON.stringify({ token: token.trim() }),
      }
    );
    setCsrfToken(res.csrf_token);
    return onyxApi.getAuthStatus();
  },
  logout: async (): Promise<void> => {
    await requestJson<{ authenticated: boolean }>("/auth/logout", { method: "POST" });
    setCsrfToken(null);
  },
  getHealth: () => requestJson<HealthResponse>("/system/health"),
  getCapabilities: () => requestJson<CapabilityReport>("/system/capabilities"),
  getResources: () => requestJson<ResourceSnapshot>("/system/resources"),
  getEnvironment: () => requestJson<EnvironmentSnapshot>("/system/environment"),
  getDiagnostics: () => requestJson<DiagnosticsSnapshot>("/system/diagnostics"),
  updateProfile: (profile: ResourceProfile) =>
    requestJson<{ profile: ResourceProfile; as_of_seq: number }>("/system/profile", {
      method: "PUT",
      body: JSON.stringify({ profile }),
    }),
  triggerPanic: (reason = "UI operator emergency stop") =>
    requestJson<{ status: string; stopped_jobs: number; event_seq: number }>("/system/panic", {
      method: "POST",
      body: JSON.stringify({ reason }),
    }),
  getEvents: (params?: {
    since_seq?: number;
    category?: string;
    severity?: string;
    mode?: string;
    limit?: number;
  }) => {
    const qs = new URLSearchParams();
    if (params?.since_seq !== undefined) qs.set("since_seq", String(params.since_seq));
    if (params?.category) qs.set("category", params.category);
    if (params?.severity) qs.set("severity", params.severity);
    if (params?.mode) qs.set("mode", params.mode);
    if (params?.limit) qs.set("limit", String(params.limit));
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return requestJson<EventsListResponse>(`/events${suffix}`);
  },
};
