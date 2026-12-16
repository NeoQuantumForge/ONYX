import { Globe2, Radio, RefreshCw } from "lucide-react";
import { ProvenanceBadge } from "../../components/ProvenanceBadge";
import { useGeoStore } from "../../stores/geoStore";
import { useSystemStore } from "../../stores/systemStore";
import { useUiStore } from "../../stores/uiStore";

export interface LiveWorldToggleProps {
  compact?: boolean;
}

export function LiveWorldToggle({ compact = false }: LiveWorldToggleProps) {
  const auth = useSystemStore((s) => s.auth);
  const setAuthModalOpen = useUiStore((s) => s.setAuthModalOpen);
  const liveWorld = useGeoStore((s) => s.liveWorld);
  const mutating = useGeoStore((s) => s.mutating);
  const toggleLiveWorld = useGeoStore((s) => s.toggleLiveWorld);

  const ensureAuth = () => {
    if (!auth?.authenticated && auth?.auth_mode !== "local") {
      setAuthModalOpen(true);
      return false;
    }
    return true;
  };

  const handleSetEnabled = (enabled: boolean, forceRefresh = false) => {
    if (!ensureAuth()) return;
    void toggleLiveWorld(enabled, forceRefresh);
  };

  const countryCount = Object.keys(liveWorld.country_weights ?? {}).length;

  return (
    <div
      data-testid="live-world-toggle"
      className="inline-flex flex-wrap items-center gap-1.5 rounded border border-onyx-border bg-onyx-bg px-2 py-1 font-mono text-[10px]"
    >
      <span className="inline-flex items-center gap-1 text-slate-400">
        <Globe2 className="h-3 w-3 text-cyan-400" />
        {!compact && <span>Topology Source:</span>}
      </span>
      <div className="inline-flex rounded border border-slate-700 bg-onyx-panel p-0.5">
        <button
          type="button"
          disabled={mutating}
          data-testid="live-world-off-btn"
          aria-pressed={!liveWorld.enabled}
          onClick={() => handleSetEnabled(false)}
          className={`rounded px-2 py-0.5 font-semibold transition disabled:opacity-50 ${
            !liveWorld.enabled
              ? "bg-slate-700 text-slate-100"
              : "text-slate-400 hover:text-slate-200"
          }`}
        >
          Default Demo
        </button>
        <button
          type="button"
          disabled={mutating}
          data-testid="live-world-on-btn"
          aria-pressed={liveWorld.enabled}
          onClick={() => handleSetEnabled(true, false)}
          className={`inline-flex items-center gap-1 rounded px-2 py-0.5 font-semibold transition disabled:opacity-50 ${
            liveWorld.enabled
              ? "bg-emerald-900/90 text-emerald-100 ring-1 ring-emerald-500/60"
              : "text-slate-400 hover:text-emerald-200"
          }`}
        >
          <Radio className="h-2.5 w-2.5" />
          Live World (Tor Onionoo)
        </button>
      </div>

      {liveWorld.enabled ? (
        <div className="inline-flex items-center gap-1.5">
          <span
            data-testid="live-world-status-pill"
            className={`rounded border px-1.5 py-0.5 text-[9px] font-semibold ${
              liveWorld.source === "onionoo_unavailable"
                ? "border-amber-600/70 bg-amber-950/60 text-amber-200"
                : "border-emerald-600/70 bg-emerald-950/60 text-emerald-200"
            }`}
          >
            {liveWorld.source === "onionoo_live"
              ? `LIVE · ${liveWorld.total_relays.toLocaleString()} relays (${countryCount} CC)`
              : liveWorld.source === "onionoo_cached"
                ? `CACHED · ${liveWorld.total_relays.toLocaleString()} relays (${countryCount} CC)`
                : "OFFLINE FALLBACK"}
          </span>
          <ProvenanceBadge mode={liveWorld.mode} />
          <button
            type="button"
            disabled={mutating}
            title="Force refresh live Tor Onionoo snapshot"
            onClick={() => handleSetEnabled(true, true)}
            className="rounded border border-slate-700 p-0.5 text-slate-300 hover:border-cyan-500 hover:text-cyan-200 disabled:opacity-50"
          >
            <RefreshCw className="h-3 w-3" />
          </button>
        </div>
      ) : (
        <span
          data-testid="live-world-status-pill"
          className="text-[9px] text-slate-500"
        >
          OFF · Offline Lab
        </span>
      )}
    </div>
  );
}
