import { render, screen, fireEvent } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";
import { NAV_SECTIONS } from "../components/navigation";
import { ProvenanceBadge } from "../components/ProvenanceBadge";
import { OverviewPage } from "../pages/OverviewPage";
import { PhaseGatePage } from "../pages/PhaseGatePage";
import { mergeOrderedEvents, useOnyxStore } from "../stores/onyxStore";
import type { EventEnvelope } from "../types/api";

function makeEvent(seq: number, eventType = "system.startup"): EventEnvelope {
  return {
    event_id: `evt_${seq}`,
    seq,
    event_type: eventType,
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
    source: "test",
    payload: {},
  };
}

describe("ONYX Frontend Phase 1 Foundation", () => {
  beforeEach(() => {
    useOnyxStore.setState({
      activeSection: "overview",
      wsStatus: "connected",
      lastSeq: 2,
      health: {
        status: "ok",
        version: "0.1.0",
        timestamp: "2026-12-08T06:00:00Z",
        uptime_s: 42,
        runtime_fstype: "ext4",
        active_profile: "lightweight",
        database: { ok: true, dialect: "sqlite", journal_mode: "wal", latency_ms: 0.4 },
        as_of_seq: 2,
      },
      resources: {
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
        as_of_seq: 2,
      },
      capabilities: null,
      diagnostics: null,
      events: [makeEvent(1, "system.startup"), makeEvent(2, "system.profile_changed")],
      cpuSeries: [],
      ramAvailableMibSeries: [],
    });
  });

  it("includes all 17 specification navigation sections", () => {
    expect(NAV_SECTIONS).toHaveLength(17);
  });

  it("merges and deduplicates events strictly by sequence number", () => {
    const merged = mergeOrderedEvents(
      [makeEvent(3), makeEvent(1)],
      [makeEvent(2), makeEvent(3, "duplicate_ignored_or_updated")]
    );
    expect(merged.map((e) => e.seq)).toEqual([1, 2, 3]);
  });

  it("renders provenance badges with distinct labels", () => {
    const { rerender } = render(<ProvenanceBadge mode="real" />);
    expect(screen.getByText("REAL")).toBeInTheDocument();

    rerender(<ProvenanceBadge mode="simulated" conditionsEmulated />);
    expect(screen.getByText("SIM")).toBeInTheDocument();
    expect(screen.getByText("EMULATED")).toBeInTheDocument();
  });

  it("renders Overview metrics directly from backend store and gates unbuilt subsystems honestly", () => {
    render(<OverviewPage />);
    expect(screen.getByText("14.3%")).toBeInTheDocument();
    expect(screen.getByText("12 daemons")).toBeInTheDocument();
    expect(screen.getByText("— (Phase 4)")).toBeInTheDocument();
    expect(screen.getAllByText("— (Phase 6)")).toHaveLength(2);

    fireEvent.click(screen.getByText("Open Timeline →"));
    expect(useOnyxStore.getState().activeSection).toBe("event-timeline");
  });

  it("renders PhaseGatePage without fabricated charts for Phase 4+ sections", () => {
    const architectMeta = NAV_SECTIONS.find((s) => s.id === "network-architect")!;
    render(<PhaseGatePage section={architectMeta} capabilities={null} />);
    expect(screen.getByText("SCHEDULED FOR PHASE 4")).toBeInTheDocument();
    expect(screen.getByText(/Zero Fabricated Data/i)).toBeInTheDocument();
  });
});
