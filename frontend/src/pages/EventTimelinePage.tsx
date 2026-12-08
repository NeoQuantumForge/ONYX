import { useState } from "react";
import { ProvenanceBadge } from "../components/ProvenanceBadge";
import { onyxApi } from "../services/api";
import { useOnyxStore } from "../stores/onyxStore";
import type { ProvenanceMode } from "../types/api";

const SEVERITY_COLORS: Record<string, string> = {
  debug: "text-slate-400",
  info: "text-cyan-300",
  notice: "text-sky-300",
  warning: "text-amber-300",
  error: "text-rose-400",
  critical: "text-rose-300 font-bold",
};

export function EventTimelinePage() {
  const events = useOnyxStore((s) => s.events);
  const lastSeq = useOnyxStore((s) => s.lastSeq);
  const [categoryFilter, setCategoryFilter] = useState<string>("all");
  const [modeFilter, setModeFilter] = useState<string>("all");
  const [selectedSeq, setSelectedSeq] = useState<number | null>(null);
  const [refreshing, setRefreshing] = useState(false);

  const filtered = events
    .filter((ev) => (categoryFilter === "all" ? true : ev.category === categoryFilter))
    .filter((ev) => (modeFilter === "all" ? true : ev.mode === modeFilter))
    .slice()
    .reverse();

  const selectedEvent = events.find((e) => e.seq === selectedSeq) ?? filtered[0] ?? null;

  const handleRefresh = async () => {
    setRefreshing(true);
    try {
      const res = await onyxApi.getEvents({ limit: 200 });
      for (const ev of res.events) {
        useOnyxStore.getState().ingestEvent(ev);
      }
    } finally {
      setRefreshing(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-onyx-border bg-onyx-panel p-4">
        <div>
          <h2 className="text-base font-semibold text-slate-100">Centralized Event Timeline</h2>
          <p className="text-xs text-slate-400">
            Strictly ordered by monotonic database sequence (head seq #{lastSeq}).
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <select
            aria-label="Filter by category"
            value={categoryFilter}
            onChange={(e) => setCategoryFilter(e.target.value)}
            className="rounded border border-onyx-border bg-onyx-bg px-2.5 py-1.5 font-mono text-slate-200"
          >
            <option value="all">All categories</option>
            {[
              "system",
              "infra",
              "topology",
              "tor",
              "emulation",
              "traffic",
              "capture",
              "attack",
              "defence",
              "experiment",
            ].map((cat) => (
              <option key={cat} value={cat}>
                {cat}
              </option>
            ))}
          </select>

          <select
            aria-label="Filter by provenance mode"
            value={modeFilter}
            onChange={(e) => setModeFilter(e.target.value)}
            className="rounded border border-onyx-border bg-onyx-bg px-2.5 py-1.5 font-mono text-slate-200"
          >
            <option value="all">All modes</option>
            {(["real", "simulated", "inferred"] as ProvenanceMode[]).map((m) => (
              <option key={m} value={m}>
                {m.toUpperCase()}
              </option>
            ))}
          </select>

          <button
            type="button"
            onClick={() => void handleRefresh()}
            disabled={refreshing}
            className="rounded border border-cyan-700/70 bg-cyan-950/60 px-3 py-1.5 font-mono text-cyan-200 hover:bg-cyan-900/50 disabled:opacity-50"
          >
            {refreshing ? "Syncing…" : "Sync History"}
          </button>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <div className="lg:col-span-2 rounded-lg border border-onyx-border bg-onyx-panel">
          <div className="max-h-[540px] overflow-y-auto divide-y divide-slate-800/80">
            {filtered.length === 0 ? (
              <div className="p-6 text-center font-mono text-xs text-slate-500">
                No events match the active filters.
              </div>
            ) : (
              filtered.map((ev) => (
                <button
                  key={ev.seq}
                  type="button"
                  onClick={() => setSelectedSeq(ev.seq)}
                  className={`flex w-full items-center justify-between gap-3 px-4 py-2.5 text-left text-xs transition hover:bg-onyx-surface/70 ${
                    selectedEvent?.seq === ev.seq ? "bg-onyx-surface" : ""
                  }`}
                >
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-slate-500">#{ev.seq}</span>
                      <span className={`font-mono uppercase ${SEVERITY_COLORS[ev.severity] ?? ""}`}>
                        {ev.severity}
                      </span>
                      <span className="truncate font-mono font-medium text-slate-100">
                        {ev.event_type}
                      </span>
                    </div>
                    <div className="mt-0.5 font-mono text-[11px] text-slate-400">
                      {ev.timestamp} · src={ev.source}
                    </div>
                  </div>
                  <ProvenanceBadge mode={ev.mode} />
                </button>
              ))
            )}
          </div>
        </div>

        <div className="rounded-lg border border-onyx-border bg-onyx-panel p-4">
          <h3 className="text-sm font-semibold text-slate-100">Event Envelope Inspector</h3>
          {selectedEvent ? (
            <div className="mt-3 space-y-2 text-xs">
              <div className="flex items-center justify-between">
                <span className="font-mono text-slate-400">ID: {selectedEvent.event_id}</span>
                <ProvenanceBadge mode={selectedEvent.mode} />
              </div>
              <div className="font-mono text-[11px] text-slate-400">
                mono_ns: {selectedEvent.mono_ns}
              </div>
              <pre className="max-h-[430px] overflow-auto rounded border border-slate-800 bg-onyx-bg p-3 font-mono text-[11px] text-cyan-200">
                {JSON.stringify(selectedEvent, null, 2)}
              </pre>
            </div>
          ) : (
            <p className="mt-3 text-xs text-slate-500">Select an event row to inspect its payload.</p>
          )}
        </div>
      </div>
    </div>
  );
}
