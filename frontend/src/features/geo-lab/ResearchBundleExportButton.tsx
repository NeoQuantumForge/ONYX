import { Archive, CheckCircle2, Download, Loader2 } from "lucide-react";
import { useGeoStore } from "../../stores/geoStore";
import { useSystemStore } from "../../stores/systemStore";
import { useTopologyStore } from "../../stores/topologyStore";
import { useUiStore } from "../../stores/uiStore";

export interface ResearchBundleExportButtonProps {
  variant: "dock" | "mini-hud" | "packet-intelligence" | "reports";
  compact?: boolean;
}

function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KiB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MiB`;
}

export function ResearchBundleExportButton({
  variant,
  compact = false,
}: ResearchBundleExportButtonProps) {
  const auth = useSystemStore((s) => s.auth);
  const setAuthModalOpen = useUiStore((s) => s.setAuthModalOpen);
  const activeTopologyId = useTopologyStore((s) => s.activeTopologyId);

  const exportingBundle = useGeoStore((s) => s.exportingBundle);
  const lastResearchBundle = useGeoStore((s) => s.lastResearchBundle);
  const exportResearchBundle = useGeoStore((s) => s.exportResearchBundle);

  const handleExport = () => {
    if (!auth?.authenticated && auth?.auth_mode !== "local") {
      setAuthModalOpen(true);
      return;
    }
    void exportResearchBundle(activeTopologyId, true);
  };

  if (variant === "mini-hud") {
    return (
      <div
        data-testid="research-bundle-export-mini-hud"
        className="space-y-1 font-mono text-[10px]"
      >
        <button
          type="button"
          disabled={exportingBundle}
          data-testid="export-research-bundle-btn-mini-hud"
          onClick={handleExport}
          className="flex w-full items-center justify-center gap-1.5 rounded border border-cyan-600/80 bg-cyan-950/70 px-2 py-1 text-[10px] font-semibold text-cyan-100 hover:bg-cyan-900/70 disabled:opacity-50"
        >
          {exportingBundle ? (
            <Loader2 className="h-3 w-3 animate-spin" />
          ) : (
            <Archive className="h-3 w-3" />
          )}
          <span>Export Wireshark + Research Bundle</span>
        </button>
        {lastResearchBundle && (
          <div className="flex items-center justify-between text-[9px] text-emerald-300">
            <span className="truncate">
              {lastResearchBundle.filename} ({formatSize(lastResearchBundle.size_bytes)})
            </span>
            <a
              href={lastResearchBundle.download_url}
              download={lastResearchBundle.filename}
              className="ml-1 inline-flex shrink-0 items-center gap-0.5 text-cyan-300 underline"
            >
              <Download className="h-2.5 w-2.5" />
              ZIP
            </a>
          </div>
        )}
      </div>
    );
  }

  return (
    <div
      data-testid={`research-bundle-export-${variant}`}
      className="flex flex-wrap items-center gap-2 font-mono text-[11px]"
    >
      <button
        type="button"
        disabled={exportingBundle}
        data-testid={`export-research-bundle-btn-${variant}`}
        onClick={handleExport}
        className={`inline-flex items-center gap-1.5 rounded border border-cyan-500/80 bg-cyan-950/75 font-semibold text-cyan-100 transition hover:bg-cyan-900/70 disabled:opacity-50 ${
          compact ? "px-2.5 py-1 text-[10px]" : "px-3 py-1.5 text-xs"
        }`}
      >
        {exportingBundle ? (
          <Loader2 className="h-3.5 w-3.5 animate-spin" />
        ) : (
          <Archive className="h-3.5 w-3.5" />
        )}
        <span>Export Wireshark + Research Bundle</span>
      </button>

      {lastResearchBundle && (
        <div
          data-testid={`research-bundle-status-${variant}`}
          className="inline-flex flex-wrap items-center gap-1.5 rounded border border-emerald-700/70 bg-emerald-950/45 px-2 py-1 text-[10px] text-emerald-200"
        >
          <CheckCircle2 className="h-3 w-3 text-emerald-400" />
          <span>
            {lastResearchBundle.pcapng_files.length} `.pcapng` + Wireshark profile +{" "}
            <code>reproduce_onyxs_results.ipynb</code> ({formatSize(lastResearchBundle.size_bytes)})
          </span>
          <span className="text-slate-400">
            SHA-256: <code>{lastResearchBundle.sha256.slice(0, 12)}…</code>
          </span>
          <a
            href={lastResearchBundle.download_url}
            download={lastResearchBundle.filename}
            className="inline-flex items-center gap-0.5 rounded border border-cyan-600/60 bg-cyan-950/60 px-1.5 py-0.5 text-[9px] text-cyan-200 hover:bg-cyan-900"
          >
            <Download className="h-2.5 w-2.5" />
            Download .zip
          </a>
        </div>
      )}
    </div>
  );
}
