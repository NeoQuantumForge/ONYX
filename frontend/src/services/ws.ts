import { useOnyxStore } from "../stores/onyxStore";
import type { EventEnvelope, MetricWireSeries } from "../types/api";

function resolveWsUrl(): string {
  const configured = (import.meta.env.VITE_WS_URL as string | undefined) ?? "/ws";
  if (configured.startsWith("ws://") || configured.startsWith("wss://")) {
    return configured;
  }
  const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
  return `${proto}//${window.location.host}${configured}`;
}

export class OnyxWebSocketClient {
  private socket: WebSocket | null = null;
  private reconnectTimer: number | null = null;
  private pingTimer: number | null = null;
  private stopped = false;
  private backoffMs = 1000;

  start(): void {
    this.stopped = false;
    this.connect();
  }

  stop(): void {
    this.stopped = true;
    if (this.reconnectTimer !== null) {
      window.clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
    if (this.pingTimer !== null) {
      window.clearInterval(this.pingTimer);
      this.pingTimer = null;
    }
    if (this.socket) {
      this.socket.close();
      this.socket = null;
    }
    useOnyxStore.getState().setWsStatus("disconnected");
  }

  private connect(): void {
    if (this.stopped) return;
    const store = useOnyxStore.getState();
    store.setWsStatus("connecting");

    const ws = new WebSocket(resolveWsUrl(), ["onyx.v1"]);
    this.socket = ws;

    ws.onopen = () => {
      this.backoffMs = 1000;
      const sinceSeq = useOnyxStore.getState().lastSeq;
      useOnyxStore.getState().setWsStatus("connected");
      ws.send(
        JSON.stringify({
          op: "subscribe",
          topics: ["events", "metrics"],
          since_seq: sinceSeq,
        })
      );
      if (this.pingTimer !== null) window.clearInterval(this.pingTimer);
      this.pingTimer = window.setInterval(() => {
        if (ws.readyState === WebSocket.OPEN) {
          ws.send(JSON.stringify({ op: "ping" }));
        }
      }, 20000);
    };

    ws.onmessage = (rawEvent) => {
      try {
        const msg = JSON.parse(String(rawEvent.data)) as {
          op?: string;
          event?: EventEnvelope;
          series?: MetricWireSeries[];
        };
        if (msg.op === "event" && msg.event) {
          useOnyxStore.getState().ingestEvent(msg.event);
        } else if (msg.op === "metrics" && Array.isArray(msg.series)) {
          useOnyxStore.getState().ingestMetrics(msg.series);
        } else if (msg.op === "snapshot_required") {
          void useOnyxStore
            .getState()
            .loadFullSnapshot()
            .then((freshCursor) => {
              if (ws.readyState === WebSocket.OPEN) {
                ws.send(
                  JSON.stringify({
                    op: "subscribe",
                    topics: ["events", "metrics"],
                    since_seq: freshCursor,
                  })
                );
              }
            });
        }
      } catch {
        // ignore malformed frame
      }
    };

    ws.onclose = () => {
      if (this.pingTimer !== null) {
        window.clearInterval(this.pingTimer);
        this.pingTimer = null;
      }
      useOnyxStore.getState().setWsStatus("disconnected");
      if (!this.stopped) {
        const delay = this.backoffMs;
        this.backoffMs = Math.min(this.backoffMs * 2, 15000);
        this.reconnectTimer = window.setTimeout(() => this.connect(), delay);
      }
    };

    ws.onerror = () => {
      ws.close();
    };
  }
}
