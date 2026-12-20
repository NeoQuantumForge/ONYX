import { useEffect, useState } from "react";
import { CheckCircle2, ExternalLink, Loader2, Play, Sparkles } from "lucide-react";
import { useOperatorAuth } from "../../hooks/useOperatorAuth";
import { onyxApi } from "../../services/api";
import { useExperimentStore } from "../../stores/experimentStore";
import { useGeoStore } from "../../stores/geoStore";
import { emitLabMutation } from "../../stores/labMutationBus";
import { useTopologyStore } from "../../stores/topologyStore";
import { useTorStore } from "../../stores/torStore";
import { useUiStore } from "../../stores/uiStore";
import type { SectionId, ShowcaseScenarioItem, ShowcaseScenarioRunResponse } from "../../types/api";

interface UnifiedScenarioRunnerProps {
  compact?: boolean;
  onScenarioExecuted?: (result: ShowcaseScenarioRunResponse) => void;
}

const MODULE_LABELS: Partial<Record<SectionId, string>> = {
  "globe-mode": "Globe",
  "network-architect": "Architect",
  "circuit-explorer": "Circuits",
  "protocol-laboratory": "Protocols",
  "tunnel-observatory": "Tunnels",
  "attack-laboratory": "Attacks",
  "defence-laboratory": "Defences",
  "packet-intelligence": "Packets",
  "traffic-research": "Research",
  "performance-laboratory": "Performance",
  "experiment-builder": "Experiments",
  "tor-infrastructure": "Tor Infra",
};

/**
 * Unified one-click Curated Scenario Runner accessible from Globe Mode,
 * Network Architect, and Experiment Builder. Automatically loads the matching
 * topology, applies scenario faults/protocols/datasets, and syncs every module.
 */
export function UnifiedScenarioRunner({
  compact = false,
  onScenarioExecuted,
}: UnifiedScenarioRunnerProps) {
  const { ensureAuthorized } = useOperatorAuth();
  const loadTopologyList = useTopologyStore((s) => s.loadTopologyList);
  const loadTopology = useTopologyStore((s) => s.loadTopology);
  const loadGeoState = useGeoStore((s) => s.loadGeoState);
  const focusCamera = useGeoStore((s) => s.focusCamera);
  const refreshLiveTorState = useTorStore((s) => s.refreshLiveTorState);
  const setActiveExperiment = useExperimentStore((s) => s.setActiveExperiment);
  const selectedScenarioId = useUiStore((s) => s.selectedScenarioId);
  const setSelectedScenarioId = useUiStore((s) => s.setSelectedScenarioId);
  const navigateWithContext = useUiStore((s) => s.navigateWithContext);

  const [scenarios, setScenarios] = useState<ShowcaseScenarioItem[]>([]);
  const [runningId, setRunningId] = useState<string | null>(null);
  const [lastResult, setLastResult] = useState<ShowcaseScenarioRunResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [categoryFilter, setCategoryFilter] = useState<string>("All");

  useEffect(() => {
    void onyxApi
      .listShowcaseScenarios()
      .then((res) => setScenarios(res.scenarios ?? []))
      .catch(() => undefined);
  }, []);

  const categories = ["All", ...Array.from(new Set(scenarios.map((s) => s.category)))];
  const visibleScenarios =
    categoryFilter === "All"
      ? scenarios
      : scenarios.filter((s) => s.category === categoryFilter);

  const handleRun = async (scenario: ShowcaseScenarioItem) => {
    if (!ensureAuthorized()) return;
    setRunningId(scenario.id);
    setError(null);
    try {
      const result = await onyxApi.runShowcaseScenario(scenario.id);
      setLastResult(result);
      setSelectedScenarioId(scenario.id);
      setActiveExperiment(scenario.id, scenario.title);
      await loadTopologyList(false);
      await loadTopology(result.topology_id);
      await loadGeoState(result.topology_id);
      void refreshLiveTorState();
      if (scenario.camera_focus) {
        focusCamera(scenario.camera_focus.lat, scenario.camera_focus.lon, scenario.title);
      }
      emitLabMutation({
        source: "showcase",
        action: scenario.id,
        target: scenario.title,
        topologyId: result.topology_id,
      });
      onScenarioExecuted?.(result);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to run scenario");
    } finally {
      setRunningId(null);
    }
  };

  return (
    <div
      data-testid="unified-scenario-runner"
      className="space-y-2.5 rounded-lg border border-cyan-500/40 bg-onyx-panel/90 p-3 font-mono text-xs"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-1.5">
          <Sparkles className="h-4 w-4 text-cyan-300" />
          <span className="font-semibold uppercase tracking-wider text-cyan-200">
            One-Click Curated Scenarios &amp; Pre-Loaded Datasets
          </span>
          <span className="rounded bg-cyan-950/80 px-1.5 py-0.5 text-[10px] text-cyan-300">
            {scenarios.length} ready
          </span>
        </div>
        <div className="flex flex-wrap gap-1">
          {categories.map((cat) => (
            <button
              key={cat}
              type="button"
              onClick={() => setCategoryFilter(cat)}
              className={`rounded border px-2 py-0.5 text-[10px] transition ${
                categoryFilter === cat
                  ? "border-cyan-400 bg-cyan-950/80 text-cyan-200"
                  : "border-slate-700 bg-slate-900 text-slate-400 hover:text-slate-200"
              }`}
            >
              {cat}
            </button>
          ))}
        </div>
      </div>

      {error && (
        <div className="rounded border border-rose-700/70 bg-rose-950/60 px-2.5 py-1.5 text-[11px] text-rose-200">
          {error}
        </div>
      )}

      {lastResult && (
        <div
          data-testid="scenario-runner-last-result"
          className="flex flex-wrap items-center justify-between gap-2 rounded border border-emerald-600/60 bg-emerald-950/40 px-2.5 py-1.5 text-[11px] text-emerald-200"
        >
          <div className="flex items-center gap-1.5">
            <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-emerald-400" />
            <span>
              <strong>{lastResult.scenario.title}</strong> loaded &amp; synced ({lastResult.actions.length} step(s), availability {lastResult.impact_summary.availability_score_pct}%)
            </span>
          </div>
          <div className="flex flex-wrap items-center gap-1">
            {lastResult.scenario.target_modules.map((mod) => (
              <button
                key={mod}
                type="button"
                onClick={() =>
                  navigateWithContext(mod, { scenarioId: lastResult.scenario.id })
                }
                className="inline-flex items-center gap-1 rounded border border-emerald-500/50 bg-emerald-950/80 px-2 py-0.5 text-[10px] text-emerald-200 hover:bg-emerald-900/70"
              >
                <ExternalLink className="h-2.5 w-2.5" />
                {MODULE_LABELS[mod] ?? mod}
              </button>
            ))}
          </div>
        </div>
      )}

      <div
        className={`grid gap-2 ${
          compact ? "grid-cols-1 sm:grid-cols-2 lg:grid-cols-4" : "grid-cols-1 md:grid-cols-2 xl:grid-cols-4"
        }`}
      >
        {visibleScenarios.map((sc) => {
          const isRunning = runningId === sc.id;
          const isSelected = selectedScenarioId === sc.id;
          return (
            <div
              key={sc.id}
              data-testid={`showcase-card-${sc.id}`}
              className={`flex flex-col justify-between gap-2 rounded border p-2.5 transition ${
                isSelected
                  ? "border-cyan-400/80 bg-cyan-950/30"
                  : "border-slate-800 bg-onyx-bg/85 hover:border-cyan-700/60"
              }`}
            >
              <div>
                <div className="flex items-center justify-between gap-1">
                  <span className="text-[9px] uppercase tracking-wider text-cyan-400">
                    {sc.category}
                  </span>
                  <span className="text-[9px] text-slate-500">
                    {sc.countries.join("·")}
                  </span>
                </div>
                <div className="mt-1 text-[11px] font-semibold text-slate-100">{sc.title}</div>
                <p className="mt-1 line-clamp-2 font-sans text-[11px] leading-snug text-slate-400">
                  {sc.summary}
                </p>
              </div>
              <div className="flex items-center justify-between gap-1.5 pt-1">
                <button
                  type="button"
                  disabled={Boolean(runningId)}
                  data-testid={`run-showcase-${sc.id}`}
                  onClick={() => void handleRun(sc)}
                  className="inline-flex flex-1 items-center justify-center gap-1 rounded border border-cyan-500/70 bg-cyan-950/70 px-2 py-1 text-[10px] font-semibold text-cyan-200 hover:bg-cyan-900/70 disabled:opacity-50"
                >
                  {isRunning ? (
                    <>
                      <Loader2 className="h-3 w-3 animate-spin" />
                      Running…
                    </>
                  ) : (
                    <>
                      <Play className="h-3 w-3" />
                      Launch &amp; Sync
                    </>
                  )}
                </button>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
