import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AppShell } from "../components/AppShell";
import {
  AgencyTradecraftControls,
  LiveWorldToggle,
  MASTER_14_VIVA_STAGES,
  MultiCountryBuilderPanel,
  VivaShowcaseBar,
  VivaTeleprompterCard,
} from "../features/geo-lab";
import { SettingsPage } from "../pages/SettingsPage";
import { onyxApi } from "../services/api";
import {
  clearSavedOperatorToken,
  getAutoUnlockEnabled,
  getSavedOperatorToken,
  setAutoUnlockEnabled,
} from "../services/operatorTokenStorage";
import {
  DEFAULT_AGENCY_TRADECRAFT,
  DEFAULT_BGP_HIJACK,
  DEFAULT_CIRCUIT_PADDING,
  DEFAULT_LIVE_WORLD,
  DEFAULT_ONION_POW,
  DEFAULT_RPKI_DEFENSE,
  useGeoStore,
} from "../stores/geoStore";
import { useSystemStore } from "../stores/systemStore";
import { useUiStore } from "../stores/uiStore";
import type { GeoStateResponse } from "../types/api";

const PHASE18_GEO_STATE: GeoStateResponse = {
  topology_id: "topo-p18",
  deployment_id: null,
  namespaced_active: false,
  countries: [],
  cables: [],
  satellites: [],
  satellite_shells: {
    LEO: { shell: "LEO", total: 6, operational: 6, status: "operational" },
    MEO: { shell: "MEO", total: 4, operational: 4, status: "operational" },
    GEO: { shell: "GEO", total: 3, operational: 3, status: "operational" },
  },
  censorship: {},
  nodes: {},
  link_physics: {},
  jurisdiction_risks: [],
  conflux: { enabled: false },
  active_commands: [],
  recent_failovers: [],
  bgp_hijack: DEFAULT_BGP_HIJACK as unknown as Record<string, unknown>,
  rpki_defense: DEFAULT_RPKI_DEFENSE as unknown as Record<string, unknown>,
  onion_pow: DEFAULT_ONION_POW as unknown as Record<string, unknown>,
  circuit_padding: DEFAULT_CIRCUIT_PADDING as unknown as Record<string, unknown>,
  circuit_xrays: [],
  live_world: DEFAULT_LIVE_WORLD as unknown as Record<string, unknown>,
  agency_tradecraft: DEFAULT_AGENCY_TRADECRAFT as unknown as Record<string, unknown>,
  as_of_seq: 90,
};

describe("Phase 18 Final Wrap-Up: Persistent Token, Live World, 1..N Scaling, Agency Tradecraft & 14-Stage Viva", () => {
  beforeEach(() => {
    clearSavedOperatorToken();
    setAutoUnlockEnabled(true);
    useSystemStore.getState().reset();
    useUiStore.getState().reset();
    useGeoStore.setState({
      loaded: true,
      loading: false,
      mutating: false,
      error: null,
      topologyId: "topo-p18",
      liveWorld: DEFAULT_LIVE_WORLD,
      agencyTradecraft: DEFAULT_AGENCY_TRADECRAFT,
    });
  });

  afterEach(() => {
    clearSavedOperatorToken();
    setAutoUnlockEnabled(true);
    vi.restoreAllMocks();
    cleanup();
  });

  it("runs seamlessly in default local lab auth mode without blocking token modals or forms", () => {
    useSystemStore.setState({
      auth: {
        authenticated: true,
        actor: "local-operator",
        csrf_token: "csrf-local",
        auth_mode: "local",
        token_file_hint: "/run/onyx/api-token",
      },
    });
    useUiStore.getState().setAuthModalOpen(true);

    render(
      <AppShell>
        <SettingsPage />
      </AppShell>
    );

    expect(screen.getByTestId("topbar-auth-status-btn")).toHaveTextContent("Local Lab");
    expect(screen.queryByText("Authenticate Local Operator Session")).not.toBeInTheDocument();
    expect(screen.getByText("LOCAL LAB MODE (AUTO-AUTHENTICATED)")).toBeInTheDocument();
    expect(screen.getByTestId("settings-advanced-token-controls")).toBeInTheDocument();
    expect(screen.queryByTestId("settings-token-input")).not.toBeInTheDocument();
  });

  it("persists operator token in Settings, auto-unlocks on page reload, and clears token cleanly", async () => {
    const exchangeSpy = vi.spyOn(onyxApi, "exchangeToken").mockResolvedValue({
      authenticated: true,
      actor: "local-operator",
      csrf_token: "csrf-p18-auto",
      auth_mode: "token",
      token_file_hint: "/run/onyx/api-token",
    });

    useSystemStore.setState({
      auth: {
        authenticated: false,
        actor: null,
        csrf_token: null,
        auth_mode: "token",
        token_file_hint: "/run/onyx/api-token",
      },
    });

    render(<SettingsPage />);
    expect(screen.getByTestId("operator-token-settings-card")).toBeInTheDocument();
    const autoCheckbox = screen.getByTestId("settings-auto-unlock-checkbox") as HTMLInputElement;
    expect(autoCheckbox.checked).toBe(true);

    // Paste token and Save & Unlock
    fireEvent.change(screen.getByTestId("settings-token-input"), {
      target: { value: "super-secret-demo-token-123456" },
    });
    fireEvent.click(screen.getByTestId("settings-save-token-btn"));

    await waitFor(() =>
      expect(exchangeSpy).toHaveBeenCalledWith("super-secret-demo-token-123456")
    );
    expect(getSavedOperatorToken()).toBe("super-secret-demo-token-123456");
    expect(getAutoUnlockEnabled()).toBe(true);
    expect(screen.getByTestId("settings-saved-token-badge")).toHaveTextContent("••••••••3456");

    // Simulate page refresh via loadFullSnapshot() when cookie is unauthenticated -> auto-unlocks!
    exchangeSpy.mockClear();
    vi.spyOn(onyxApi, "getAuthStatus").mockResolvedValue({
      authenticated: false,
      actor: null,
      csrf_token: null,
      auth_mode: "token",
      token_file_hint: "/run/onyx/api-token",
    });
    vi.spyOn(onyxApi, "getHealth").mockResolvedValue({
      status: "ok",
      version: "0.1.0",
      active_profile: "research",
      database: { dialect: "sqlite", journal_mode: "wal", latency_ms: 0.4, ok: true },
      runtime_fstype: "ext4",
      timestamp: "2026-12-16T00:00:00Z",
      uptime_s: 12,
      as_of_seq: 1,
    });
    vi.spyOn(onyxApi, "getCapabilities").mockResolvedValue({
      deployment: "docker",
      data_dir: "/app/data",
      data_fstype: "ext4",
      runtime_dir: "/run/onyx",
      runtime_fstype: "ext4",
      tools: {},
      kernel_modules_present: {},
      labd_reachable: true,
      labd_socket: "/run/onyx/labd.sock",
      features: {},
      unprivileged_userns_restricted: false,
      as_of_seq: 1,
    } as never);
    vi.spyOn(onyxApi, "getResources").mockResolvedValue({
      timestamp: "2026-12-16T00:00:00Z",
      cpu_percent: 12,
      cpu_count_logical: 8,
      ram_total_bytes: 16e9,
      ram_available_bytes: 10e9,
      ram_used_bytes: 6e9,
      ram_percent: 37.5,
      disk_free_bytes: 50e9,
      disk_total_bytes: 100e9,
      load_avg: [0.5, 0.5, 0.5],
      admission: {
        profile: "research",
        advisory_max_tor_processes: 30,
        dynamically_admissible_tor_processes: 30,
        effective_tor_process_ceiling: 30,
        min_free_ram_reserve_bytes: 2e9,
        effective_capture_quota_bytes: 512e6,
        allow_ml_workloads: true,
        timing_experiment_safe: true,
        notes: [],
      },
      as_of_seq: 1,
    } as never);
    vi.spyOn(onyxApi, "getEnvironment").mockResolvedValue({
      deployment: "docker",
      env: "production",
      architecture: "x86_64",
      python_version: "3.14",
      analysis_threads: 4,
      analysis_workers: 2,
      capture_default_snaplen: 128,
      chutney_configured: true,
      as_of_seq: 1,
    } as never);
    vi.spyOn(onyxApi, "getDiagnostics").mockResolvedValue({
      database: { avg_write_ms: 0.5, dialect: "sqlite", max_write_ms: 1.0, write_count: 1 },
      event_bus: {
        active_event_subscribers: 1,
        active_metric_subscribers: 1,
        metrics_batches_sent: 1,
        overflow_disconnects: 0,
        published_since_boot: 1,
        stored_events: 1,
      },
      as_of_seq: 1,
    } as never);
    vi.spyOn(onyxApi, "getEvents").mockResolvedValue({
      events: [],
      count: 0,
      as_of_seq: 1,
    });

    await useSystemStore.getState().loadFullSnapshot();
    expect(exchangeSpy).toHaveBeenCalledWith("super-secret-demo-token-123456");
    expect(useSystemStore.getState().auth?.authenticated).toBe(true);

    // Click Clear Token button -> removes saved token
    fireEvent.click(screen.getByTestId("settings-clear-token-btn"));
    expect(getSavedOperatorToken()).toBeNull();
  });

  it("defaults Live World Mode to OFF (Demo Topology) and switches ON/OFF via backend API", async () => {
    useSystemStore.setState({
      auth: { authenticated: true, actor: "local-operator", csrf_token: "csrf-1", token_file_hint: "" },
    });
    const toggleSpy = vi.spyOn(onyxApi, "toggleLiveWorld").mockResolvedValue({
      as_of_seq: 91,
      live_world: {
        ...DEFAULT_LIVE_WORLD,
        enabled: true,
        source: "onionoo_live",
        total_relays: 6420,
        mode: "real",
        country_weights: { DE: { country_code: "DE", relay_count: 1200 } },
      },
    });
    vi.spyOn(onyxApi, "getGeoState").mockResolvedValue({
      ...PHASE18_GEO_STATE,
      live_world: {
        ...DEFAULT_LIVE_WORLD,
        enabled: true,
        source: "onionoo_live",
        total_relays: 6420,
        mode: "real",
        country_weights: { DE: { country_code: "DE", relay_count: 1200 } },
      },
      as_of_seq: 91,
    });

    render(<LiveWorldToggle />);
    expect(screen.getByTestId("live-world-off-btn")).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByTestId("live-world-status-pill")).toHaveTextContent("OFF");

    fireEvent.click(screen.getByTestId("live-world-on-btn"));
    await waitFor(() =>
      expect(toggleSpy).toHaveBeenCalledWith({ enabled: true, force_refresh: false })
    );
    await waitFor(() =>
      expect(screen.getByTestId("live-world-status-pill")).toHaveTextContent("6,420 relays")
    );
  });

  it("exposes all 8 explicit nations in 1..N Multi-Country Builder and triggers Agency Tradecraft operations", async () => {
    useSystemStore.setState({
      auth: { authenticated: true, actor: "local-operator", csrf_token: "csrf-1", token_file_hint: "" },
    });
    const buildSpy = vi.fn(async () => undefined);
    render(<MultiCountryBuilderPanel countries={[]} mutating={false} onBuild={buildSpy} />);

    for (const cc of ["RU", "CN", "AU", "BR", "AR", "DE", "SG", "US"]) {
      expect(screen.getByTestId(`country-chip-${cc}`)).toBeInTheDocument();
    }

    fireEvent.click(screen.getByTestId("toggle-role-countries-btn"));
    expect(screen.getByTestId("role-country-overrides")).toBeInTheDocument();

    // Test Agency Tradecraft Controls
    const profileSpy = vi.spyOn(onyxApi, "setAgencyProfile").mockResolvedValue({ as_of_seq: 92 });
    const opSpy = vi.spyOn(onyxApi, "triggerAgencyOperation").mockResolvedValue({ as_of_seq: 93 });
    vi.spyOn(onyxApi, "getGeoState").mockResolvedValue(PHASE18_GEO_STATE);

    render(<AgencyTradecraftControls variant="dock" />);
    fireEvent.click(screen.getByTestId("agency-profile-fourteen_eyes"));
    await waitFor(() =>
      expect(profileSpy).toHaveBeenCalledWith({
        profile_id: "fourteen_eyes",
        custom_countries: null,
        topology_id: "topo-p18",
      })
    );

    fireEvent.click(screen.getByTestId("agency-attack-subsea_tap"));
    await waitFor(() =>
      expect(opSpy).toHaveBeenCalledWith(
        expect.objectContaining({
          operation_id: "subsea_tap",
          action: "attack",
        })
      )
    );
  });

  it("renders 14-Stage Master Viva Showcase, Teleprompter Card with Q&A drawer, and Zen Mode shortcut 'P'", async () => {
    const execSpy = vi.fn(async (stepId: number, preset: string) => `${preset}:${stepId}`);
    const resetSpy = vi.fn(async () => undefined);

    render(
      <AppShell>
        <div>
          <VivaShowcaseBar
            defaultPreset="master14"
            mutating={false}
            onExecuteStep={execSpy}
            onResetShowcase={resetSpy}
          />
          <VivaTeleprompterCard
            stage={MASTER_14_VIVA_STAGES[5]}
            totalStages={14}
            running={false}
            autoPlaying={false}
            progressPct={0}
            remainingSec={25}
            deltas={[
              {
                label: "Upstream Corr. Confidence",
                before: "94.2%",
                after: "11.4%",
                direction: "down",
                tone: "good",
              },
            ]}
            zenMode={false}
            onToggleZenMode={() => useUiStore.getState().toggleZenPresentationMode()}
            onPrevStage={() => undefined}
            onReplayStage={() => undefined}
            onNextStage={() => undefined}
          />
        </div>
      </AppShell>
    );

    expect(screen.getByTestId("viva-step-14")).toBeInTheDocument();
    expect(screen.getByTestId("viva-pacing-selector")).toBeInTheDocument();
    expect(screen.getByTestId("viva-teleprompter-card")).toBeInTheDocument();
    expect(screen.getByTestId("teleprompter-script")).toHaveTextContent("Here we are seeing");
    expect(screen.getByTestId("teleprompter-telemetry-deltas")).toHaveTextContent("94.2%");
    expect(screen.getByTestId("teleprompter-under-the-hood")).toHaveTextContent("subsea_tap");

    // Expand Professor Q&A drawer
    expect(screen.queryByTestId("teleprompter-qa-answer")).not.toBeInTheDocument();
    fireEvent.click(screen.getByTestId("teleprompter-qa-toggle"));
    expect(screen.getByTestId("teleprompter-qa-answer")).toBeInTheDocument();

    // Primary navigation sidebar is visible before Zen Mode
    expect(screen.getByLabelText("Primary Navigation")).toBeInTheDocument();

    // Press keyboard shortcut 'P' -> Zen Presentation Mode hides left sidebar
    fireEvent.keyDown(window, { key: "P" });
    await waitFor(() => expect(useUiStore.getState().zenPresentationMode).toBe(true));
    expect(screen.queryByLabelText("Primary Navigation")).not.toBeInTheDocument();
  });
});
