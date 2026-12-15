import { useState } from "react";
import { ShieldAlert, Layers, Radio, Cable, X, Crosshair, Power, Lock, Activity } from "lucide-react";
import { ProvenanceBadge } from "../components/ProvenanceBadge";
import type {
  CircuitOnionXRayModel,
  GeoLinkPhysicsModel,
  GeoNodeMetaModel,
  OnionPeelLayerModel,
  SatelliteModel,
  SubmarineCableModel,
} from "../types/api";
import type { RuntimeCircuitRecord } from "../stores/runtimeStore";

export type InspectedGlobeEntity =
  | { kind: "cable"; cable: SubmarineCableModel }
  | { kind: "satellite"; satellite: SatelliteModel }
  | {
      kind: "link";
      linkId: string;
      physics: GeoLinkPhysicsModel | null;
      nodeA: GeoNodeMetaModel | null;
      nodeB: GeoNodeMetaModel | null;
      throughputBps: number;
      circuitXray?: CircuitOnionXRayModel | null;
    }
  | {
      kind: "circuit";
      circuit?: RuntimeCircuitRecord;
      hops?: GeoNodeMetaModel[];
      totalRttMs?: number;
      transportLabel?: string;
      xray?: CircuitOnionXRayModel;
    };

export interface ArcInspectorPopoverProps {
  entity: InspectedGlobeEntity;
  mutating: boolean;
  onClose: () => void;
  onFocus: (lat: number, lon: number) => void;
  onToggleCable: (cableId: string, nextStatus: "operational" | "severed") => void;
  onToggleSatellite: (satId: string, nextStatus: "operational" | "offline") => void;
}

const ONION_LAYERS_STATIC = [
  {
    layer: "Layer 3 (Outer TLS + Guard)",
    color: "border-emerald-500/70 bg-emerald-950/50 text-emerald-200",
    cipher: "TLS 1.3 + AES-128-CTR",
  },
  {
    layer: "Layer 2 (Middle Relay)",
    color: "border-sky-500/70 bg-sky-950/50 text-sky-200",
    cipher: "Tor Relay AES-128-CTR",
  },
  {
    layer: "Layer 1 (Inner Exit / HS)",
    color: "border-amber-500/70 bg-amber-950/50 text-amber-200",
    cipher: "End-to-Exit + App TLS",
  },
];

function layerVisualClasses(layerIndex: number, selected: boolean): string {
  if (layerIndex === 3) {
    return selected
      ? "border-emerald-400 bg-emerald-950/85 text-emerald-100 ring-1 ring-emerald-400/70"
      : "border-emerald-600/60 bg-emerald-950/40 text-emerald-200 hover:border-emerald-400";
  }
  if (layerIndex === 2) {
    return selected
      ? "border-sky-400 bg-sky-950/85 text-sky-100 ring-1 ring-sky-400/70"
      : "border-sky-600/60 bg-sky-950/40 text-sky-200 hover:border-sky-400";
  }
  return selected
    ? "border-amber-400 bg-amber-950/85 text-amber-100 ring-1 ring-amber-400/70"
    : "border-amber-600/60 bg-amber-950/40 text-amber-200 hover:border-amber-400";
}

function riskBadgeClass(risk: OnionPeelLayerModel["jurisdiction_risk_level"]): string {
  switch (risk) {
    case "critical":
      return "border-rose-400 bg-rose-950/90 text-rose-100";
    case "high":
      return "border-rose-600/80 bg-rose-950/70 text-rose-200";
    case "elevated":
      return "border-amber-500/80 bg-amber-950/70 text-amber-200";
    case "moderate":
      return "border-yellow-600/70 bg-yellow-950/60 text-yellow-200";
    default:
      return "border-emerald-600/70 bg-emerald-950/60 text-emerald-200";
  }
}

function OnionPeelXRayView({ xray }: { xray: CircuitOnionXRayModel }) {
  const [selectedLayerIndex, setSelectedLayerIndex] = useState<number>(3);
  const activeLayer =
    xray.layers.find((l) => l.layer_index === selectedLayerIndex) ?? xray.layers[0] ?? null;

  return (
    <div data-testid="onion-peel-xray" className="space-y-2">
      {/* Circuit Summary Header */}
      <div className="flex flex-wrap items-center justify-between gap-1.5 rounded border border-cyan-800/70 bg-slate-950/80 px-2 py-1.5 text-[10px]">
        <div>
          <div className="font-semibold text-cyan-200">
            Circ #{xray.tor_circ_id} · {xray.purpose} ({xray.status})
          </div>
          <div className="text-[9px] text-slate-400">
            Client: {xray.client.name} [{xray.client.country_code} · {xray.client.as_number}]
          </div>
        </div>
        <div className="flex flex-col items-end gap-0.5">
          <ProvenanceBadge mode={xray.mode} />
          <span className="text-[9px] text-amber-300">
            RTT {xray.total_rtt_ms.toFixed(1)} ms · {xray.total_cell_rate_cps.toFixed(1)} cells/s
          </span>
        </div>
      </div>

      {/* Concentric 3-Layer Peel Selector Strip */}
      <div>
        <div className="mb-1 flex items-center justify-between text-[9px] uppercase tracking-wider text-slate-400">
          <span>3-Layer Cryptographic Peel Breakdown</span>
          <span className="text-cyan-300">Click Layer to Peel</span>
        </div>
        <div className="space-y-1">
          {xray.layers.map((layer) => {
            const isSelected = activeLayer?.layer_index === layer.layer_index;
            return (
              <button
                key={`${xray.circuit_id}-L${layer.layer_index}`}
                type="button"
                data-testid={`onion-peel-layer-${layer.layer_index}`}
                onClick={() => setSelectedLayerIndex(layer.layer_index)}
                className={`w-full rounded border px-2 py-1.5 text-left text-[10px] transition ${layerVisualClasses(
                  layer.layer_index,
                  isSelected
                )}`}
              >
                <div className="flex items-center justify-between gap-1">
                  <span className="font-semibold">
                    <Lock className="mr-1 inline h-2.5 w-2.5" />
                    {layer.role} [Layer {layer.layer_index}] · {layer.hop_name}
                  </span>
                  <span
                    className={`rounded border px-1 py-0.5 text-[8px] font-bold uppercase ${riskBadgeClass(
                      layer.jurisdiction_risk_level
                    )}`}
                  >
                    {layer.jurisdiction_bloc.replace("_", " ")} · {layer.jurisdiction_risk_level}
                  </span>
                </div>
                <div className="mt-0.5 flex flex-wrap items-center justify-between gap-1 text-[9px] opacity-90">
                  <span>
                    CircID: <code className="font-bold">{layer.ephemeral_circ_id}</code>
                  </span>
                  <span>
                    {layer.country_code} · {layer.as_number}
                  </span>
                  <span>
                    +{layer.propagation_rtt_ms.toFixed(1)} ms ·{" "}
                    {layer.cell_throughput_cps.toFixed(1)} c/s
                  </span>
                </div>
              </button>
            );
          })}
        </div>
      </div>

      {/* Active Layer Deep Cryptographic Inspection Card */}
      {activeLayer && (
        <div
          data-testid="onion-peel-active-layer-detail"
          className="space-y-1.5 rounded border border-slate-700/80 bg-slate-950/90 p-2 text-[10px]"
        >
          <div className="flex items-center justify-between border-b border-slate-800 pb-1">
            <span className="font-semibold text-cyan-200">{activeLayer.layer_title}</span>
            <span className="text-[9px] text-slate-400">
              Hop {activeLayer.hop_index} of {xray.layers.length}
            </span>
          </div>

          <div className="grid grid-cols-2 gap-1.5 text-[9px]">
            <div>
              <div className="text-slate-500">Ephemeral CircID</div>
              <div className="font-bold text-cyan-300">{activeLayer.ephemeral_circ_id}</div>
            </div>
            <div>
              <div className="text-slate-500">Propagation / Cum. RTT</div>
              <div className="text-amber-300">
                {activeLayer.propagation_rtt_ms.toFixed(1)} ms /{" "}
                {activeLayer.cumulative_rtt_ms.toFixed(1)} ms
              </div>
            </div>
            <div className="col-span-2">
              <div className="text-slate-500">Symmetric Cipher Envelope</div>
              <div className="text-emerald-200">{activeLayer.symmetric_cipher_envelope}</div>
            </div>
            <div>
              <div className="text-slate-500">Key Agreement</div>
              <div className="text-slate-200">{activeLayer.key_agreement}</div>
            </div>
            <div>
              <div className="text-slate-500">512-Byte Cell Throughput</div>
              <div className="inline-flex items-center gap-1 text-emerald-300">
                <Activity className="h-2.5 w-2.5" />
                {activeLayer.cell_throughput_cps.toFixed(1)} cells/s ({activeLayer.throughput_kbps}{" "}
                kbps)
              </div>
            </div>
            <div className="col-span-2 flex items-center justify-between border-t border-slate-800/80 pt-1">
              <span className="text-slate-400">
                AS / Org: {activeLayer.as_number} ({activeLayer.as_org}) ·{" "}
                {activeLayer.country_name}
              </span>
              {activeLayer.padding_machine_active && (
                <span className="rounded border border-violet-500/70 bg-violet-950/70 px-1 py-0.5 text-[8px] font-bold text-violet-200">
                  CIRCPAD ACTIVE
                </span>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

export function ArcInspectorPopover({
  entity,
  mutating,
  onClose,
  onFocus,
  onToggleCable,
  onToggleSatellite,
}: ArcInspectorPopoverProps) {
  return (
    <div
      data-testid="globe-arc-inspector"
      className="pointer-events-auto absolute left-3 top-20 z-20 max-h-[78vh] w-96 overflow-y-auto rounded-lg border border-cyan-500/60 bg-[#070B12]/95 p-3 font-mono text-[11px] text-slate-200 shadow-2xl backdrop-blur-md"
    >
      <div className="mb-2 flex items-start justify-between gap-2 border-b border-slate-800 pb-2">
        <div className="flex items-center gap-1.5 text-cyan-300">
          {entity.kind === "cable" && <Cable className="h-3.5 w-3.5" />}
          {entity.kind === "satellite" && <Radio className="h-3.5 w-3.5" />}
          {(entity.kind === "link" || entity.kind === "circuit") && (
            <Layers className="h-3.5 w-3.5" />
          )}
          <span className="font-semibold uppercase tracking-wider">
            {entity.kind === "cable" && `Subsea Cable · ${entity.cable.name}`}
            {entity.kind === "satellite" &&
              `${entity.satellite.shell} Satellite · ${entity.satellite.name}`}
            {entity.kind === "link" && "Link Telemetry & Onion-Peel X-Ray"}
            {entity.kind === "circuit" &&
              `Cryptographic Onion-Peel X-Ray · ${(
                entity.xray?.circuit_id ??
                entity.circuit?.circuitId ??
                "circuit"
              ).slice(0, 18)}`}
          </span>
        </div>
        <button
          type="button"
          aria-label="Close telemetry popover"
          onClick={onClose}
          className="rounded p-0.5 text-slate-400 hover:bg-slate-800 hover:text-slate-100"
        >
          <X className="h-3.5 w-3.5" />
        </button>
      </div>

      {entity.kind === "cable" && (
        <div className="space-y-2">
          <div className="flex items-center justify-between">
            <span className="text-slate-400">Status</span>
            <span
              className={`rounded border px-1.5 py-0.5 text-[10px] font-bold uppercase ${
                entity.cable.status === "operational"
                  ? "border-emerald-500/60 bg-emerald-950/60 text-emerald-300"
                  : "border-rose-500/80 bg-rose-950/70 text-rose-200"
              }`}
            >
              {entity.cable.status}
            </span>
          </div>
          <div className="grid grid-cols-2 gap-1.5 rounded border border-slate-800 bg-slate-950/60 p-2 text-[10px]">
            <div>
              <div className="text-slate-500">Corridor</div>
              <div className="text-slate-100">{entity.cable.corridor}</div>
            </div>
            <div>
              <div className="text-slate-500">Length</div>
              <div className="text-slate-100">{entity.cable.length_km.toLocaleString()} km</div>
            </div>
            <div>
              <div className="text-slate-500">Base Fiber RTT</div>
              <div className="text-cyan-300">{entity.cable.base_rtt_ms} ms</div>
            </div>
            <div>
              <div className="text-slate-500">Capacity</div>
              <div className="text-slate-100">{entity.cable.capacity_tbps} Tbps</div>
            </div>
          </div>
          <div>
            <div className="mb-1 text-[10px] uppercase text-slate-400">Landing Stations</div>
            <div className="flex flex-wrap gap-1">
              {entity.cable.landing_stations.map((ls) => (
                <span
                  key={`${ls.name}-${ls.country_code}`}
                  className="rounded border border-slate-700 bg-slate-900 px-1.5 py-0.5 text-[10px] text-slate-200"
                >
                  {ls.name} ({ls.country_code})
                </span>
              ))}
            </div>
          </div>
          <div className="flex gap-1.5 pt-1">
            <button
              type="button"
              disabled={mutating}
              onClick={() =>
                onToggleCable(
                  entity.cable.id,
                  entity.cable.status === "operational" ? "severed" : "operational"
                )
              }
              className={`flex-1 rounded border px-2 py-1 text-[10px] font-semibold uppercase disabled:opacity-50 ${
                entity.cable.status === "operational"
                  ? "border-rose-500/80 bg-rose-950/70 text-rose-200 hover:bg-rose-900/70"
                  : "border-emerald-500/80 bg-emerald-950/70 text-emerald-200 hover:bg-emerald-900/70"
              }`}
            >
              <Power className="mr-1 inline h-3 w-3" />
              {entity.cable.status === "operational" ? "Sever Cable (100% Loss)" : "Restore Cable"}
            </button>
            <button
              type="button"
              onClick={() => onFocus(entity.cable.midpoint.lat, entity.cable.midpoint.lon)}
              className="rounded border border-slate-700 bg-slate-900 px-2 py-1 text-[10px] text-slate-200 hover:border-cyan-500"
            >
              <Crosshair className="h-3 w-3" />
            </button>
          </div>
        </div>
      )}

      {entity.kind === "satellite" && (
        <div className="space-y-2">
          <div className="flex items-center justify-between">
            <span className="text-slate-400">Orbital Relay Status</span>
            <span
              className={`rounded border px-1.5 py-0.5 text-[10px] font-bold uppercase ${
                entity.satellite.status === "operational"
                  ? "border-emerald-500/60 bg-emerald-950/60 text-emerald-300"
                  : "border-rose-500/80 bg-rose-950/70 text-rose-200"
              }`}
            >
              {entity.satellite.status}
            </span>
          </div>
          <div className="grid grid-cols-2 gap-1.5 rounded border border-slate-800 bg-slate-950/60 p-2 text-[10px]">
            <div>
              <div className="text-slate-500">Orbital Shell</div>
              <div className="text-cyan-300">{entity.satellite.shell}</div>
            </div>
            <div>
              <div className="text-slate-500">Altitude</div>
              <div className="text-slate-100">
                {entity.satellite.altitude_km.toLocaleString()} km
              </div>
            </div>
            <div>
              <div className="text-slate-500">Propagation RTT</div>
              <div className="text-amber-300">{entity.satellite.rtt_ms} ms</div>
            </div>
            <div>
              <div className="text-slate-500">Handover Jitter</div>
              <div className="text-slate-100">±{entity.satellite.handover_jitter_ms} ms</div>
            </div>
          </div>
          <div className="flex gap-1.5 pt-1">
            <button
              type="button"
              disabled={mutating}
              onClick={() =>
                onToggleSatellite(
                  entity.satellite.id,
                  entity.satellite.status === "operational" ? "offline" : "operational"
                )
              }
              className={`flex-1 rounded border px-2 py-1 text-[10px] font-semibold uppercase disabled:opacity-50 ${
                entity.satellite.status === "operational"
                  ? "border-rose-500/80 bg-rose-950/70 text-rose-200 hover:bg-rose-900/70"
                  : "border-emerald-500/80 bg-emerald-950/70 text-emerald-200 hover:bg-emerald-900/70"
              }`}
            >
              <Power className="mr-1 inline h-3 w-3" />
              {entity.satellite.status === "operational" ? "Disable Satellite" : "Enable Satellite"}
            </button>
            <button
              type="button"
              onClick={() =>
                onFocus(entity.satellite.base_lat_deg, entity.satellite.base_lon_deg)
              }
              className="rounded border border-slate-700 bg-slate-900 px-2 py-1 text-[10px] text-slate-200 hover:border-cyan-500"
            >
              <Crosshair className="h-3 w-3" />
            </button>
          </div>
        </div>
      )}

      {entity.kind === "link" && (
        <div className="space-y-2">
          <div className="flex items-center justify-between gap-2">
            <span className="truncate font-semibold text-slate-100">
              {entity.nodeA?.name ?? entity.physics?.node_a_name ?? "Node A"} ↔{" "}
              {entity.nodeB?.name ?? entity.physics?.node_b_name ?? "Node B"}
            </span>
            <ProvenanceBadge mode={entity.throughputBps > 0 ? "real" : "simulated"} />
          </div>

          {entity.physics && (
            <div className="grid grid-cols-2 gap-1.5 rounded border border-slate-800 bg-slate-950/60 p-2 text-[10px]">
              <div>
                <div className="text-slate-500">Transport Medium</div>
                <div className="text-cyan-300">
                  {entity.physics.transport_medium.replace("_", " ")}
                </div>
              </div>
              <div>
                <div className="text-slate-500">Carrier</div>
                <div className="truncate text-slate-100">
                  {entity.physics.cable_name ?? entity.physics.satellite_name ?? "Terrestrial Fiber"}
                </div>
              </div>
              <div>
                <div className="text-slate-500">Propagation RTT</div>
                <div className="text-amber-300">
                  {entity.physics.rtt_ms} ms ±{entity.physics.jitter_ms} ms
                </div>
              </div>
              <div>
                <div className="text-slate-500">Corridor Distance</div>
                <div className="text-slate-100">
                  {entity.physics.corridor_km.toLocaleString()} km
                </div>
              </div>
              <div>
                <div className="text-slate-500">Live Rate (512B Cells)</div>
                <div className="text-emerald-300">
                  {entity.throughputBps > 0
                    ? `${(entity.throughputBps / 1000).toFixed(1)} kbps (${(
                        entity.throughputBps /
                        8 /
                        512
                      ).toFixed(1)} c/s)`
                    : "Idle / 0 bps"}
                </div>
              </div>
              <div>
                <div className="text-slate-500">Endpoints (AS)</div>
                <div className="truncate text-slate-100">
                  {entity.nodeA?.country_code ?? "?"}/{entity.nodeA?.as_number ?? "AS"} →{" "}
                  {entity.nodeB?.country_code ?? "?"}/{entity.nodeB?.as_number ?? "AS"}
                </div>
              </div>
            </div>
          )}

          {entity.physics?.failover_reason && (
            <div className="rounded border border-amber-600/60 bg-amber-950/50 p-1.5 text-[10px] text-amber-200">
              <ShieldAlert className="mr-1 inline h-3 w-3" />
              {entity.physics.failover_reason}
            </div>
          )}

          {entity.circuitXray ? (
            <OnionPeelXRayView xray={entity.circuitXray} />
          ) : (
            <div>
              <div className="mb-1 text-[10px] uppercase tracking-wider text-slate-400">
                Onion-Peel Encryption Layers
              </div>
              <div className="space-y-1">
                {ONION_LAYERS_STATIC.map((ol) => (
                  <div
                    key={ol.layer}
                    className={`flex items-center justify-between rounded border px-2 py-1 text-[10px] ${ol.color}`}
                  >
                    <span>{ol.layer}</span>
                    <span className="opacity-80">{ol.cipher}</span>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      {entity.kind === "circuit" &&
        (entity.xray ? (
          <OnionPeelXRayView xray={entity.xray} />
        ) : (
          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <span className="text-slate-400">
                {entity.transportLabel ?? "Tor Circuit"} · Est. RTT{" "}
                {(entity.totalRttMs ?? 0).toFixed(1)} ms
              </span>
              <ProvenanceBadge mode="real" />
            </div>
            <div className="space-y-1">
              {(entity.hops ?? []).map((hop, idx) => (
                <div
                  key={`${hop.node_id}-${idx}`}
                  className="flex items-center justify-between rounded border border-slate-800 bg-slate-950/70 px-2 py-1 text-[10px]"
                >
                  <div>
                    <span className="text-cyan-300">Hop {idx + 1}:</span> {hop.name}
                  </div>
                  <div className="text-slate-400">
                    {hop.country_code} · {hop.as_number} ({hop.jurisdiction_bloc.replace("_", " ")})
                  </div>
                </div>
              ))}
            </div>
            <div>
              <div className="mb-1 text-[10px] uppercase tracking-wider text-slate-400">
                Onion-Peel Layer Unwrapping
              </div>
              <div className="space-y-1">
                {ONION_LAYERS_STATIC.map((ol) => (
                  <div
                    key={ol.layer}
                    className={`flex items-center justify-between rounded border px-2 py-1 text-[10px] ${ol.color}`}
                  >
                    <span>{ol.layer}</span>
                    <span className="opacity-80">{ol.cipher}</span>
                  </div>
                ))}
              </div>
            </div>
          </div>
        ))}
    </div>
  );
}
