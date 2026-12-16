import { X } from "lucide-react";
import { NODE_STATUS_VISUALS } from "../network-visualization/visualEncoding";
import { useGeoStore } from "../stores/geoStore";
import { useRuntimeStore } from "../stores/runtimeStore";
import { useTopologyStore } from "../stores/topologyStore";
import { useUiStore } from "../stores/uiStore";
import { ProvenanceBadge } from "./ProvenanceBadge";
import { StatusBadge } from "./ui/StatusBadge";

export function InspectorPanel() {
  const inspectorOpen = useUiStore((s) => s.inspectorOpen);
  const setInspectorOpen = useUiStore((s) => s.setInspectorOpen);
  const navigateWithContext = useUiStore((s) => s.navigateWithContext);
  const openCountryDossier = useUiStore((s) => s.openCountryDossier);
  const selected = useUiStore((s) => s.selectedInspection);
  const nodesMap = useTopologyStore((s) => s.nodes);
  const linksMap = useTopologyStore((s) => s.links);
  const activeTopologyName = useTopologyStore((s) => s.activeTopologyName);
  const nodeRuntimeMap = useRuntimeStore((s) => s.nodeRuntime);
  const geoLinkPhysics = useGeoStore((s) => s.linkPhysics);
  const geoCountries = useGeoStore((s) => s.countries);

  if (!inspectorOpen) return null;

  return (
    <aside
      aria-label="Shared Inspector"
      className="flex w-80 shrink-0 flex-col border-l border-onyx-border bg-onyx-panel/95 xl:w-96"
    >
      <div className="flex items-center justify-between border-b border-onyx-border px-4 py-3">
        <div>
          <h2 className="font-mono text-xs font-semibold uppercase tracking-wider text-slate-200">
            Inspector
          </h2>
          <p className="text-[11px] text-slate-400">Shared selection across sections</p>
        </div>
        <button
          type="button"
          aria-label="Close inspector"
          onClick={() => setInspectorOpen(false)}
          className="rounded p-1 text-slate-400 hover:bg-onyx-surface hover:text-slate-100"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto p-4 text-xs">
        {!selected ? (
          <div className="rounded border border-dashed border-onyx-border bg-onyx-bg/60 p-4 text-center font-mono text-slate-500">
            Select an event, capability, or host binary to inspect its details here.
          </div>
        ) : selected.kind === "event" ? (
          <div className="space-y-3">
            <div className="flex items-center justify-between gap-2">
              <span className="font-mono text-sm font-semibold text-cyan-300">
                #{selected.event.seq}
              </span>
              <ProvenanceBadge mode={selected.event.mode} />
            </div>
            <div>
              <div className="font-mono text-xs font-semibold text-slate-100">
                {selected.event.event_type}
              </div>
              <div className="mt-1 font-mono text-[11px] text-slate-400">
                {selected.event.event_id}
              </div>
            </div>
            <dl className="space-y-1.5 rounded border border-slate-800 bg-onyx-bg p-3 font-mono text-[11px]">
              <div className="flex justify-between gap-2">
                <dt className="text-slate-500">category</dt>
                <dd className="text-slate-200">{selected.event.category}</dd>
              </div>
              <div className="flex justify-between gap-2">
                <dt className="text-slate-500">severity</dt>
                <dd className="uppercase text-cyan-300">{selected.event.severity}</dd>
              </div>
              <div className="flex justify-between gap-2">
                <dt className="text-slate-500">source</dt>
                <dd className="truncate text-slate-200">{selected.event.source}</dd>
              </div>
              <div className="flex justify-between gap-2">
                <dt className="text-slate-500">timestamp</dt>
                <dd className="truncate text-slate-200">{selected.event.timestamp}</dd>
              </div>
              <div className="flex justify-between gap-2">
                <dt className="text-slate-500">mono_ns</dt>
                <dd className="text-slate-200">{selected.event.mono_ns}</dd>
              </div>
            </dl>
            <div>
              <div className="mb-1 font-mono text-[10px] uppercase tracking-wider text-slate-500">
                Event Envelope JSON
              </div>
              <pre className="max-h-80 overflow-auto rounded border border-slate-800 bg-onyx-bg p-3 font-mono text-[11px] text-cyan-200">
                {JSON.stringify(selected.event, null, 2)}
              </pre>
            </div>
          </div>
        ) : selected.kind === "capability" ? (
          <div className="space-y-3">
            <div className="flex items-center justify-between gap-2">
              <span className="font-mono text-xs font-semibold text-slate-100">
                {selected.feature.capability}
              </span>
              <StatusBadge
                variant={selected.feature.available ? "available" : "unavailable"}
                label={selected.feature.available ? "AVAILABLE" : "UNAVAILABLE"}
              />
            </div>
            <div className="flex items-center gap-2">
              <span className="font-mono text-[11px] text-slate-400">Provenance scope:</span>
              <ProvenanceBadge mode={selected.feature.mode_scope} />
            </div>
            <div className="rounded border border-slate-800 bg-onyx-bg p-3 text-slate-300">
              <div className="font-mono text-[10px] uppercase tracking-wider text-slate-500">
                Status Reason
              </div>
              <p className="mt-1 leading-relaxed">{selected.feature.reason}</p>
            </div>
            {selected.feature.remedy && (
              <div className="rounded border border-cyan-900/70 bg-cyan-950/30 p-3 text-cyan-200">
                <div className="font-mono text-[10px] uppercase tracking-wider text-cyan-400">
                  Remedy
                </div>
                <p className="mt-1 font-mono text-[11px] leading-relaxed">
                  {selected.feature.remedy}
                </p>
              </div>
            )}
          </div>
        ) : selected.kind === "tool" ? (
          <div className="space-y-3">
            <div className="flex items-center justify-between gap-2">
              <span className="font-mono text-sm font-semibold text-slate-100">
                {selected.tool.name}
              </span>
              <StatusBadge
                variant={selected.tool.found ? "found" : "missing"}
                label={selected.tool.found ? "FOUND" : "MISSING"}
              />
            </div>
            <dl className="space-y-2 rounded border border-slate-800 bg-onyx-bg p-3 font-mono text-[11px]">
              <div>
                <dt className="text-slate-500">binary</dt>
                <dd className="mt-0.5 text-slate-200">{selected.tool.binary}</dd>
              </div>
              <div>
                <dt className="text-slate-500">resolved path</dt>
                <dd className="mt-0.5 break-all text-slate-200">{selected.tool.path ?? "—"}</dd>
              </div>
              <div>
                <dt className="text-slate-500">version output</dt>
                <dd className="mt-0.5 break-words text-cyan-200">
                  {selected.tool.version ?? "—"}
                </dd>
              </div>
            </dl>
          </div>
        ) : selected.kind === "link" ? (() => {
          const link = linksMap[selected.linkId];
          const phys = geoLinkPhysics[selected.linkId];
          return (
            <div className="space-y-3">
              <div className="flex items-center justify-between gap-2">
                <span className="font-mono text-sm font-semibold text-cyan-200">
                  Link {selected.linkId}
                </span>
                <StatusBadge variant="info" label={(phys?.transport_medium ?? link?.kind ?? "wan").toUpperCase()} />
              </div>
              {link && (
                <dl className="space-y-1.5 rounded border border-slate-800 bg-onyx-bg p-3 font-mono text-[11px]">
                  <div className="flex justify-between gap-2">
                    <dt className="text-slate-500">endpoints</dt>
                    <dd className="text-slate-200">{link.a} ↔ {link.b}</dd>
                  </div>
                  <div className="flex justify-between gap-2">
                    <dt className="text-slate-500">delay / jitter</dt>
                    <dd className="text-cyan-300">
                      {link.conditions?.delay_ms ?? phys?.rtt_ms ?? 0} ms / {link.conditions?.jitter_ms ?? 0} ms
                    </dd>
                  </div>
                  <div className="flex justify-between gap-2">
                    <dt className="text-slate-500">loss / rate</dt>
                    <dd className="text-amber-300">
                      {link.conditions?.loss_pct ?? phys?.loss_pct ?? 0}% · {link.conditions?.rate_kbit ?? "unbounded"} kbit/s
                    </dd>
                  </div>
                  {phys?.cable_name && (
                    <div className="flex justify-between gap-2">
                      <dt className="text-slate-500">submarine cable</dt>
                      <dd className="text-emerald-300">{phys.cable_name}</dd>
                    </div>
                  )}
                  {phys?.satellite_name && (
                    <div className="flex justify-between gap-2">
                      <dt className="text-slate-500">satellite</dt>
                      <dd className="text-sky-300">{phys.satellite_name} ({phys.satellite_shell})</dd>
                    </div>
                  )}
                </dl>
              )}
              <div className="flex flex-wrap gap-1.5">
                <button
                  type="button"
                  onClick={() => navigateWithContext("network-architect", { linkId: selected.linkId })}
                  className="rounded border border-cyan-500/40 bg-cyan-950/50 px-2.5 py-1 font-mono text-[11px] text-cyan-200 hover:bg-cyan-900/50"
                >
                  Edit in Architect
                </button>
                <button
                  type="button"
                  onClick={() => navigateWithContext("performance-laboratory", { linkId: selected.linkId })}
                  className="rounded border border-emerald-500/40 bg-emerald-950/50 px-2.5 py-1 font-mono text-[11px] text-emerald-200 hover:bg-emerald-900/50"
                >
                  Performance Lab
                </button>
              </div>
            </div>
          );
        })() : selected.kind === "country" ? (() => {
          const cc = selected.countryCode.toUpperCase();
          const profile = geoCountries.find((c) => c.code === cc);
          return (
            <div className="space-y-3">
              <div className="flex items-center justify-between gap-2">
                <span className="font-mono text-sm font-semibold text-cyan-200">
                  {profile?.name ?? cc} ({cc})
                </span>
                <StatusBadge variant="info" label={profile?.jurisdiction_bloc ?? "GEO"} />
              </div>
              <button
                type="button"
                onClick={() => openCountryDossier(cc)}
                className="w-full rounded border border-cyan-500/50 bg-cyan-950/60 px-3 py-1.5 font-mono text-[11px] font-semibold text-cyan-200 hover:bg-cyan-900/60"
              >
                Open Country Network Dossier
              </button>
            </div>
          );
        })() : selected.kind === "circuit" ? (
          <div className="space-y-3">
            <div className="font-mono text-sm font-semibold text-cyan-200">
              Circuit {selected.circuitId}
            </div>
            <button
              type="button"
              onClick={() => navigateWithContext("circuit-explorer", { circuitId: selected.circuitId })}
              className="w-full rounded border border-cyan-500/50 bg-cyan-950/60 px-3 py-1.5 font-mono text-[11px] font-semibold text-cyan-200 hover:bg-cyan-900/60"
            >
              Inspect in Circuit Explorer
            </button>
          </div>
        ) : (() => {
          const node = nodesMap[selected.nodeId];
          if (!node) {
            return (
              <div className="space-y-2 font-mono text-slate-300">
                <div className="text-xs font-semibold text-slate-100">Node {selected.nodeId}</div>
                <p className="text-[11px] text-slate-400">
                  Node is not present in the currently loaded topology.
                </p>
              </div>
            );
          }
          const rt = nodeRuntimeMap[node.id];
          const statusVis = NODE_STATUS_VISUALS[rt?.status ?? "defined"];
          return (
            <div className="space-y-3">
              <div className="flex items-center justify-between gap-2">
                <div>
                  <div className="font-mono text-sm font-semibold text-slate-100">{node.name}</div>
                  <div className="font-mono text-[10px] text-slate-500">{node.id}</div>
                </div>
                <ProvenanceBadge mode={node.execution === "simulated" ? "simulated" : "real"} />
              </div>
              <dl className="space-y-1.5 rounded border border-slate-800 bg-onyx-bg p-3 font-mono text-[11px]">
                <div className="flex justify-between gap-2">
                  <dt className="text-slate-500">topology</dt>
                  <dd className="truncate text-slate-200">{activeTopologyName ?? "—"}</dd>
                </div>
                <div className="flex justify-between gap-2">
                  <dt className="text-slate-500">runtime_status</dt>
                  <dd
                    data-testid="inspector-node-status"
                    style={{ color: statusVis.hex }}
                    className="font-semibold uppercase"
                  >
                    {statusVis.label}
                  </dd>
                </div>
                {rt?.simulatedCompromise && (
                  <div className="flex justify-between gap-2">
                    <dt className="text-slate-500">compromise</dt>
                    <dd className="font-semibold text-rose-300">SIMULATED COMPROMISE</dd>
                  </div>
                )}
                <div className="flex justify-between gap-2">
                  <dt className="text-slate-500">kind</dt>
                  <dd className="text-cyan-300">{node.kind}</dd>
                </div>
                <div className="flex justify-between gap-2">
                  <dt className="text-slate-500">execution</dt>
                  <dd className="text-slate-200">{node.execution}</dd>
                </div>
                <div className="flex justify-between gap-2">
                  <dt className="text-slate-500">architect_xy</dt>
                  <dd className="text-slate-200">
                    {node.layout?.architect
                      ? `${Math.round(node.layout.architect[0])}, ${Math.round(node.layout.architect[1])}`
                      : "—"}
                  </dd>
                </div>
                <div className="flex justify-between gap-2">
                  <dt className="text-slate-500">globe_geo</dt>
                  <dd className="text-slate-200">
                    {node.layout?.globe
                      ? `${node.layout.globe.lat}, ${node.layout.globe.lon} (${node.layout.globe.basis})`
                      : "—"}
                  </dd>
                </div>
              </dl>
              <div className="flex flex-wrap gap-1.5">
                <button
                  type="button"
                  onClick={() => navigateWithContext("network-architect", { nodeId: node.id })}
                  className="rounded border border-cyan-500/40 bg-cyan-950/50 px-2 py-1 font-mono text-[10px] text-cyan-200 hover:bg-cyan-900/50"
                >
                  Architect
                </button>
                <button
                  type="button"
                  onClick={() => navigateWithContext("globe-mode", { nodeId: node.id })}
                  className="rounded border border-sky-500/40 bg-sky-950/50 px-2 py-1 font-mono text-[10px] text-sky-200 hover:bg-sky-900/50"
                >
                  Globe
                </button>
                <button
                  type="button"
                  onClick={() => navigateWithContext("packet-intelligence", { nodeId: node.id })}
                  className="rounded border border-indigo-500/40 bg-indigo-950/50 px-2 py-1 font-mono text-[10px] text-indigo-200 hover:bg-indigo-900/50"
                >
                  Packets
                </button>
                <button
                  type="button"
                  onClick={() => navigateWithContext("performance-laboratory", { nodeId: node.id })}
                  className="rounded border border-emerald-500/40 bg-emerald-950/50 px-2 py-1 font-mono text-[10px] text-emerald-200 hover:bg-emerald-900/50"
                >
                  Performance
                </button>
              </div>
              <div>
                <div className="mb-1 font-mono text-[10px] uppercase tracking-wider text-slate-500">
                  Validated Protocol Config
                </div>
                <pre className="max-h-64 overflow-auto rounded border border-slate-800 bg-onyx-bg p-3 font-mono text-[11px] text-cyan-200">
                  {JSON.stringify(node.config ?? {}, null, 2)}
                </pre>
              </div>
            </div>
          );
        })()}
      </div>
    </aside>
  );
}
