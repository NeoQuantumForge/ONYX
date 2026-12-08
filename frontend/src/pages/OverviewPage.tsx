import { ProvenanceBadge } from "../components/ProvenanceBadge";
import { useOnyxStore } from "../stores/onyxStore";

function formatBytes(bytes: number): string {
  const gib = bytes / 1024 ** 3;
  if (gib >= 1) return `${gib.toFixed(2)} GiB`;
  const mib = bytes / 1024 ** 2;
  return `${mib.toFixed(1)} MiB`;
}

export function OverviewPage() {
  const health = useOnyxStore((s) => s.health);
  const resources = useOnyxStore((s) => s.resources);
  const capabilities = useOnyxStore((s) => s.capabilities);
  const diagnostics = useOnyxStore((s) => s.diagnostics);
  const events = useOnyxStore((s) => s.events);
  const cpuSeries = useOnyxStore((s) => s.cpuSeries);
  const setActiveSection = useOnyxStore((s) => s.setActiveSection);

  const recentEvents = events.slice(-8).reverse();

  return (
    <div className="space-y-6">
      {/* Primary live telemetry cards */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <div className="rounded-lg border border-onyx-border bg-onyx-panel p-4">
          <div className="flex items-center justify-between">
            <span className="text-xs font-medium uppercase tracking-wider text-slate-400">
              Control Plane &amp; DB
            </span>
            <ProvenanceBadge mode="real" />
          </div>
          <div className="mt-2 font-mono text-2xl font-semibold text-slate-100">
            {health ? health.status.toUpperCase() : "—"}
          </div>
          <div className="mt-1 font-mono text-xs text-slate-400">
            {health
              ? `${health.database.dialect} (${health.database.journal_mode ?? "native"}) · ${health.database.latency_ms} ms`
              : "Awaiting backend"}
          </div>
        </div>

        <div className="rounded-lg border border-onyx-border bg-onyx-panel p-4">
          <div className="flex items-center justify-between">
            <span className="text-xs font-medium uppercase tracking-wider text-slate-400">
              Host CPU Utilization
            </span>
            <ProvenanceBadge mode="real" />
          </div>
          <div className="mt-2 font-mono text-2xl font-semibold text-cyan-300">
            {resources ? `${resources.cpu_percent.toFixed(1)}%` : "—"}
          </div>
          <div className="mt-1 font-mono text-xs text-slate-400">
            {resources
              ? `${resources.cpu_logical_cores} logical threads · load1m ${resources.load_avg_1m ?? "n/a"}`
              : "monitor:psutil"}
          </div>
        </div>

        <div className="rounded-lg border border-onyx-border bg-onyx-panel p-4">
          <div className="flex items-center justify-between">
            <span className="text-xs font-medium uppercase tracking-wider text-slate-400">
              Host Available RAM
            </span>
            <ProvenanceBadge mode="real" />
          </div>
          <div className="mt-2 font-mono text-2xl font-semibold text-slate-100">
            {resources ? formatBytes(resources.ram_available_bytes) : "—"}
          </div>
          <div className="mt-1 font-mono text-xs text-slate-400">
            {resources
              ? `of ${formatBytes(resources.ram_total_bytes)} (${resources.ram_percent.toFixed(1)}% used)`
              : "monitor:psutil"}
          </div>
        </div>

        <div className="rounded-lg border border-onyx-border bg-onyx-panel p-4">
          <div className="flex items-center justify-between">
            <span className="text-xs font-medium uppercase tracking-wider text-slate-400">
              Dynamic Tor Budget
            </span>
            <ProvenanceBadge mode="real" />
          </div>
          <div className="mt-2 font-mono text-2xl font-semibold text-emerald-300">
            {resources ? `${resources.admission.effective_tor_process_ceiling} daemons` : "—"}
          </div>
          <div className="mt-1 font-mono text-xs text-slate-400">
            {resources
              ? `Profile: ${resources.admission.profile} (reserve ${formatBytes(resources.admission.min_free_ram_reserve_bytes)})`
              : "Admission calculator"}
          </div>
        </div>
      </div>

      {/* Honest Phase-gated infrastructure status row (zero fake numbers) */}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        {[
          { label: "Topology Nodes", phase: "Phase 4" },
          { label: "Running Tor Processes", phase: "Phase 6" },
          { label: "Active Tor Circuits", phase: "Phase 6" },
          { label: "Live Captures", phase: "Phase 8" },
        ].map((item) => (
          <div
            key={item.label}
            className="rounded border border-slate-800/90 bg-onyx-panel/60 px-3.5 py-2.5"
          >
            <div className="text-[11px] uppercase tracking-wider text-slate-500">{item.label}</div>
            <div className="mt-1 font-mono text-xs text-slate-400">— ({item.phase})</div>
          </div>
        ))}
      </div>

      {/* Live CPU telemetry strip + Filesystem & Storage card */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <div className="rounded-lg border border-onyx-border bg-onyx-panel p-4">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold text-slate-100">
              Live Host CPU Stream (WebSocket metrics)
            </h3>
            <ProvenanceBadge mode="real" />
          </div>
          <div className="mt-4 flex h-24 items-end gap-1 rounded border border-slate-800 bg-onyx-bg p-2">
            {cpuSeries.length === 0 ? (
              <span className="m-auto font-mono text-xs text-slate-500">
                Waiting for 2 s psutil metric frames…
              </span>
            ) : (
              cpuSeries.slice(-40).map(([ts, val], idx) => (
                <div
                  key={`${ts}-${idx}`}
                  title={`${ts}: ${val.toFixed(1)}%`}
                  style={{ height: `${Math.max(6, Math.min(100, val))}%` }}
                  className="flex-1 rounded-t bg-cyan-500/70 transition-all"
                />
              ))
            )}
          </div>
          {resources && resources.admission.notes.length > 0 && (
            <div className="mt-3 space-y-1">
              {resources.admission.notes.map((note) => (
                <p key={note} className="font-mono text-xs text-amber-300">
                  • {note}
                </p>
              ))}
            </div>
          )}
        </div>

        <div className="rounded-lg border border-onyx-border bg-onyx-panel p-4">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold text-slate-100">
              Filesystem Isolation &amp; Storage Quotas
            </h3>
            <ProvenanceBadge mode="real" />
          </div>
          <div className="mt-3 space-y-2.5 text-xs">
            <div className="flex items-center justify-between rounded border border-slate-800 bg-onyx-bg px-3 py-2">
              <span className="text-slate-300">Runtime Socket/Tor Dir</span>
              <span className="font-mono text-emerald-300">
                {capabilities
                  ? `${capabilities.runtime_fstype} (${capabilities.runtime_posix_ok ? "POSIX OK" : "UNSAFE"})`
                  : "—"}
              </span>
            </div>
            <div className="flex items-center justify-between rounded border border-slate-800 bg-onyx-bg px-3 py-2">
              <span className="text-slate-300">Database Storage</span>
              <span className="font-mono text-slate-200">
                {capabilities ? `${capabilities.data_fstype} · ${capabilities.data_dir}` : "—"}
              </span>
            </div>
            <div className="flex items-center justify-between rounded border border-slate-800 bg-onyx-bg px-3 py-2">
              <span className="text-slate-300">Dynamic Capture Disk Ceiling</span>
              <span className="font-mono text-cyan-300">
                {resources
                  ? `${formatBytes(resources.admission.effective_capture_quota_bytes)} (free: ${formatBytes(resources.disks.captures.free_bytes)})`
                  : "—"}
              </span>
            </div>
            <div className="flex items-center justify-between rounded border border-slate-800 bg-onyx-bg px-3 py-2">
              <span className="text-slate-300">Event Store / Avg DB Write</span>
              <span className="font-mono text-slate-200">
                {diagnostics
                  ? `${diagnostics.event_bus.stored_events} events · ${diagnostics.database.avg_write_ms} ms`
                  : "—"}
              </span>
            </div>
          </div>
        </div>
      </div>

      {/* Host Feature & Binary Capability Matrix */}
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
        <div className="rounded-lg border border-onyx-border bg-onyx-panel p-4">
          <h3 className="text-sm font-semibold text-slate-100">Subsystem Capability Readiness</h3>
          <div className="mt-3 divide-y divide-slate-800/80 text-xs">
            {capabilities ? (
              Object.values(capabilities.features).map((feat) => (
                <div key={feat.capability} className="py-2.5">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono font-medium text-slate-200">{feat.capability}</span>
                    <div className="flex items-center gap-2">
                      <ProvenanceBadge mode={feat.mode_scope} />
                      <span
                        className={`rounded px-2 py-0.5 font-mono text-[10px] font-semibold ${
                          feat.available
                            ? "bg-emerald-950 text-emerald-300"
                            : "bg-slate-800 text-amber-300"
                        }`}
                      >
                        {feat.available ? "AVAILABLE" : "UNAVAILABLE"}
                      </span>
                    </div>
                  </div>
                  <p className="mt-1 text-slate-400">{feat.reason}</p>
                  {feat.remedy && (
                    <p className="mt-0.5 font-mono text-[11px] text-cyan-300/90">{feat.remedy}</p>
                  )}
                </div>
              ))
            ) : (
              <p className="py-4 text-slate-500">Loading capability report…</p>
            )}
          </div>
        </div>

        <div className="space-y-4">
          <div className="rounded-lg border border-onyx-border bg-onyx-panel p-4">
            <h3 className="text-sm font-semibold text-slate-100">Detected Host Binaries</h3>
            <div className="mt-3 grid grid-cols-1 gap-2 sm:grid-cols-2">
              {capabilities &&
                Object.values(capabilities.tools).map((tool) => (
                  <div
                    key={tool.name}
                    className="flex items-center justify-between rounded border border-slate-800 bg-onyx-bg px-2.5 py-1.5 text-xs"
                  >
                    <span className="font-mono text-slate-200">{tool.name}</span>
                    <span
                      title={tool.version ?? tool.path ?? undefined}
                      className={`font-mono text-[11px] ${
                        tool.found ? "text-emerald-300" : "text-slate-500"
                      }`}
                    >
                      {tool.found ? "FOUND" : "MISSING"}
                    </span>
                  </div>
                ))}
            </div>
          </div>

          <div className="rounded-lg border border-onyx-border bg-onyx-panel p-4">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-semibold text-slate-100">Recent Ordered Events</h3>
              <button
                type="button"
                onClick={() => setActiveSection("event-timeline")}
                className="font-mono text-xs text-cyan-300 hover:underline"
              >
                Open Timeline →
              </button>
            </div>
            <div className="mt-3 divide-y divide-slate-800/80 text-xs">
              {recentEvents.length === 0 ? (
                <p className="py-3 text-slate-500">No events recorded yet.</p>
              ) : (
                recentEvents.map((ev) => (
                  <div key={ev.seq} className="flex items-center justify-between gap-2 py-2">
                    <div className="flex items-center gap-2 truncate">
                      <span className="font-mono text-slate-500">#{ev.seq}</span>
                      <span className="truncate font-mono text-slate-200">{ev.event_type}</span>
                    </div>
                    <ProvenanceBadge mode={ev.mode} />
                  </div>
                ))
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
