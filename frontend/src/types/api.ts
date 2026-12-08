export type ProvenanceMode = "real" | "simulated" | "inferred";
export type ResourceProfile = "lightweight" | "research" | "advanced";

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

export interface AuthStatusResponse {
  authenticated: boolean;
  actor: string | null;
  csrf_token: string | null;
  token_file_hint: string;
}

export interface HealthResponse {
  status: "ok" | "degraded";
  version: string;
  timestamp: string;
  uptime_s: number;
  runtime_fstype: string;
  active_profile: ResourceProfile;
  database: {
    ok: boolean;
    dialect: string;
    journal_mode: string | null;
    latency_ms: number;
  };
  as_of_seq: number;
}

export interface ToolProbe {
  name: string;
  binary: string;
  found: boolean;
  path: string | null;
  version: string | null;
}

export interface FeatureCapability {
  capability: string;
  available: boolean;
  mode_scope: ProvenanceMode;
  reason: string;
  remedy: string | null;
}

export interface CapabilityReport {
  deployment: string;
  runtime_dir: string;
  runtime_fstype: string;
  runtime_posix_ok: boolean;
  data_dir: string;
  data_fstype: string;
  labd_reachable: boolean;
  labd_socket: string;
  unprivileged_userns_restricted: boolean | null;
  kernel_modules_present: Record<string, boolean>;
  tools: Record<string, ToolProbe>;
  features: Record<string, FeatureCapability>;
  as_of_seq: number;
}

export interface DiskUsageSnapshot {
  path: string;
  total_bytes: number;
  used_bytes: number;
  free_bytes: number;
  percent_used: number;
}

export interface AdmissionBudget {
  profile: ResourceProfile;
  advisory_max_tor_processes: number;
  dynamically_admissible_tor_processes: number;
  effective_tor_process_ceiling: number;
  min_free_ram_reserve_bytes: number;
  effective_capture_quota_bytes: number;
  allow_ml_workloads: boolean;
  timing_experiment_safe: boolean;
  notes: string[];
}

export interface ResourceSnapshot {
  timestamp: string;
  mode: ProvenanceMode;
  source: string;
  cpu_percent: number;
  cpu_logical_cores: number;
  cpu_physical_cores: number | null;
  load_avg_1m: number | null;
  ram_total_bytes: number;
  ram_available_bytes: number;
  ram_used_bytes: number;
  ram_percent: number;
  swap_used_bytes: number;
  backend_rss_bytes: number;
  backend_open_fds: number;
  disks: Record<string, DiskUsageSnapshot>;
  admission: AdmissionBudget;
  as_of_seq: number;
}

export interface EnvironmentSnapshot {
  os: string;
  kernel: string;
  platform: string;
  architecture: string;
  python_version: string;
  deployment: string;
  env: string;
  profile: ResourceProfile;
  lab_cidr: string;
  chutney_configured: boolean;
  capture_default_snaplen: number;
  analysis_workers: number;
  analysis_threads: number;
  as_of_seq: number;
}

export interface DiagnosticsSnapshot {
  as_of_seq: number;
  event_bus: {
    stored_events: number;
    published_since_boot: number;
    active_event_subscribers: number;
    active_metric_subscribers: number;
    overflow_disconnects: number;
    metrics_batches_sent: number;
  };
  database: {
    dialect: string;
    write_count: number;
    avg_write_ms: number;
    max_write_ms: number;
  };
  jobs: {
    max_workers: number;
    threads_per_worker: number;
    active_jobs: number;
    reconciled_orphans_on_boot: number;
  };
  sampler: {
    active_profile: string;
    interval_s: number;
    running: boolean;
  };
}

export interface EventEnvelope {
  event_id: string;
  seq: number;
  event_type: string;
  category: string;
  mode: ProvenanceMode;
  severity: "debug" | "info" | "notice" | "warning" | "error" | "critical";
  timestamp: string;
  mono_ns: number;
  topology_id: string | null;
  topology_version: number | null;
  experiment_id: string | null;
  run_id: string | null;
  phase: string | null;
  subject: Record<string, string | null>;
  source: string;
  payload: Record<string, unknown>;
}

export interface EventsListResponse {
  events: EventEnvelope[];
  count: number;
  as_of_seq: number;
}

export interface MetricWireSeries {
  metric: string;
  subject: Record<string, string | null>;
  points: [string, number][];
  unit: string;
  mode: ProvenanceMode;
}
