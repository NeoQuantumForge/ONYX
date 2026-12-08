import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { OnyxWebSocketClient, type WebSocketLike } from "../services/ws";
import { mergeOrderedEvents, useEventStore } from "../stores/eventStore";
import { appendMetricPoints, useMetricsStore } from "../stores/metricsStore";
import { useSystemStore } from "../stores/systemStore";
import { useUiStore } from "../stores/uiStore";
import type { EventEnvelope, ResourceSnapshot } from "../types/api";

class MockWebSocket implements WebSocketLike {
  readyState = 0; // CONNECTING
  onopen: ((ev: Event) => void) | null = null;
  onmessage: ((ev: MessageEvent) => void) | null = null;
  onclose: ((ev: CloseEvent) => void) | null = null;
  onerror: ((ev: Event) => void) | null = null;
  sent: string[] = [];
  closedCode: number | undefined;

  constructor(
    public readonly url: string,
    public readonly protocols: string[]
  ) {}

  send(data: string): void {
    this.sent.push(data);
  }

  close(code?: number): void {
    this.closedCode = code;
    if (this.readyState === 3) return;
    this.readyState = 3;
    this.onclose?.(new Event("close") as CloseEvent);
  }

  simulateOpen(): void {
    this.readyState = 1;
    this.onopen?.(new Event("open"));
  }

  simulateMessage(payload: unknown): void {
    this.onmessage?.({ data: JSON.stringify(payload) } as MessageEvent);
  }

  simulateServerDrop(): void {
    this.readyState = 3;
    this.onclose?.(new Event("close") as CloseEvent);
  }
}

function makeEvent(
  seq: number,
  eventType = "system.startup",
  payload: Record<string, unknown> = {}
): EventEnvelope {
  return {
    event_id: `evt_${seq}`,
    seq,
    event_type: eventType,
    category: eventType.startsWith("infra.") ? "infra" : "system",
    mode: "real",
    severity: "info",
    timestamp: "2026-12-08T10:00:00Z",
    mono_ns: seq * 1000,
    topology_id: null,
    topology_version: null,
    experiment_id: null,
    run_id: null,
    phase: null,
    subject: {},
    source: "test",
    payload,
  };
}

function makeResourceSnap(cpu = 12.5, ramAvailableBytes = 8 * 1024 ** 3): ResourceSnapshot {
  return {
    timestamp: "2026-12-08T10:00:00Z",
    mode: "real",
    source: "monitor:psutil",
    cpu_percent: cpu,
    cpu_logical_cores: 16,
    cpu_physical_cores: 10,
    load_avg_1m: 0.42,
    ram_total_bytes: 16 * 1024 ** 3,
    ram_available_bytes: ramAvailableBytes,
    ram_used_bytes: 16 * 1024 ** 3 - ramAvailableBytes,
    ram_percent: 50.0,
    swap_used_bytes: 0,
    backend_rss_bytes: 50 * 1024 ** 2,
    backend_open_fds: 20,
    disks: {
      runtime: { path: "/tmp/rt", total_bytes: 100e9, used_bytes: 10e9, free_bytes: 90e9, percent_used: 10 },
      data: { path: "/tmp/data", total_bytes: 100e9, used_bytes: 10e9, free_bytes: 90e9, percent_used: 10 },
      captures: { path: "/tmp/cap", total_bytes: 100e9, used_bytes: 10e9, free_bytes: 90e9, percent_used: 10 },
    },
    admission: {
      profile: "lightweight",
      advisory_max_tor_processes: 12,
      dynamically_admissible_tor_processes: 70,
      effective_tor_process_ceiling: 12,
      min_free_ram_reserve_bytes: 2684354560,
      effective_capture_quota_bytes: 2147483648,
      allow_ml_workloads: false,
      timing_experiment_safe: true,
      notes: [],
    },
    as_of_seq: 1,
  };
}

describe("ONYX Phase 3 Store Reducers & WebSocket Lifecycle", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    useEventStore.getState().reset();
    useMetricsStore.getState().reset();
    useSystemStore.getState().reset();
    useUiStore.getState().reset();
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it("merges, deduplicates, and ring-buffers events strictly by sequence number", () => {
    const merged = mergeOrderedEvents(
      [makeEvent(4), makeEvent(1)],
      [makeEvent(2), makeEvent(4, "system.profile_changed"), makeEvent(3)],
      3
    );
    expect(merged.map((e) => e.seq)).toEqual([2, 3, 4]);
    expect(merged[2].event_type).toBe("system.profile_changed");
  });

  it("deduplicates duplicate seq events in eventStore and updates lastSeq", () => {
    expect(useEventStore.getState().ingestEvent(makeEvent(1))).toBe(true);
    expect(useEventStore.getState().ingestEvent(makeEvent(1))).toBe(false);
    expect(useEventStore.getState().events).toHaveLength(1);
    expect(useEventStore.getState().duplicateDrops).toBe(1);
    expect(useEventStore.getState().lastSeq).toBe(1);
  });

  it("deduplicates identical timestamps and caps metric series", () => {
    const seeded = appendMetricPoints(
      [
        ["2026-12-08T10:00:00Z", 10],
        ["2026-12-08T10:00:02Z", 15],
      ],
      [
        ["2026-12-08T10:00:02Z", 18],
        ["2026-12-08T10:00:04Z", 22],
      ],
      3
    );
    expect(seeded).toEqual([
      ["2026-12-08T10:00:00Z", 10],
      ["2026-12-08T10:00:02Z", 18],
      ["2026-12-08T10:00:04Z", 22],
    ]);
  });

  it("detects backend disconnect, reconnects with since_seq, and resumes events without duplicates", async () => {
    const sockets: MockWebSocket[] = [];
    const loadSnapshotSpy = vi
      .spyOn(useSystemStore.getState(), "loadFullSnapshot")
      .mockResolvedValue(4);

    useSystemStore.setState({
      health: {
        status: "ok",
        version: "0.1.0",
        timestamp: "2026-12-08T10:00:00Z",
        uptime_s: 10,
        runtime_fstype: "ext4",
        active_profile: "lightweight",
        database: { ok: true, dialect: "sqlite", journal_mode: "wal", latency_ms: 0.3 },
        as_of_seq: 1,
      },
      resources: makeResourceSnap(),
    });
    useEventStore.getState().ingestEvents([makeEvent(1)], 1);

    const client = new OnyxWebSocketClient({
      wsFactory: (url, protocols) => {
        const s = new MockWebSocket(url, protocols);
        sockets.push(s);
        return s;
      },
      baseBackoffMs: 500,
      maxBackoffMs: 4000,
      pingIntervalMs: 5000,
    });

    client.start();
    expect(sockets).toHaveLength(1);
    expect(sockets[0].protocols).toEqual(["onyx.v1"]);
    expect(useUiStore.getState().wsStatus).toBe("connecting");

    // 1. Initial connection subscribes from since_seq = 1
    sockets[0].simulateOpen();
    expect(useUiStore.getState().wsStatus).toBe("connected");
    expect(JSON.parse(sockets[0].sent[0])).toEqual({
      op: "subscribe",
      topics: ["events", "metrics"],
      since_seq: 1,
    });

    // 2. Receive live event #2 and live metrics frame
    sockets[0].simulateMessage({
      op: "event",
      event: makeEvent(2, "system.profile_changed", { new_profile: "research" }),
    });
    sockets[0].simulateMessage({
      op: "metrics",
      series: [
        {
          metric: "host_cpu_percent",
          subject: { node_id: "host" },
          points: [["2026-12-08T10:00:02Z", 33.4]],
          unit: "%",
          mode: "real",
        },
      ],
    });

    expect(useEventStore.getState().lastSeq).toBe(2);
    expect(useSystemStore.getState().health?.active_profile).toBe("research");
    expect(useSystemStore.getState().resources?.cpu_percent).toBe(33.4);
    expect(useMetricsStore.getState().cpuSeries).toEqual([["2026-12-08T10:00:02Z", 33.4]]);

    // 3. Simulate backend kill -> immediately disconnected
    sockets[0].simulateServerDrop();
    expect(useUiStore.getState().wsStatus).toBe("disconnected");
    expect(useUiStore.getState().wsReconnectAttempt).toBe(1);
    expect(useUiStore.getState().disconnectedSince).not.toBeNull();

    // 4. Advance backoff timer -> reconnecting opens socket #2
    await vi.advanceTimersByTimeAsync(500);
    expect(sockets).toHaveLength(2);
    expect(useUiStore.getState().wsStatus).toBe("reconnecting");

    // 5. Backend comes back -> reconnect sends since_seq = 2 and refreshes snapshot
    sockets[1].simulateOpen();
    expect(useUiStore.getState().wsStatus).toBe("connected");
    expect(useUiStore.getState().disconnectedSince).toBeNull();
    expect(JSON.parse(sockets[1].sent[0])).toEqual({
      op: "subscribe",
      topics: ["events", "metrics"],
      since_seq: 2,
    });
    expect(loadSnapshotSpy).toHaveBeenCalledTimes(1);

    // 6. Server replays duplicate #2 plus missed #3 and #4 -> zero duplicates in store
    sockets[1].simulateMessage({ op: "event", event: makeEvent(2) });
    sockets[1].simulateMessage({ op: "event", event: makeEvent(3) });
    sockets[1].simulateMessage({ op: "event", event: makeEvent(4) });
    expect(useEventStore.getState().events.map((e) => e.seq)).toEqual([1, 2, 3, 4]);
    expect(useEventStore.getState().duplicateDrops).toBe(1);

    client.stop();
  });

  it("handles snapshot_required by reloading snapshot and resubscribing from fresh cursor", async () => {
    const sockets: MockWebSocket[] = [];
    const loadSnapshotSpy = vi
      .spyOn(useSystemStore.getState(), "loadFullSnapshot")
      .mockResolvedValue(42);

    const client = new OnyxWebSocketClient({
      wsFactory: (url, protocols) => {
        const s = new MockWebSocket(url, protocols);
        sockets.push(s);
        return s;
      },
    });

    client.start();
    sockets[0].simulateOpen();
    sockets[0].simulateMessage({ op: "snapshot_required", reason: "since_seq too old" });

    await vi.waitFor(() => {
      expect(loadSnapshotSpy).toHaveBeenCalledTimes(1);
      expect(sockets[0].sent).toHaveLength(2);
    });

    expect(JSON.parse(sockets[0].sent[1])).toEqual({
      op: "subscribe",
      topics: ["events", "metrics"],
      since_seq: 42,
    });

    client.stop();
  });

  it("closes a stalled socket when consecutive pings miss pong replies", async () => {
    const sockets: MockWebSocket[] = [];
    const client = new OnyxWebSocketClient({
      wsFactory: (url, protocols) => {
        const s = new MockWebSocket(url, protocols);
        sockets.push(s);
        return s;
      },
      pingIntervalMs: 1000,
      maxMissedPongs: 2,
    });

    client.start();
    sockets[0].simulateOpen();

    // Ping 1 + Ping 2 unanswered, Ping 3 triggers heartbeat timeout close(4000)
    await vi.advanceTimersByTimeAsync(3100);
    expect(sockets[0].closedCode).toBe(4000);
    expect(useUiStore.getState().wsStatus).toBe("disconnected");

    client.stop();
  });
});
