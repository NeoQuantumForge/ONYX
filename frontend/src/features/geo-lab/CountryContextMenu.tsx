import { useMemo, useState } from "react";
import {
  Activity,
  ExternalLink,
  FileSearch,
  FlaskConical,
  Link2,
  Plus,
  Radio,
  ShieldAlert,
  Trash2,
  X,
} from "lucide-react";
import { useOperatorAuth } from "../../hooks/useOperatorAuth";
import {
  nodeMatchesCountry,
  normalizeCountryCode,
  resolveActiveTopologyGraph,
  resolveNodeCountryCode,
} from "./countryMatch";
import { useGeoStore } from "../../stores/geoStore";
import { useTopologyStore } from "../../stores/topologyStore";
import { useUiStore } from "../../stores/uiStore";
import type {
  BypassMethod,
  CensorshipMode,
  LinkMedium,
  NodeKind,
} from "../../types/api";
import { NODE_KIND_META, defaultLinkConditions, nextUniqueNodeName } from "../topology-editor";

export interface CountryContextMenuState {
  countryCode: string;
  countryName: string;
  lat: number;
  lon: number;
  x: number;
  y: number;
}

interface CountryContextMenuProps {
  menu: CountryContextMenuState;
  onClose: () => void;
  onNotify?: (msg: string) => void;
}

const QUICK_ROLES: { kind: NodeKind; label: string }[] = [
  { kind: "guard_relay", label: "Guard Relay" },
  { kind: "middle_relay", label: "Middle Relay" },
  { kind: "exit_relay", label: "Exit Relay" },
  { kind: "tor_client", label: "Tor Client" },
  { kind: "bridge", label: "obfs4 Bridge" },
  { kind: "onion_service", label: "Onion Service" },
  { kind: "directory_authority", label: "Dir Authority" },
  { kind: "server", label: "Dest Server" },
  { kind: "adversary", label: "Adversary" },
];

const LINK_MEDIUM_OPTIONS: { value: LinkMedium; label: string }[] = [
  { value: "subsea_fiber", label: "Submarine Cable" },
  { value: "leo_satellite", label: "LEO Satellite" },
  { value: "meo_satellite", label: "MEO Satellite" },
  { value: "geo_satellite", label: "GEO Satellite" },
  { value: "terrestrial_fiber", label: "Terrestrial Fiber" },
  { value: "bridge_relay", label: "Bridge / Relay Link" },
];

export function CountryContextMenu({ menu, onClose, onNotify }: CountryContextMenuProps) {
  const { ensureAuthorized } = useOperatorAuth();
  const activeTopology = useTopologyStore((s) => s.activeTopology);
  const activeTopologyId = useTopologyStore((s) => s.activeTopologyId);
  const nodesMap = useTopologyStore((s) => s.nodes);
  const linksMap = useTopologyStore((s) => s.links);
  const addNode = useTopologyStore((s) => s.addNode);
  const deleteNode = useTopologyStore((s) => s.deleteNode);
  const addLink = useTopologyStore((s) => s.addLink);
  const loadTopology = useTopologyStore((s) => s.loadTopology);

  const countries = useGeoStore((s) => s.countries);
  const geoNodes = useGeoStore((s) => s.nodes);
  const linkPhysics = useGeoStore((s) => s.linkPhysics);
  const censorship = useGeoStore((s) => s.censorship);
  const pinNodeCountry = useGeoStore((s) => s.pinNodeCountry);
  const setCountryCensorship = useGeoStore((s) => s.setCountryCensorship);
  const setCountryBypass = useGeoStore((s) => s.setCountryBypass);
  const loadGeoState = useGeoStore((s) => s.loadGeoState);

  const openCountryDossier = useUiStore((s) => s.openCountryDossier);
  const navigateWithContext = useUiStore((s) => s.navigateWithContext);

  const [selectedRole, setSelectedRole] = useState<NodeKind>("guard_relay");
  const [linkSourceId, setLinkSourceId] = useState("");
  const [linkTargetId, setLinkTargetId] = useState("");
  const [linkMedium, setLinkMedium] = useState<LinkMedium>("subsea_fiber");
  const [busy, setBusy] = useState(false);

  const normalizedMenuCc = useMemo(
    () => normalizeCountryCode(menu.countryCode, countries),
    [menu.countryCode, countries]
  );

  const activeGraph = useMemo(
    () => resolveActiveTopologyGraph(activeTopology, nodesMap, linksMap, geoNodes, linkPhysics),
    [activeTopology, nodesMap, linksMap, geoNodes, linkPhysics]
  );
  const allNodes = activeGraph.nodes;
  const countryNodes = useMemo(
    () => allNodes.filter((n) => nodeMatchesCountry(n, normalizedMenuCc, geoNodes, countries)),
    [allNodes, geoNodes, countries, normalizedMenuCc]
  );

  const censorState = censorship[normalizedMenuCc] ?? censorship[menu.countryCode];
  const currentCensorMode: CensorshipMode = censorState?.mode ?? "off";
  const currentBypass: BypassMethod = censorState?.bypass_method ?? "none";

  // Keep menu inside viewport bounds
  const clampedX = typeof window !== "undefined" ? Math.min(menu.x, window.innerWidth - 320) : menu.x;
  const clampedY = typeof window !== "undefined" ? Math.min(menu.y, window.innerHeight - 460) : menu.y;

  const handleAddNodeInCountry = async () => {
    if (!activeTopologyId || !ensureAuthorized()) return;
    setBusy(true);
    try {
      const name = nextUniqueNodeName(
        selectedRole,
        allNodes.map((n) => n.name)
      );
      const idx = allNodes.length;
      const created = await addNode({
        name,
        kind: selectedRole,
        execution: NODE_KIND_META[selectedRole].defaultExecution,
        config: {
          country_code: menu.countryCode,
          ...(selectedRole === "bridge" ? { transport: "obfs4" } : {}),
        },
        layout: {
          architect: [120 + (idx % 5) * 200, 90 + Math.floor(idx / 5) * 130],
          globe: { lat: menu.lat, lon: menu.lon, basis: "declared" },
        },
      });
      if (created) {
        await pinNodeCountry(activeTopologyId, created.id, menu.countryCode).catch(() => undefined);
        await loadTopology(activeTopologyId);
        await loadGeoState(activeTopologyId);
        onNotify?.(`Added ${created.name} (${selectedRole}) in ${menu.countryName} (${menu.countryCode}).`);
        onClose();
      }
    } finally {
      setBusy(false);
    }
  };

  const handleCreateTypedLink = async () => {
    if (!activeTopologyId || !ensureAuthorized()) return;
    const src = linkSourceId || countryNodes[0]?.id || "";
    const dst = linkTargetId;
    if (!src || !dst || src === dst) return;
    setBusy(true);
    try {
      const created = await addLink({
        a: src,
        b: dst,
        kind: "wan",
        conditions: {
          ...defaultLinkConditions(),
          delay_ms:
            linkMedium === "leo_satellite"
              ? 35
              : linkMedium === "meo_satellite"
                ? 135
                : linkMedium === "geo_satellite"
                  ? 575
                  : linkMedium === "subsea_fiber"
                    ? 48
                    : 12,
          jitter_ms: linkMedium.includes("satellite") ? 6 : 1.5,
          medium: linkMedium,
        },
      });
      if (created) {
        await loadGeoState(activeTopologyId);
        onNotify?.(`Created ${linkMedium.replace("_", " ")} link between ${nodesMap[src]?.name ?? src} ↔ ${nodesMap[dst]?.name ?? dst}.`);
        onClose();
      }
    } finally {
      setBusy(false);
    }
  };

  const handleRemoveNode = async (nodeId: string) => {
    if (!activeTopologyId || !ensureAuthorized()) return;
    setBusy(true);
    try {
      const ok = await deleteNode(nodeId);
      if (ok) {
        await loadGeoState(activeTopologyId);
        onNotify?.(`Removed node from ${menu.countryName}.`);
      }
    } finally {
      setBusy(false);
    }
  };

  return (
    <div
      data-testid="globe-country-context-menu"
      style={{ left: Math.max(12, clampedX), top: Math.max(12, clampedY) }}
      className="fixed z-50 w-[308px] rounded-lg border border-cyan-500/60 bg-slate-950/95 p-3 font-mono text-[11px] text-slate-200 shadow-2xl shadow-black/80 backdrop-blur-md"
      onContextMenu={(e) => e.preventDefault()}
    >
      <div className="mb-2 flex items-start justify-between gap-2 border-b border-slate-800 pb-2">
        <div>
          <div className="flex items-center gap-1.5 text-xs font-bold text-cyan-200">
            <span className="rounded bg-cyan-950 px-1.5 py-0.5 text-[10px] text-cyan-300">
              {menu.countryCode}
            </span>
            <span>{menu.countryName}</span>
          </div>
          <div className="mt-0.5 text-[10px] text-slate-400">
            {menu.lat.toFixed(2)}°, {menu.lon.toFixed(2)}° · {countryNodes.length} node(s) here
          </div>
        </div>
        <button
          type="button"
          onClick={onClose}
          className="rounded p-1 text-slate-400 hover:bg-slate-800 hover:text-slate-100"
        >
          <X className="h-3.5 w-3.5" />
        </button>
      </div>

      {/* Primary Dossier Button */}
      <button
        type="button"
        data-testid="country-ctx-open-dossier"
        onClick={() => {
          openCountryDossier(menu.countryCode);
          onClose();
        }}
        className="mb-2.5 flex w-full items-center justify-center gap-1.5 rounded border border-cyan-500/60 bg-cyan-950/60 px-2.5 py-1.5 text-[11px] font-semibold text-cyan-200 hover:bg-cyan-900/60"
      >
        <FileSearch className="h-3.5 w-3.5" />
        Open Country Network Dossier
      </button>

      {/* Add Node Directly in Country */}
      <div className="mb-2.5 space-y-1.5 rounded border border-slate-800 bg-slate-900/70 p-2">
        <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
          Add Node in {menu.countryCode}
        </div>
        <div className="flex items-center gap-1.5">
          <select
            aria-label="Node Role"
            value={selectedRole}
            onChange={(e) => setSelectedRole(e.target.value as NodeKind)}
            className="min-w-0 flex-1 rounded border border-slate-700 bg-slate-950 px-2 py-1 text-[11px] text-slate-100"
          >
            {QUICK_ROLES.map((r) => (
              <option key={r.kind} value={r.kind}>
                {r.label}
              </option>
            ))}
          </select>
          <button
            type="button"
            disabled={busy || !activeTopologyId}
            onClick={() => void handleAddNodeInCountry()}
            className="inline-flex items-center gap-1 rounded border border-emerald-600/70 bg-emerald-950/60 px-2 py-1 text-[11px] font-semibold text-emerald-200 hover:bg-emerald-900/60 disabled:opacity-40"
          >
            <Plus className="h-3 w-3" />
            Add
          </button>
        </div>
      </div>

      {/* Create Typed Link (Submarine / Satellite / Fiber / Bridge) */}
      {allNodes.length >= 2 && (
        <div className="mb-2.5 space-y-1.5 rounded border border-slate-800 bg-slate-900/70 p-2">
          <div className="flex items-center gap-1 text-[10px] font-semibold uppercase tracking-wider text-slate-400">
            <Link2 className="h-3 w-3 text-cyan-400" />
            Add Link / Medium
          </div>
          <div className="grid grid-cols-2 gap-1">
            <select
              aria-label="Source Node"
              value={linkSourceId || countryNodes[0]?.id || ""}
              onChange={(e) => setLinkSourceId(e.target.value)}
              className="rounded border border-slate-700 bg-slate-950 px-1.5 py-1 text-[10px] text-slate-100"
            >
              <option value="">From…</option>
              {allNodes.map((n) => (
                <option key={n.id} value={n.id}>
                  {n.name} ({resolveNodeCountryCode(n, geoNodes, countries) || "—"})
                </option>
              ))}
            </select>
            <select
              aria-label="Target Node"
              value={linkTargetId}
              onChange={(e) => setLinkTargetId(e.target.value)}
              className="rounded border border-slate-700 bg-slate-950 px-1.5 py-1 text-[10px] text-slate-100"
            >
              <option value="">To…</option>
              {allNodes.map((n) => (
                <option key={n.id} value={n.id}>
                  {n.name} ({resolveNodeCountryCode(n, geoNodes, countries) || "—"})
                </option>
              ))}
            </select>
          </div>
          <div className="flex items-center gap-1.5">
            <select
              aria-label="Link Type"
              value={linkMedium}
              onChange={(e) => setLinkMedium(e.target.value as LinkMedium)}
              className="min-w-0 flex-1 rounded border border-slate-700 bg-slate-950 px-1.5 py-1 text-[10px] text-slate-100"
            >
              {LINK_MEDIUM_OPTIONS.map((m) => (
                <option key={m.value} value={m.value}>
                  {m.label}
                </option>
              ))}
            </select>
            <button
              type="button"
              disabled={busy || !linkTargetId}
              onClick={() => void handleCreateTypedLink()}
              className="rounded border border-cyan-600/70 bg-cyan-950/60 px-2 py-1 text-[10px] font-semibold text-cyan-200 hover:bg-cyan-900/60 disabled:opacity-40"
            >
              Connect
            </button>
          </div>
        </div>
      )}

      {/* Existing Nodes in Country (Quick Configure / Remove) */}
      {countryNodes.length > 0 && (
        <div className="mb-2.5 max-h-24 space-y-1 overflow-y-auto rounded border border-slate-800 bg-slate-900/70 p-2">
          <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
            Nodes in {menu.countryCode}
          </div>
          {countryNodes.map((n) => (
            <div key={n.id} className="flex items-center justify-between gap-1 text-[10px]">
              <button
                type="button"
                onClick={() => {
                  navigateWithContext("network-architect", {
                    nodeId: n.id,
                    countryCode: menu.countryCode,
                  });
                  onClose();
                }}
                className="truncate text-left text-cyan-300 hover:underline"
              >
                {n.name} ({n.kind})
              </button>
              <button
                type="button"
                disabled={busy}
                title={`Remove ${n.name}`}
                onClick={() => void handleRemoveNode(n.id)}
                className="rounded p-0.5 text-rose-400 hover:bg-rose-950/70"
              >
                <Trash2 className="h-3 w-3" />
              </button>
            </div>
          ))}
        </div>
      )}

      {/* Quick Censorship & Bypass Toggle */}
      <div className="mb-2.5 grid grid-cols-2 gap-1.5 rounded border border-slate-800 bg-slate-900/70 p-2">
        <label className="block">
          <span className="text-[9px] uppercase text-slate-400">Firewall / DPI</span>
          <select
            value={currentCensorMode}
            onChange={(e) => {
              if (!ensureAuthorized()) return;
              void setCountryCensorship(
                menu.countryCode,
                e.target.value as CensorshipMode,
                activeTopologyId
              );
            }}
            className="mt-0.5 w-full rounded border border-slate-700 bg-slate-950 px-1.5 py-1 text-[10px] text-slate-100"
          >
            <option value="off">Open</option>
            <option value="dpi_tor_block">DPI Tor Block</option>
            <option value="full_blackout">Full Blackout</option>
          </select>
        </label>
        <label className="block">
          <span className="text-[9px] uppercase text-slate-400">PT Bypass</span>
          <select
            value={currentBypass}
            onChange={(e) => {
              if (!ensureAuthorized()) return;
              void setCountryBypass(
                menu.countryCode,
                e.target.value as BypassMethod,
                activeTopologyId
              );
            }}
            className="mt-0.5 w-full rounded border border-slate-700 bg-slate-950 px-1.5 py-1 text-[10px] text-slate-100"
          >
            <option value="none">None</option>
            <option value="obfs4_bridge">obfs4 Bridge</option>
            <option value="webtunnel">WebTunnel</option>
            <option value="satellite_bridge">Satellite Bridge</option>
          </select>
        </label>
      </div>

      {/* Deep Links */}
      <div className="grid grid-cols-2 gap-1">
        <button
          type="button"
          onClick={() => {
            navigateWithContext("network-architect", {
              countryCode: menu.countryCode,
              nodeId: countryNodes[0]?.id ?? null,
            });
            onClose();
          }}
          className="inline-flex items-center justify-center gap-1 rounded border border-slate-700 bg-slate-900 px-2 py-1 text-[10px] text-slate-200 hover:border-cyan-500/60 hover:text-cyan-200"
        >
          <ExternalLink className="h-3 w-3" />
          Architect
        </button>
        <button
          type="button"
          onClick={() => {
            navigateWithContext("experiment-builder", {
              countryCode: menu.countryCode,
              experimentTab: "comparisons",
            });
            onClose();
          }}
          className="inline-flex items-center justify-center gap-1 rounded border border-slate-700 bg-slate-900 px-2 py-1 text-[10px] text-slate-200 hover:border-indigo-500/60 hover:text-indigo-200"
        >
          <FlaskConical className="h-3 w-3" />
          Run Compare
        </button>
        <button
          type="button"
          onClick={() => {
            navigateWithContext("performance-laboratory", {
              countryCode: menu.countryCode,
              nodeId: countryNodes[0]?.id ?? null,
            });
            onClose();
          }}
          className="inline-flex items-center justify-center gap-1 rounded border border-slate-700 bg-slate-900 px-2 py-1 text-[10px] text-slate-200 hover:border-emerald-500/60 hover:text-emerald-200"
        >
          <Activity className="h-3 w-3" />
          Perf Lab
        </button>
        <button
          type="button"
          onClick={() => {
            navigateWithContext("attack-laboratory", {
              countryCode: menu.countryCode,
              nodeId: countryNodes[0]?.id ?? null,
            });
            onClose();
          }}
          className="inline-flex items-center justify-center gap-1 rounded border border-slate-700 bg-slate-900 px-2 py-1 text-[10px] text-slate-200 hover:border-rose-500/60 hover:text-rose-200"
        >
          <ShieldAlert className="h-3 w-3" />
          Attack Lab
        </button>
        <button
          type="button"
          onClick={() => {
            navigateWithContext("tunnel-observatory", {
              countryCode: menu.countryCode,
              nodeId: countryNodes[0]?.id ?? null,
            });
            onClose();
          }}
          className="col-span-2 inline-flex items-center justify-center gap-1 rounded border border-slate-700 bg-slate-900 px-2 py-1 text-[10px] text-slate-200 hover:border-amber-500/60 hover:text-amber-200"
        >
          <Radio className="h-3 w-3" />
          Tunnel Observatory &amp; Active Transports
        </button>
      </div>
    </div>
  );
}
