import { useEventStore } from "../stores/eventStore";
import { useExperimentStore } from "../stores/experimentStore";
import { useGeoStore } from "../stores/geoStore";
import { useMetricsStore } from "../stores/metricsStore";
import { useRuntimeStore } from "../stores/runtimeStore";
import { useSystemStore } from "../stores/systemStore";
import { useTopologyStore } from "../stores/topologyStore";
import { useTorStore } from "../stores/torStore";
import { useUiStore } from "../stores/uiStore";
import type { WsServerMessage } from "../types/api";

export interface WebSocketLike {
  readonly readyState: number;
  onopen: ((ev: Event) => void) | null;
  onmessage: ((ev: MessageEvent) => void) | null;
  onclose: ((ev: CloseEvent) => void) | null;
  onerror: ((ev: Event) => void) | null;
  send(data: string): void;
  close(code?: number, reason?: string): void;
}

export interface OnyxWsClientOptions {
  wsFactory?: (url: string, protocols: string[]) => WebSocketLike;
  baseBackoffMs?: number;
  maxBackoffMs?: number;
  pingIntervalMs?: number;
  maxMissedPongs?: number;
}

const WS_OPEN = 1;

export function resolveWsUrl(): string {
  const configured = (import.meta.env.VITE_WS_URL as string | undefined) ?? "/ws";
  if (configured.startsWith("ws://") || configured.startsWith("wss://")) {
    return configured;
  }
  const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
  return `${proto}//${window.location.host}${configured}`;
}

export class OnyxWebSocketClient {
  private socket: WebSocketLike | null = null;
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null;
  private pingTimer: ReturnType<typeof setInterval> | null = null;
  private stopped = false;
  private backoffMs: number;
  private reconnectAttempt = 0;
  private hasConnectedOnce = false;
  private awaitingPong = 0;

  private readonly wsFactory: (url: string, protocols: string[]) => WebSocketLike;
  private readonly baseBackoffMs: number;
  private readonly maxBackoffMs: number;
  private readonly pingIntervalMs: number;
  private readonly maxMissedPongs: number;

  constructor(options: OnyxWsClientOptions = {}) {
    this.wsFactory = options.wsFactory ?? ((url, protocols) => new WebSocket(url, protocols));
    this.baseBackoffMs = options.baseBackoffMs ?? 1000;
    this.maxBackoffMs = options.maxBackoffMs ?? 10000;
    this.pingIntervalMs = options.pingIntervalMs ?? 15000;
    this.maxMissedPongs = options.maxMissedPongs ?? 2;
    this.backoffMs = this.baseBackoffMs;
  }

  start(): void {
    this.stopped = false;
    this.reconnectAttempt = 0;
    this.backoffMs = this.baseBackoffMs;
    this.connect();
  }

  reconnectNow(): void {
    if (this.stopped) return;
    this.clearTimers();
    if (this.socket) {
      const old = this.socket;
      this.socket = null;
      old.onopen = null;
      old.onmessage = null;
      old.onclose = null;
      old.onerror = null;
      old.close();
    }
    this.backoffMs = this.baseBackoffMs;
    this.connect();
  }

  stop(): void {
    this.stopped = true;
    this.clearTimers();
    if (this.socket) {
      const old = this.socket;
      this.socket = null;
      old.onopen = null;
      old.onmessage = null;
      old.onclose = null;
      old.onerror = null;
      old.close();
    }
    useUiStore.getState().setWsStatus("disconnected", 0);
  }

  private clearTimers(): void {
    if (this.reconnectTimer !== null) {
      clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
    if (this.pingTimer !== null) {
      clearInterval(this.pingTimer);
      this.pingTimer = null;
    }
  }

  private sendSubscribe(ws: WebSocketLike, sinceSeq: number): void {
    if (ws.readyState === WS_OPEN) {
      ws.send(
        JSON.stringify({
          op: "subscribe",
          topics: ["events", "metrics"],
          since_seq: sinceSeq,
        })
      );
    }
  }

  private connect(): void {
    if (this.stopped) return;

    const uiStore = useUiStore.getState();
    uiStore.setWsStatus(
      this.hasConnectedOnce || this.reconnectAttempt > 0 ? "reconnecting" : "connecting",
      this.reconnectAttempt
    );

    const ws = this.wsFactory(resolveWsUrl(), ["onyx.v1"]);
    this.socket = ws;

    ws.onopen = () => {
      if (this.socket !== ws || this.stopped) return;
      const isReconnect = this.hasConnectedOnce;
      this.hasConnectedOnce = true;
      this.backoffMs = this.baseBackoffMs;
      this.reconnectAttempt = 0;
      this.awaitingPong = 0;

      const sinceSeq = useEventStore.getState().lastSeq;
      useUiStore.getState().setWsStatus("connected", 0);
      this.sendSubscribe(ws, sinceSeq);

      if (isReconnect) {
        // Reconcile REST system snapshots after backend restart or network outage
        void useSystemStore.getState().loadFullSnapshot();
      }

      if (this.pingTimer !== null) clearInterval(this.pingTimer);
      this.pingTimer = setInterval(() => {
        if (this.socket !== ws) return;
        if (ws.readyState === WS_OPEN) {
          if (this.awaitingPong >= this.maxMissedPongs) {
            ws.close(4000, "Heartbeat timeout");
            return;
          }
          this.awaitingPong += 1;
          ws.send(JSON.stringify({ op: "ping" }));
        }
      }, this.pingIntervalMs);
    };

    ws.onmessage = (rawEvent) => {
      if (this.socket !== ws) return;
      try {
        const msg = JSON.parse(String(rawEvent.data)) as WsServerMessage;
        if (msg.op === "event" && msg.event) {
          useEventStore.getState().ingestEvent(msg.event);
          useSystemStore.getState().applySystemEvent(msg.event);
          useTopologyStore.getState().applyTopologyEvent(msg.event);
          useRuntimeStore.getState().applyRuntimeEvent(msg.event);
          useGeoStore.getState().applyGeoEvent(msg.event);
          useTorStore.getState().applyTorEvent(msg.event);
          useExperimentStore.getState().applyExperimentEvent(msg.event);
        } else if (msg.op === "metrics" && Array.isArray(msg.series)) {
          const { latestCpuPercent, latestRamAvailableBytes } = useMetricsStore
            .getState()
            .ingestMetrics(msg.series);
          useRuntimeStore.getState().ingestRuntimeMetrics(msg.series);
          useSystemStore.getState().updateLiveResources({
            cpuPercent: latestCpuPercent,
            ramAvailableBytes: latestRamAvailableBytes,
          });
        } else if (msg.op === "pong") {
          this.awaitingPong = 0;
          useUiStore.getState().recordPong(msg.server_time);
        } else if (msg.op === "snapshot_required") {
          void useSystemStore
            .getState()
            .loadFullSnapshot()
            .then((freshCursor) => {
              if (this.socket === ws) {
                this.sendSubscribe(ws, freshCursor);
              }
            });
        }
      } catch {
        // Ignore malformed JSON frames cleanly
      }
    };

    ws.onclose = () => {
      if (this.socket !== ws) return;
      this.socket = null;
      if (this.pingTimer !== null) {
        clearInterval(this.pingTimer);
        this.pingTimer = null;
      }
      this.reconnectAttempt += 1;
      useUiStore.getState().setWsStatus("disconnected", this.reconnectAttempt);
      if (!this.stopped) {
        const delay = this.backoffMs;
        this.backoffMs = Math.min(this.backoffMs * 2, this.maxBackoffMs);
        this.reconnectTimer = setTimeout(() => this.connect(), delay);
      }
    };

    ws.onerror = () => {
      if (this.socket !== ws) return;
      ws.close();
    };
  }
}

let sharedClient: OnyxWebSocketClient | null = null;

export function getSharedWsClient(): OnyxWebSocketClient {
  if (!sharedClient) {
    sharedClient = new OnyxWebSocketClient();
  }
  return sharedClient;
}
