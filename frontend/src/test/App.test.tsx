import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AppShell } from "../components/AppShell";
import { NAV_SECTIONS } from "../components/navigation";
import { ProvenanceBadge } from "../components/ProvenanceBadge";
import { EventTimelinePage } from "../pages/EventTimelinePage";
import { OverviewPage } from "../pages/OverviewPage";
import { PhaseGatePage } from "../pages/PhaseGatePage";
import { SettingsPage } from "../pages/SettingsPage";
import { onyxApi } from "../services/api";
import { useEventStore } from "../stores/eventStore";
import { useMetricsStore } from "../stores/metricsStore";
import { useSystemStore } from "../stores/systemStore";
import { useUiStore } from "../stores/uiStore";
import type { CapabilityReport, EventEnvelope, ResourceSnapshot } from "../types/api";

function makeEvent(
  seq: number,
  overrides: Partial<EventEnvelope> = {}
): EventEnvelope {
  return {
    event_id: `evt_${seq}`,
    seq,
    event_type: "system.startup",
    category: "system",
    mode: "real",
    severity: "info",
    timestamp: "2026-12-08T06:00:00Z",
    mono_ns: seq * 1000,
    topology_id: null,
    topology_version: null,
    experiment_id: null,
    run_id: null,
    phase: null,
    subject: {},
    source: "app.main",
    payload: {},
    ...overrides,
  };
}

const SAMPLE_CAPABILITIES: CapabilityReport = {
  deployment: "native",
  runtime_dir: "/home/user/.local/state/onyx/runtime",
  runtime_fstype: "ext4",
  runtime_posix_ok: true,
  data_dir: "/home/user/.local/state/onyx/data",
  data_fstype: "ext4",
  labd_reachable: false,
  labd_socket: "/home/user/.local/state/onyx/runtime/labd.sock",
  unprivileged_userns_restricted: true,
  kernel_modules_present: { sch_netem: true, sch_htb: true, nf_tables: true },
  tools: {
    tor: { name: "tor", binary: "tor", found: true, path: "/usr/bin/tor", version: "Tor version 0.4.9.11" },
    tshark: { name: "tshark", binary: "tshark", found: true, path: "/usr/bin/tshark", version: "TShark 4.6.4" },
  },
  features: {
    loopback_tor: {
      capability: "loopback_tor",
      available: true,
      mode_scope: "real",
      reason: "Tor binary present and runtime directory is POSIX-compliant.",
      remedy: null,
    },
    traffic_emulation: {
      capability: "traffic_emulation",
      available: false,
      mode_scope: "real",
      reason: "Requires running onyx-labd plus ip, tc, nft.",
      remedy: "Start onyx-labd (Phase 7).",
    },
  },
  as_of_seq: 3,
};

const SAMPLE_RESOURCES: ResourceSnapshot = {
  timestamp: "2026-12-08T06:00:00Z",
  mode: "real",
  source: "monitor:psutil",
  cpu_percent: 14.3,
  cpu_logical_cores: 16,
  cpu_physical_cores: 10,
  load_avg_1m: 0.85,
  ram_total_bytes: 14 * 1024 ** 3,
  ram_available_bytes: 10 * 1024 ** 3,
  ram_used_bytes: 4 * 1024 ** 3,
  ram_percent: 28.5,
  swap_used_bytes: 0,
  backend_rss_bytes: 64 * 1024 ** 2,
  backend_open_fds: 18,
  disks: {
    runtime: { path: "/tmp/rt", total_bytes: 100e9, used_bytes: 40e9, free_bytes: 60e9, percent_used: 40 },
    data: { path: "/tmp/data", total_bytes: 100e9, used_bytes: 40e9, free_bytes: 60e9, percent_used: 40 },
    captures: { path: "/mnt/cap", total_bytes: 100e9, used_bytes: 38e9, free_bytes: 62e9, percent_used: 38 },
  },
  admission: {
    profile: "lightweight",
    advisory_max_tor_processes: 12,
    dynamically_admissible_tor_processes: 90,
    effective_tor_process_ceiling: 12,
    min_free_ram_reserve_bytes: 2684354560,
    effective_capture_quota_bytes: 2147483648,
    allow_ml_workloads: false,
    timing_experiment_safe: true,
    notes: [],
  },
  as_of_seq: 3,
};

describe("ONYX Phase 3 Frontend Foundation", () => {
  beforeEach(() => {
    useEventStore.getState().reset();
    useMetricsStore.getState().reset();
    useSystemStore.getState().reset();
    useUiStore.getState().reset();

    useUiStore.setState({ activeSection: "overview", wsStatus: "connected" });
    useEventStore.getState().ingestEvents(
      [
        makeEvent(1, { event_type: "system.startup", category: "system", severity: "info", mode: "real" }),
        makeEvent(2, {
          event_type: "system.profile_changed",
          category: "system",
          severity: "notice",
          mode: "real",
          payload: { previous_profile: "lightweight", new_profile: "research" },
        }),
        makeEvent(3, {
          event_type: "infra.panic",
          category: "infra",
          severity: "critical",
          mode: "real",
          source: "api.system",
          payload: { reason: "test panic" },
        }),
      ],
      3
    );
    useMetricsStore.getState().seedFromResourceSnapshot(SAMPLE_RESOURCES);
    useSystemStore.setState({
      auth: {
        authenticated: false,
        actor: null,
        csrf_token: null,
        token_file_hint: "~/.local/state/onyx/runtime/api-token",
      },
      health: {
        status: "ok",
        version: "0.1.0",
        timestamp: "2026-12-08T06:00:00Z",
        uptime_s: 42,
        runtime_fstype: "ext4",
        active_profile: "lightweight",
        database: { ok: true, dialect: "sqlite", journal_mode: "wal", latency_ms: 0.4 },
        as_of_seq: 3,
      },
      resources: SAMPLE_RESOURCES,
      capabilities: SAMPLE_CAPABILITIES,
      environment: {
        os: "Linux",
        kernel: "7.0.0",
        platform: "Linux-7.0",
        architecture: "x86_64",
        python_version: "3.14.4",
        deployment: "native",
        env: "development",
        profile: "lightweight",
        lab_cidr: "10.66.0.0/16",
        chutney_configured: false,
        capture_default_snaplen: 128,
        analysis_workers: 2,
        analysis_threads: 2,
        as_of_seq: 3,
      },
      diagnostics: {
        as_of_seq: 3,
        event_bus: {
          stored_events: 3,
          published_since_boot: 3,
          active_event_subscribers: 1,
          active_metric_subscribers: 1,
          overflow_disconnects: 0,
          metrics_batches_sent: 5,
        },
        database: { dialect: "sqlite", write_count: 3, avg_write_ms: 1.2, max_write_ms: 2.1 },
        jobs: { max_workers: 2, threads_per_worker: 2, active_jobs: 0, reconciled_orphans_on_boot: 0 },
        sampler: { active_profile: "lightweight", interval_s: 2.0, running: true },
      },
      loadingInitial: false,
    });
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("includes all 17 specification navigation sections with all 17 unlocked in Phase 12", () => {
    expect(NAV_SECTIONS).toHaveLength(17);
    expect(NAV_SECTIONS.filter((s) => s.implemented)).toHaveLength(17);
    expect(NAV_SECTIONS.filter((s) => !s.implemented)).toHaveLength(0);
  });

  it("renders provenance badges with REAL, SIM, INFERRED, and emulated marker", () => {
    const { rerender } = render(<ProvenanceBadge mode="real" />);
    expect(screen.getByText("REAL")).toBeInTheDocument();

    rerender(<ProvenanceBadge mode="inferred" />);
    expect(screen.getByText("INFERRED")).toBeInTheDocument();

    rerender(<ProvenanceBadge mode="simulated" conditionsEmulated />);
    expect(screen.getByText("SIM")).toBeInTheDocument();
    expect(screen.getByText("EMULATED")).toBeInTheDocument();
  });

  it("binds OverviewPage values directly to backend state with hover source attribution and shared inspector", () => {
    render(
      <AppShell>
        <OverviewPage />
      </AppShell>
    );

    expect(screen.getAllByText("14.3%").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("12 daemons")).toBeInTheDocument();
    expect(screen.getAllByText("None loaded").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("Idle")).toBeInTheDocument();
    expect(screen.getByText("Kernel Emulation")).toBeInTheDocument();
    expect(screen.getAllByText("Packet Intelligence").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("Experiments & Jobs")).toBeInTheDocument();

    // Hover source attribution present on telemetry tiles (CPU and RAM both come from monitor:psutil)
    const psutilTiles = screen.getAllByTitle("Source: monitor:psutil");
    expect(psutilTiles.length).toBeGreaterThanOrEqual(2);
    expect(screen.getByTitle("Source: api:/system/health")).toBeInTheDocument();

    // Clicking a capability row opens the shared Right Inspector with its details
    fireEvent.click(screen.getByText("traffic_emulation"));
    expect(screen.getByLabelText("Shared Inspector")).toBeInTheDocument();
    expect(screen.getAllByText("Start onyx-labd (Phase 7).").length).toBeGreaterThanOrEqual(1);

    // Clicking Open Timeline switches active section
    fireEvent.click(screen.getByText("Open Timeline →"));
    expect(useUiStore.getState().activeSection).toBe("event-timeline");
  });

  it("shows disconnected banner on WebSocket loss, toggles bottom event drawer, and handles Emergency Stop", async () => {
    const onReconnect = vi.fn();
    useUiStore.getState().setWsStatus("disconnected", 2);

    render(
      <AppShell onReconnectNow={onReconnect}>
        <div>Workspace</div>
      </AppShell>
    );

    // Disconnected alert banner appears with retry button
    expect(screen.getByTestId("ws-disconnected-banner")).toHaveTextContent(/attempt #2/i);
    fireEvent.click(screen.getByRole("button", { name: /Retry Now/i }));
    expect(onReconnect).toHaveBeenCalledTimes(1);

    // Bottom live event drawer expands on click
    fireEvent.click(screen.getByText(/Event Stream \(3\)/i));
    expect(screen.getByTestId("bottom-event-drawer")).toBeInTheDocument();

    // Unauthenticated Emergency Stop prompts operator auth modal
    fireEvent.click(screen.getByRole("button", { name: /Emergency Stop/i }));
    expect(screen.getByText("Authenticate Local Operator Session")).toBeInTheDocument();

    // Authenticated Emergency Stop executes panic API and renders confirmation banner
    act(() => {
      useSystemStore.setState({
        auth: {
          authenticated: true,
          actor: "local-operator",
          csrf_token: "csrf_tok",
          token_file_hint: "~/.local/state/onyx/runtime/api-token",
        },
      });
      useUiStore.getState().setAuthModalOpen(false);
    });
    const panicSpy = vi.spyOn(onyxApi, "triggerPanic").mockResolvedValue({
      status: "halted",
      stopped_jobs: 0,
      labd_notified: false,
      event_seq: 4,
      as_of_seq: 4,
    });
    vi.spyOn(onyxApi, "getDiagnostics").mockResolvedValue(useSystemStore.getState().diagnostics!);

    fireEvent.click(screen.getByRole("button", { name: /Emergency Stop/i }));
    await waitFor(() => {
      expect(panicSpy).toHaveBeenCalledTimes(1);
      expect(screen.getByText(/Emergency Stop completed: status=halted/i)).toBeInTheDocument();
    });
  });

  it("filters EventTimelinePage by category, severity, text search, and syncs history with backend", async () => {
    const getEventsSpy = vi.spyOn(onyxApi, "getEvents").mockResolvedValue({
      events: [makeEvent(4, { event_type: "infra.panic", category: "infra", severity: "critical" })],
      count: 1,
      as_of_seq: 4,
    });

    render(<EventTimelinePage />);
    expect(screen.getByText("system.startup")).toBeInTheDocument();
    expect(screen.getByText("infra.panic")).toBeInTheDocument();

    // Filter by category = infra
    fireEvent.change(screen.getByLabelText("Filter by category"), { target: { value: "infra" } });
    expect(screen.queryByText("system.startup")).not.toBeInTheDocument();
    expect(screen.getByText("infra.panic")).toBeInTheDocument();

    // Sync History passes active filters to backend
    fireEvent.click(screen.getByRole("button", { name: /Sync History/i }));
    await waitFor(() => {
      expect(getEventsSpy).toHaveBeenCalledWith(
        expect.objectContaining({ category: "infra", limit: 200 })
      );
      expect(useEventStore.getState().lastSeq).toBe(4);
    });
  });

  it("switches operating profile in SettingsPage using backend API", async () => {
    const updateSpy = vi.spyOn(onyxApi, "updateProfile").mockResolvedValue({
      profile: "research",
      admission: { ...SAMPLE_RESOURCES.admission, profile: "research", effective_tor_process_ceiling: 30 },
      as_of_seq: 4,
    });
    vi.spyOn(onyxApi, "getResources").mockResolvedValue({
      ...SAMPLE_RESOURCES,
      admission: { ...SAMPLE_RESOURCES.admission, profile: "research", effective_tor_process_ceiling: 30 },
      as_of_seq: 4,
    });
    vi.spyOn(onyxApi, "getDiagnostics").mockResolvedValue(useSystemStore.getState().diagnostics!);
    vi.spyOn(onyxApi, "getEnvironment").mockResolvedValue({
      ...useSystemStore.getState().environment!,
      profile: "research",
    });

    render(<SettingsPage />);
    fireEvent.click(screen.getByText("research"));

    await waitFor(() => {
      expect(updateSpy).toHaveBeenCalledWith("research");
      expect(screen.getByText(/Active resource profile updated to 'research'/i)).toBeInTheDocument();
    });
  });

  it("renders PhaseGatePage with honest 'Not implemented in this phase' banner and host prerequisites", () => {
    const capMeta = NAV_SECTIONS.find((s) => s.id === "packet-intelligence")!;
    const missingTsharkCaps: CapabilityReport = {
      ...SAMPLE_CAPABILITIES,
      features: {
        ...SAMPLE_CAPABILITIES.features,
        offline_pcap_analysis: {
          capability: "offline_pcap_analysis",
          available: false,
          mode_scope: "inferred",
          reason: "TShark binary not found on PATH.",
          remedy: "Install TShark.",
        },
      },
    };
    render(<PhaseGatePage section={capMeta} capabilities={missingTsharkCaps} />);
    expect(screen.getByText("SCHEDULED FOR PHASE 8")).toBeInTheDocument();
    expect(screen.getByText("Not implemented in this phase")).toBeInTheDocument();
    expect(screen.getByText(/Zero Fabricated Data/i)).toBeInTheDocument();
    expect(screen.getByText("PREREQUISITE MISSING")).toBeInTheDocument();
  });
});
