import { useMemo, useState } from "react";
import { Pause, Play, RefreshCw } from "lucide-react";
import { ProvenanceBadge } from "../components/ProvenanceBadge";
import { DataTable, Panel, type DataTableColumn } from "../components/ui";
import { onyxApi } from "../services/api";
import { useEventStore } from "../stores/eventStore";
import { useUiStore } from "../stores/uiStore";
import type { EventCategory, EventEnvelope, EventSeverity, ProvenanceMode } from "../types/api";

const CATEGORIES: EventCategory[] = [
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
];

const SEVERITIES: EventSeverity[] = ["debug", "info", "notice", "warning", "error", "critical"];

const SEVERITY_COLORS: Record<EventSeverity, string> = {
  debug: "text-slate-400",
  info: "text-cyan-300",
  notice: "text-sky-300",
  warning: "text-amber-300",
  error: "text-rose-400",
  critical: "text-rose-300 font-bold",
};

export function EventTimelinePage() {
  const liveEvents = useEventStore((s) => s.events);
  const lastSeq = useEventStore((s) => s.lastSeq);
  const ingestEvents = useEventStore((s) => s.ingestEvents);
  const selectInspection = useUiStore((s) => s.selectInspection);

  const [categoryFilter, setCategoryFilter] = useState<string>("all");
  const [severityFilter, setSeverityFilter] = useState<string>("all");
  const [modeFilter, setModeFilter] = useState<string>("all");
  const [searchText, setSearchText] = useState<string>("");
  const [pausedSnapshot, setPausedSnapshot] = useState<EventEnvelope[] | null>(null);
  const [selectedSeq, setSelectedSeq] = useState<number | null>(null);
  const [refreshing, setRefreshing] = useState(false);

  const sourceEvents = pausedSnapshot ?? liveEvents;
  const bufferedWhilePaused = pausedSnapshot
    ? Math.max(0, liveEvents.length - pausedSnapshot.length)
    : 0;

  const filtered = useMemo(() => {
    const query = searchText.trim().toLowerCase();
    return sourceEvents
      .filter((ev) => (categoryFilter === "all" ? true : ev.category === categoryFilter))
      .filter((ev) => (severityFilter === "all" ? true : ev.severity === severityFilter))
      .filter((ev) => (modeFilter === "all" ? true : ev.mode === modeFilter))
      .filter((ev) => {
        if (!query) return true;
        return (
          ev.event_type.toLowerCase().includes(query) ||
          ev.source.toLowerCase().includes(query) ||
          ev.event_id.toLowerCase().includes(query) ||
          JSON.stringify(ev.payload).toLowerCase().includes(query)
        );
      })
      .slice()
      .reverse();
  }, [sourceEvents, categoryFilter, severityFilter, modeFilter, searchText]);

  const selectedEvent =
    sourceEvents.find((e) => e.seq === selectedSeq) ?? filtered[0] ?? null;

  const handleSelectEvent = (ev: EventEnvelope) => {
    setSelectedSeq(ev.seq);
    selectInspection({ kind: "event", event: ev }, false);
  };

  const handleTogglePause = () => {
    if (pausedSnapshot) {
      setPausedSnapshot(null);
    } else {
      setPausedSnapshot(liveEvents);
    }
  };

  const handleRefresh = async () => {
    setRefreshing(true);
    try {
      const res = await onyxApi.getEvents({
        category: categoryFilter === "all" ? undefined : categoryFilter,
        severity: severityFilter === "all" ? undefined : severityFilter,
        mode: modeFilter === "all" ? undefined : modeFilter,
        limit: 200,
      });
      ingestEvents(res.events, res.as_of_seq);
      if (pausedSnapshot) {
        setPausedSnapshot(useEventStore.getState().events);
      }
    } finally {
      setRefreshing(false);
    }
  };

  const columns: DataTableColumn<EventEnvelope>[] = [
    {
      key: "seq",
      header: "Seq",
      sortValue: (ev) => ev.seq,
      render: (ev) => <span className="font-mono text-slate-400">#{ev.seq}</span>,
    },
    {
      key: "severity",
      header: "Sev",
      sortValue: (ev) => ev.severity,
      render: (ev) => (
        <span className={`font-mono uppercase ${SEVERITY_COLORS[ev.severity] ?? ""}`}>
          {ev.severity}
        </span>
      ),
    },
    {
      key: "event_type",
      header: "Event Type",
      sortValue: (ev) => ev.event_type,
      render: (ev) => (
        <div>
          <div className="font-mono font-medium text-slate-100">{ev.event_type}</div>
          <div className="font-mono text-[10px] text-slate-400">
            {ev.timestamp} · src={ev.source}
          </div>
        </div>
      ),
    },
    {
      key: "category",
      header: "Category",
      sortValue: (ev) => ev.category,
      render: (ev) => <span className="font-mono text-slate-300">{ev.category}</span>,
    },
    {
      key: "mode",
      header: "Mode",
      align: "right",
      sortValue: (ev) => ev.mode,
      render: (ev) => <ProvenanceBadge mode={ev.mode} />,
    },
  ];

  return (
    <div className="space-y-4">
      <Panel
        title="Centralized Event Timeline"
        subtitle={`Strictly ordered by monotonic database sequence (head seq #${lastSeq} · ${filtered.length} shown)`}
        source="api:/events + ws:/ws"
        actions={
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <input
              type="search"
              aria-label="Search events"
              value={searchText}
              onChange={(e) => setSearchText(e.target.value)}
              placeholder="Search type, source, payload…"
              className="w-48 rounded border border-onyx-border bg-onyx-bg px-2.5 py-1.5 font-mono text-xs text-slate-200 placeholder:text-slate-500 focus:border-cyan-500 focus:outline-none"
            />

            <select
              aria-label="Filter by category"
              value={categoryFilter}
              onChange={(e) => setCategoryFilter(e.target.value)}
              className="rounded border border-onyx-border bg-onyx-bg px-2.5 py-1.5 font-mono text-slate-200"
            >
              <option value="all">All categories</option>
              {CATEGORIES.map((cat) => (
                <option key={cat} value={cat}>
                  {cat}
                </option>
              ))}
            </select>

            <select
              aria-label="Filter by severity"
              value={severityFilter}
              onChange={(e) => setSeverityFilter(e.target.value)}
              className="rounded border border-onyx-border bg-onyx-bg px-2.5 py-1.5 font-mono text-slate-200"
            >
              <option value="all">All severities</option>
              {SEVERITIES.map((sev) => (
                <option key={sev} value={sev}>
                  {sev.toUpperCase()}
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
              onClick={handleTogglePause}
              className={`inline-flex items-center gap-1.5 rounded border px-2.5 py-1.5 font-mono ${
                pausedSnapshot
                  ? "border-amber-700/70 bg-amber-950/60 text-amber-200"
                  : "border-onyx-border bg-onyx-bg text-slate-300 hover:bg-onyx-surface"
              }`}
            >
              {pausedSnapshot ? <Play className="h-3.5 w-3.5" /> : <Pause className="h-3.5 w-3.5" />}
              {pausedSnapshot ? `Resume (+${bufferedWhilePaused})` : "Pause Live"}
            </button>

            <button
              type="button"
              onClick={() => void handleRefresh()}
              disabled={refreshing}
              className="inline-flex items-center gap-1.5 rounded border border-cyan-700/70 bg-cyan-950/60 px-3 py-1.5 font-mono text-cyan-200 hover:bg-cyan-900/50 disabled:opacity-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${refreshing ? "animate-spin" : ""}`} />
              {refreshing ? "Syncing…" : "Sync History"}
            </button>
          </div>
        }
      >
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
          <div className="lg:col-span-2">
            <DataTable
              rows={filtered}
              columns={columns}
              rowKey={(ev) => ev.seq}
              selectedKey={selectedEvent?.seq ?? null}
              onRowClick={handleSelectEvent}
              emptyMessage="No events match the active filters."
              maxHeightClassName="max-h-[540px]"
              defaultSortKey="seq"
              defaultSortDirection="desc"
            />
          </div>

          <div className="rounded-lg border border-slate-800 bg-onyx-bg/80 p-4">
            <div className="flex items-center justify-between gap-2">
              <h3 className="text-sm font-semibold text-slate-100">Event Envelope Inspector</h3>
              {selectedEvent && (
                <button
                  type="button"
                  onClick={() => selectInspection({ kind: "event", event: selectedEvent }, true)}
                  className="font-mono text-[11px] text-cyan-300 hover:underline"
                >
                  Pin to Right Drawer
                </button>
              )}
            </div>
            {selectedEvent ? (
              <div className="mt-3 space-y-2 text-xs">
                <div className="flex items-center justify-between gap-2">
                  <span className="truncate font-mono text-slate-400">
                    ID: {selectedEvent.event_id}
                  </span>
                  <ProvenanceBadge mode={selectedEvent.mode} />
                </div>
                <div className="font-mono text-[11px] text-slate-400">
                  mono_ns: {selectedEvent.mono_ns}
                </div>
                <pre className="max-h-[430px] overflow-auto rounded border border-slate-800 bg-onyx-panel p-3 font-mono text-[11px] text-cyan-200">
                  {JSON.stringify(selectedEvent, null, 2)}
                </pre>
              </div>
            ) : (
              <p className="mt-3 text-xs text-slate-500">
                Select an event row to inspect its payload.
              </p>
            )}
          </div>
        </div>
      </Panel>
    </div>
  );
}
