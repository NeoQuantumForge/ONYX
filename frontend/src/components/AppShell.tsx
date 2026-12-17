import { useEffect, useState, type ReactNode } from "react";
import {
  AlertOctagon,
  ChevronDown,
  ChevronUp,
  Columns2,
  Compass,
  Globe2,
  Info,
  KeyRound,
  PanelRight,
  Presentation,
  Radio,
  RefreshCw,
  ShieldAlert,
  WifiOff,
} from "lucide-react";
import { CountryDossierDrawer } from "../features/geo-lab/CountryDossierDrawer";
import { MiniGlobeOverlay, SplitGlobePane } from "../features/geo-lab/MiniGlobeOverlay";
import { useEventStore } from "../stores/eventStore";
import { useExperimentStore } from "../stores/experimentStore";
import { useGeoStore } from "../stores/geoStore";
import { useSystemStore } from "../stores/systemStore";
import { useTopologyStore } from "../stores/topologyStore";
import { useTorStore } from "../stores/torStore";
import { useUiStore } from "../stores/uiStore";
import { InspectorPanel } from "./InspectorPanel";
import { NAV_SECTIONS } from "./navigation";
import { ProvenanceBadge } from "./ProvenanceBadge";

interface AppShellProps {
  children: ReactNode;
  onReconnectNow?: () => void;
}

const GROUPS = [
  "Core & Topology",
  "Tor & Protocols",
  "Security Labs",
  "Packet & Analytics",
  "Operations",
] as const;

export function AppShell({ children, onReconnectNow }: AppShellProps) {
  const activeSection = useUiStore((s) => s.activeSection);
  const setActiveSection = useUiStore((s) => s.setActiveSection);
  const wsStatus = useUiStore((s) => s.wsStatus);
  const wsReconnectAttempt = useUiStore((s) => s.wsReconnectAttempt);
  const authModalOpen = useUiStore((s) => s.authModalOpen);
  const setAuthModalOpen = useUiStore((s) => s.setAuthModalOpen);
  const inspectorOpen = useUiStore((s) => s.inspectorOpen);
  const setInspectorOpen = useUiStore((s) => s.setInspectorOpen);
  const bottomDrawerOpen = useUiStore((s) => s.bottomDrawerOpen);
  const setBottomDrawerOpen = useUiStore((s) => s.setBottomDrawerOpen);
  const selectInspection = useUiStore((s) => s.selectInspection);
  const panicFeedback = useUiStore((s) => s.panicFeedback);
  const setPanicFeedback = useUiStore((s) => s.setPanicFeedback);
  const miniGlobeOpen = useUiStore((s) => s.miniGlobeOpen);
  const toggleMiniGlobe = useUiStore((s) => s.toggleMiniGlobe);
  const globeSplitView = useUiStore((s) => s.globeSplitView);
  const toggleGlobeSplitView = useUiStore((s) => s.toggleGlobeSplitView);
  const zenPresentationMode = useUiStore((s) => s.zenPresentationMode);
  const toggleZenPresentationMode = useUiStore((s) => s.toggleZenPresentationMode);

  const bgpHijackActive = useGeoStore((s) => s.bgpHijack.active);
  const isGlobeMode = activeSection === "globe-mode";
  const splitActive = globeSplitView && !isGlobeMode;

  const events = useEventStore((s) => s.events);
  const lastSeq = useEventStore((s) => s.lastSeq);

  const health = useSystemStore((s) => s.health);
  const auth = useSystemStore((s) => s.auth);
  const errorBanner = useSystemStore((s) => s.errorBanner);
  const setErrorBanner = useSystemStore((s) => s.setErrorBanner);
  const unlockWithToken = useSystemStore((s) => s.unlockWithToken);
  const autoUnlockEnabled = useSystemStore((s) => s.autoUnlockEnabled);
  const savedTokenPresent = useSystemStore((s) => s.savedTokenPresent);
  const clearSavedToken = useSystemStore((s) => s.clearSavedToken);
  const triggerEmergencyStop = useSystemStore((s) => s.triggerEmergencyStop);

  const activeTopologyName = useTopologyStore((s) => s.activeTopologyName);
  const selectedLinkId = useTopologyStore((s) => s.selectedLinkId);
  const nodesMap = useTopologyStore((s) => s.nodes);
  const activeDeploymentId = useTorStore((s) => s.activeDeploymentId);
  const activeExperimentName = useExperimentStore((s) => s.activeExperimentName);
  const selectedCountryCode = useUiStore((s) => s.selectedCountryCode);
  const selectedNodeId = useUiStore((s) => s.selectedNodeId);
  const openCountryDossier = useUiStore((s) => s.openCountryDossier);
  const navigateWithContext = useUiStore((s) => s.navigateWithContext);

  const [tokenInput, setTokenInput] = useState("");
  const [rememberToken, setRememberToken] = useState(autoUnlockEnabled);
  const [authError, setAuthError] = useState<string | null>(null);
  const [panicPending, setPanicPending] = useState(false);
  const [provenanceModalOpen, setProvenanceModalOpen] = useState(false);

  // Global keyboard shortcut 'P' toggles Zen Presentation Mode (ignored while typing in form controls)
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.metaKey || e.ctrlKey || e.altKey) return;
      if (e.key !== "p" && e.key !== "P") return;
      const target = e.target as HTMLElement | null;
      const tag = target?.tagName?.toUpperCase();
      if (
        tag === "INPUT" ||
        tag === "TEXTAREA" ||
        tag === "SELECT" ||
        target?.isContentEditable
      ) {
        return;
      }
      e.preventDefault();
      toggleZenPresentationMode();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [toggleZenPresentationMode]);

  const latestEvent = events[events.length - 1];
  const drawerEvents = events.slice(-25).reverse();
  const isDisconnected = wsStatus === "disconnected" || wsStatus === "reconnecting";

  const isLocalAutoAuth = auth?.auth_mode === "local";

  const handlePanic = async () => {
    if (!auth?.authenticated && !isLocalAutoAuth) {
      setAuthModalOpen(true);
      return;
    }
    setPanicPending(true);
    try {
      await triggerEmergencyStop();
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : "Emergency stop failed");
    } finally {
      setPanicPending(false);
    }
  };

  const handleUnlockSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setAuthError(null);
    try {
      await unlockWithToken(tokenInput, { remember: rememberToken });
      setTokenInput("");
    } catch (err) {
      setAuthError(err instanceof Error ? err.message : "Token exchange failed");
    }
  };

  return (
    <div className="flex h-screen flex-col bg-onyx-bg text-slate-100">
      {/* Top command header */}
      <header className="flex h-14 shrink-0 items-center justify-between gap-3 border-b border-onyx-border bg-onyx-panel px-4">
        <div className="flex min-w-0 items-center gap-3">
          <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded border border-cyan-500/40 bg-cyan-950/60 font-mono text-sm font-bold text-cyan-300">
            OX
          </div>
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <span className="font-mono text-sm font-bold tracking-wider text-slate-100">
                ONYX
              </span>
              <span className="rounded bg-slate-800 px-1.5 py-0.5 font-mono text-[10px] text-slate-300">
                v{health?.version ?? "0.1.0"}
              </span>
            </div>
            <div className="truncate text-[11px] text-slate-400">
              Onion Network eXperimentation &amp; Analysis
            </div>
          </div>

          <div className="ml-2 hidden items-center gap-1.5 border-l border-onyx-border pl-3 font-mono text-[11px] text-slate-400 xl:flex">
            <button
              type="button"
              onClick={() => setActiveSection("network-architect")}
              title="Open active topology in Network Architect"
              className="rounded px-1.5 py-0.5 transition hover:bg-onyx-surface hover:text-cyan-200"
            >
              Topology:{" "}
              <span className="text-slate-200">{activeTopologyName ?? "None loaded"}</span>
            </button>
            <span className="text-slate-600">·</span>
            <button
              type="button"
              onClick={() => setActiveSection("tor-infrastructure")}
              title="Active Tor Deployment status"
              className={`rounded px-1.5 py-0.5 transition ${
                activeDeploymentId
                  ? "bg-emerald-950/60 text-emerald-300 ring-1 ring-emerald-600/40"
                  : "hover:bg-onyx-surface text-slate-400"
              }`}
            >
              {activeDeploymentId ? `Live: ${activeDeploymentId.slice(-6)}` : "No Deploy"}
            </button>
            {selectedCountryCode && (
              <>
                <span className="text-slate-600">·</span>
                <button
                  type="button"
                  onClick={() => openCountryDossier(selectedCountryCode)}
                  title="Open Country Network Dossier"
                  className="rounded border border-cyan-700/60 bg-cyan-950/50 px-1.5 py-0.5 text-[10px] text-cyan-200 hover:bg-cyan-900/60"
                >
                  Country: {selectedCountryCode}
                </button>
              </>
            )}
            {selectedNodeId && nodesMap[selectedNodeId] && (
              <>
                <span className="text-slate-600">·</span>
                <button
                  type="button"
                  onClick={() =>
                    navigateWithContext("network-architect", { nodeId: selectedNodeId })
                  }
                  title="Inspect selected node in Network Architect"
                  className="rounded border border-sky-700/60 bg-sky-950/50 px-1.5 py-0.5 text-[10px] text-sky-200 hover:bg-sky-900/60"
                >
                  Node: {nodesMap[selectedNodeId].name}
                </button>
              </>
            )}
            {selectedLinkId && (
              <>
                <span className="text-slate-600">·</span>
                <button
                  type="button"
                  onClick={() =>
                    navigateWithContext("performance-laboratory", { linkId: selectedLinkId })
                  }
                  title="Inspect selected link in Performance Lab"
                  className="rounded border border-amber-700/60 bg-amber-950/50 px-1.5 py-0.5 text-[10px] text-amber-200 hover:bg-amber-900/60"
                >
                  Link: {selectedLinkId.slice(-6)}
                </button>
              </>
            )}
            {activeExperimentName && (
              <>
                <span className="text-slate-600">·</span>
                <button
                  type="button"
                  onClick={() => setActiveSection("experiment-builder")}
                  title="Open Experiment Builder"
                  className="max-w-[160px] truncate rounded px-1.5 py-0.5 transition hover:bg-onyx-surface hover:text-cyan-200"
                >
                  Run: <span className="text-slate-200">{activeExperimentName}</span>
                </button>
              </>
            )}
          </div>
        </div>

        <div className="flex shrink-0 items-center gap-2.5">
          <div
            data-testid="ws-status-indicator"
            className="hidden items-center gap-2 rounded border border-onyx-border bg-onyx-bg px-2.5 py-1 font-mono text-xs sm:flex"
          >
            <Radio
              className={`h-3.5 w-3.5 ${
                wsStatus === "connected"
                  ? "text-emerald-400"
                  : wsStatus === "connecting" || wsStatus === "reconnecting"
                    ? "text-amber-400"
                    : "text-rose-400"
              }`}
            />
            <span className="uppercase text-slate-300">{wsStatus}</span>
            <span className="text-slate-500">|</span>
            <span className="text-cyan-300">seq #{lastSeq}</span>
          </div>

          <div className="hidden rounded border border-onyx-border bg-onyx-bg px-2.5 py-1 font-mono text-xs uppercase text-slate-300 md:block">
            Profile: <span className="text-cyan-300">{health?.active_profile ?? "—"}</span>
          </div>

          {/* Phase 15: Persistent PiP Mini-Globe, Split-View & Full Globe Controls */}
          <div className="flex items-center gap-1 rounded border border-onyx-border bg-onyx-bg p-0.5 font-mono text-[11px]">
            <button
              type="button"
              data-testid="topbar-mini-globe-toggle"
              aria-pressed={miniGlobeOpen && !isGlobeMode}
              title={
                isGlobeMode
                  ? "PiP paused while Full Globe Mode is active"
                  : "Toggle floating live Mini-Globe PiP overlay"
              }
              onClick={toggleMiniGlobe}
              className={`inline-flex items-center gap-1 rounded px-2 py-0.5 transition ${
                miniGlobeOpen && !isGlobeMode
                  ? "bg-cyan-950/90 text-cyan-200 ring-1 ring-cyan-500/70"
                  : "text-slate-300 hover:bg-onyx-surface"
              }`}
            >
              <Globe2
                className={`h-3.5 w-3.5 ${
                  bgpHijackActive
                    ? "text-rose-400"
                    : miniGlobeOpen && !isGlobeMode
                      ? "text-cyan-300"
                      : "text-slate-400"
                }`}
              />
              <span className="hidden sm:inline">
                Mini-Globe: {miniGlobeOpen && !isGlobeMode ? "ON" : "OFF"}
              </span>
            </button>
            <button
              type="button"
              data-testid="topbar-split-view-toggle"
              aria-pressed={splitActive}
              title="Toggle 50/50 side-by-side Split-View (Live Globe + active module)"
              onClick={() => {
                if (isGlobeMode) {
                  setActiveSection("attack-laboratory");
                }
                toggleGlobeSplitView();
              }}
              className={`inline-flex items-center gap-1 rounded px-2 py-0.5 transition ${
                splitActive
                  ? "bg-indigo-950/90 text-indigo-200 ring-1 ring-indigo-500/70"
                  : "text-slate-300 hover:bg-onyx-surface"
              }`}
            >
              <Columns2 className="h-3.5 w-3.5" />
              <span className="hidden xl:inline">Split-View</span>
            </button>
            <button
              type="button"
              data-testid="topbar-full-globe-btn"
              title="Jump directly to Full Globe Mode (#globe-mode)"
              onClick={() => setActiveSection("globe-mode")}
              className={`inline-flex items-center gap-1 rounded px-2 py-0.5 transition ${
                isGlobeMode
                  ? "bg-emerald-950/80 text-emerald-200 ring-1 ring-emerald-500/60"
                  : "text-slate-300 hover:bg-onyx-surface hover:text-cyan-200"
              }`}
            >
              <Compass className="h-3.5 w-3.5" />
              <span className="hidden xl:inline">Full Globe</span>
            </button>
          </div>

          <button
            type="button"
            data-testid="topbar-zen-mode-toggle"
            aria-pressed={zenPresentationMode}
            title="Toggle Zen Presentation Mode (Shortcut: P) — hides sidebars & debug clutter"
            onClick={toggleZenPresentationMode}
            className={`inline-flex items-center gap-1.5 rounded border px-2.5 py-1 font-mono text-xs transition ${
              zenPresentationMode
                ? "border-amber-400 bg-amber-950/80 text-amber-200 ring-1 ring-amber-500/60"
                : "border-onyx-border bg-onyx-bg text-slate-300 hover:bg-onyx-surface"
            }`}
          >
            <Presentation className="h-3.5 w-3.5" />
            <span className="hidden lg:inline">
              {zenPresentationMode ? "Exit Zen (P)" : "Zen Mode (P)"}
            </span>
          </button>

          <button
            type="button"
            aria-label="About ONYX data provenance"
            onClick={() => setProvenanceModalOpen(true)}
            className="inline-flex items-center gap-1.5 rounded border border-onyx-border bg-onyx-bg px-2.5 py-1 font-mono text-xs text-slate-300 transition hover:bg-onyx-surface"
          >
            <Info className="h-3.5 w-3.5 text-cyan-400" />
            <span className="hidden xl:inline">Data Scope</span>
          </button>

          <button
            type="button"
            aria-label="Toggle right inspector"
            onClick={() => setInspectorOpen(!inspectorOpen)}
            className={`inline-flex items-center gap-1.5 rounded border px-2.5 py-1 font-mono text-xs transition ${
              inspectorOpen
                ? "border-cyan-700/70 bg-cyan-950/60 text-cyan-200"
                : "border-onyx-border bg-onyx-bg text-slate-300 hover:bg-onyx-surface"
            }`}
          >
            <PanelRight className="h-3.5 w-3.5" />
            <span className="hidden lg:inline">Inspector</span>
          </button>

          <button
            type="button"
            data-testid="topbar-auth-status-btn"
            title={
              isLocalAutoAuth
                ? "Local Lab Mode: operator actions enabled automatically (set ONYX_AUTH_MODE=token to require bootstrap tokens)"
                : auth?.authenticated
                  ? "Operator session unlocked"
                  : "Authenticate local operator session"
            }
            onClick={() => {
              if (isLocalAutoAuth) {
                setActiveSection("settings");
              } else {
                setAuthModalOpen(true);
              }
            }}
            className={`inline-flex items-center gap-1.5 rounded border px-2.5 py-1 font-mono text-xs ${
              auth?.authenticated || isLocalAutoAuth
                ? "border-emerald-700/60 bg-emerald-950/60 text-emerald-300"
                : "border-amber-700/60 bg-amber-950/50 text-amber-200"
            }`}
          >
            <KeyRound className="h-3.5 w-3.5" />
            {isLocalAutoAuth ? "Local Lab" : auth?.authenticated ? "Operator" : "Unlock"}
          </button>

          <button
            type="button"
            disabled={panicPending}
            onClick={() => void handlePanic()}
            className="inline-flex items-center gap-1.5 rounded border border-rose-600 bg-rose-950/80 px-3 py-1 font-mono text-xs font-semibold uppercase tracking-wider text-rose-200 transition hover:bg-rose-900 disabled:opacity-50"
          >
            <AlertOctagon className="h-3.5 w-3.5" />
            {panicPending ? "Stopping…" : "Emergency Stop"}
          </button>
        </div>
      </header>

      {/* Live WebSocket disconnected / reconnecting banner */}
      {isDisconnected && (
        <div
          role="alert"
          data-testid="ws-disconnected-banner"
          className="flex flex-wrap items-center justify-between gap-2 border-b border-amber-700/70 bg-amber-950/75 px-4 py-2 text-xs text-amber-200"
        >
          <div className="flex items-center gap-2 font-mono">
            <WifiOff className="h-4 w-4 shrink-0 text-amber-300" />
            <span>
              Backend stream{" "}
              <strong className="uppercase text-amber-100">{wsStatus}</strong>
              {wsReconnectAttempt > 0 ? ` (attempt #${wsReconnectAttempt})` : ""} — live updates
              paused; events will resume automatically from seq #{lastSeq} without duplicates.
            </span>
          </div>
          {onReconnectNow && (
            <button
              type="button"
              onClick={onReconnectNow}
              className="inline-flex items-center gap-1.5 rounded border border-amber-600/70 bg-amber-900/50 px-2.5 py-1 font-mono text-[11px] font-medium text-amber-100 hover:bg-amber-900"
            >
              <RefreshCw className="h-3 w-3" />
              Retry Now
            </button>
          )}
        </div>
      )}

      {/* Emergency Stop confirmation banner */}
      {panicFeedback && (
        <div
          role="status"
          className="flex items-center justify-between border-b border-rose-700/70 bg-rose-950/80 px-4 py-2 text-xs text-rose-100"
        >
          <div className="flex items-center gap-2 font-mono">
            <AlertOctagon className="h-4 w-4 shrink-0 text-rose-300" />
            <span>
              Emergency Stop completed: status={panicFeedback.status}, stopped_jobs=
              {panicFeedback.stoppedJobs}, event seq #{panicFeedback.eventSeq}.
            </span>
          </div>
          <button
            type="button"
            onClick={() => setPanicFeedback(null)}
            className="font-mono text-rose-300 hover:underline"
          >
            Dismiss
          </button>
        </div>
      )}

      {/* General API / control-plane error banner */}
      {errorBanner && (
        <div className="flex items-center justify-between border-b border-rose-800/70 bg-rose-950/70 px-4 py-2 text-xs text-rose-200">
          <div className="flex items-center gap-2 font-mono">
            <ShieldAlert className="h-4 w-4 shrink-0" />
            <span>{errorBanner}</span>
          </div>
          <button
            type="button"
            onClick={() => setErrorBanner(null)}
            className="font-mono text-rose-300 hover:underline"
          >
            Dismiss
          </button>
        </div>
      )}

      {/* Main workspace split: 17-section navigation + active view + collapsible right inspector */}
      <div className="flex min-h-0 flex-1">
        {!zenPresentationMode && (
          <aside
            aria-label="Primary Navigation"
            className="w-60 shrink-0 overflow-y-auto border-r border-onyx-border bg-onyx-panel/90 p-3"
          >
            {GROUPS.map((groupName) => (
              <div key={groupName} className="mb-4">
                <div className="px-2 pb-1.5 font-mono text-[10px] font-semibold uppercase tracking-widest text-slate-500">
                  {groupName}
                </div>
                <div className="space-y-0.5">
                  {NAV_SECTIONS.filter((item) => item.group === groupName).map((item) => {
                    const selected = activeSection === item.id;
                    return (
                      <button
                        key={item.id}
                        type="button"
                        onClick={() => setActiveSection(item.id)}
                        className={`flex w-full items-center justify-between rounded px-2.5 py-1.5 text-left text-xs transition ${
                          selected
                            ? "bg-cyan-950/70 font-medium text-cyan-200 ring-1 ring-cyan-700/60"
                            : "text-slate-300 hover:bg-onyx-surface/70"
                        }`}
                      >
                        <span className="truncate">{item.label}</span>
                        {!item.implemented && (
                          <span className="ml-1 font-mono text-[10px] text-slate-500">
                            P{item.phase}
                          </span>
                        )}
                      </button>
                    );
                  })}
                </div>
              </div>
            ))}
          </aside>
        )}

        {splitActive ? (
          <div
            data-testid="split-view-workspace"
            className="grid min-h-0 min-w-0 flex-1 grid-cols-1 xl:grid-cols-2"
          >
            <SplitGlobePane />
            <main className="min-w-0 flex-1 overflow-y-auto p-6">{children}</main>
          </div>
        ) : (
          <main
            className={`min-w-0 flex-1 overflow-y-auto ${zenPresentationMode ? "p-3" : "p-6"}`}
          >
            {children}
          </main>
        )}

        {!zenPresentationMode && <InspectorPanel />}
      </div>

      {/* Phase 15: Persistent Floating PiP Mini-Globe (auto-paused when OFF, Split-View, or #globe-mode) */}
      <MiniGlobeOverlay />

      {/* Country Network Dossier Drawer (opened by double-clicking any country on Globe or Mini-Globe) */}
      <CountryDossierDrawer />

      {/* Expandable bottom live event stream drawer */}
      {!zenPresentationMode && (
      <div className="shrink-0 border-t border-onyx-border bg-onyx-panel">
        {bottomDrawerOpen && (
          <div
            data-testid="bottom-event-drawer"
            className="max-h-48 overflow-y-auto border-b border-onyx-border bg-onyx-bg/95 px-4 py-2"
          >
            {drawerEvents.length === 0 ? (
              <div className="py-3 font-mono text-xs text-slate-500">No events recorded yet.</div>
            ) : (
              <div className="divide-y divide-slate-800/70">
                {drawerEvents.map((ev) => (
                  <button
                    key={ev.seq}
                    type="button"
                    onClick={() => selectInspection({ kind: "event", event: ev })}
                    className="flex w-full items-center justify-between gap-3 py-1.5 text-left font-mono text-[11px] hover:bg-onyx-surface/60"
                  >
                    <div className="flex min-w-0 items-center gap-2">
                      <span className="text-slate-500">#{ev.seq}</span>
                      <span className="uppercase text-cyan-300">{ev.severity}</span>
                      <span className="truncate text-slate-200">{ev.event_type}</span>
                      <span className="hidden truncate text-slate-500 md:inline">
                        ({ev.source})
                      </span>
                    </div>
                    <ProvenanceBadge mode={ev.mode} />
                  </button>
                ))}
              </div>
            )}
          </div>
        )}

        <footer className="flex h-8 items-center justify-between px-4 font-mono text-[11px] text-slate-400">
          <button
            type="button"
            onClick={() => setBottomDrawerOpen(!bottomDrawerOpen)}
            className="flex min-w-0 items-center gap-2 truncate text-left hover:text-cyan-300"
          >
            {bottomDrawerOpen ? (
              <ChevronDown className="h-3.5 w-3.5 shrink-0" />
            ) : (
              <ChevronUp className="h-3.5 w-3.5 shrink-0" />
            )}
            {latestEvent ? (
              <span className="truncate">
                Event Stream ({events.length}) · Latest{" "}
                <span className="text-cyan-300">#{latestEvent.seq}</span>{" "}
                <span className="text-slate-200">{latestEvent.event_type}</span> ({latestEvent.mode}
                )
              </span>
            ) : (
              <span>Event bus idle</span>
            )}
          </button>
          <div className="hidden shrink-0 sm:block">Localhost Laboratory Isolation Active</div>
        </footer>
      </div>
      )}

      {/* About this data / Provenance classification modal (PROJECT_OVERVIEW.md §4) */}
      {provenanceModalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4">
          <div
            role="dialog"
            aria-modal="true"
            aria-label="About ONYX Data Provenance"
            className="w-full max-w-2xl rounded-lg border border-onyx-border bg-onyx-panel p-5 shadow-xl"
          >
            <div className="flex items-center justify-between border-b border-onyx-border pb-3">
              <div>
                <h3 className="text-sm font-semibold text-slate-100">
                  About This Data — Provenance &amp; Laboratory Isolation Scope
                </h3>
                <p className="mt-0.5 text-[11px] text-slate-400">
                  Every ONYX panel, API payload, event, and report section declares its exact data origin.
                </p>
              </div>
              <button
                type="button"
                onClick={() => setProvenanceModalOpen(false)}
                className="rounded border border-slate-700 px-2.5 py-1 font-mono text-xs text-slate-300 hover:bg-slate-800"
              >
                Close
              </button>
            </div>
            <div className="mt-4 space-y-2.5 text-xs">
              <div className="flex items-start gap-3 rounded border border-onyx-border bg-onyx-bg p-2.5">
                <ProvenanceBadge mode="real" />
                <div className="text-slate-300">
                  <strong className="text-slate-100">Real Infrastructure &amp; Kernel Telemetry:</strong>{" "}
                  Private TestingTorNetwork daemons, Stem/ControlSocket circuits &amp; streams,
                  v3 onion services, Linux namespaces, tc/netem/tbf, nftables partitions, active
                  probes, and dumpcap/tcpdump packet captures.
                </div>
              </div>
              <div className="flex items-start gap-3 rounded border border-onyx-border bg-onyx-bg p-2.5">
                <ProvenanceBadge mode="simulated" />
                <div className="text-slate-300">
                  <strong className="text-slate-100">Simulated Models &amp; Adversary Intent:</strong>{" "}
                  Seeded Monte-Carlo Sybil &amp; guard-exposure models, simulated topology nodes,
                  illustrative globe coordinates, and simulated relay compromise designations.
                </div>
              </div>
              <div className="flex items-start gap-3 rounded border border-onyx-border bg-onyx-bg p-2.5">
                <ProvenanceBadge mode="inferred" />
                <div className="text-slate-300">
                  <strong className="text-slate-100">Inferred Analysis Outputs:</strong>{" "}
                  Flow correlation scores, website fingerprinting predictions (evaluated with
                  strict session-disjoint splits &amp; chance baselines), anomaly detectors,
                  approximate Tor cell counts, and client-service rendezvous joins.
                </div>
              </div>
              <div className="rounded border border-amber-700/50 bg-amber-950/30 p-2.5 text-[11px] text-amber-200">
                <strong>Ethical &amp; Scientific Boundary:</strong> All results describe this local
                isolated laboratory only. ONYX never connects to the public Tor network, never
                decrypts TLS/Tor payloads, and never implies real-world deanonymization.
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Bootstrap token exchange modal (only shown in opt-in token auth mode) */}
      {authModalOpen && !isLocalAutoAuth && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4">
          <form
            onSubmit={(e) => void handleUnlockSubmit(e)}
            className="w-full max-w-md rounded-lg border border-onyx-border bg-onyx-panel p-5 shadow-xl"
          >
            <h3 className="text-sm font-semibold text-slate-100">
              Authenticate Local Operator Session
            </h3>
            <p className="mt-1 text-xs text-slate-400">
              Run <code className="text-cyan-300">python -m app.cli token</code> in{" "}
              <code className="text-slate-300">backend/</code> (or read{" "}
              <code className="text-slate-300">
                {auth?.token_file_hint ?? "~/.local/state/onyx/runtime/api-token"}
              </code>
              ) and paste the token below.
            </p>
            <input
              type="password"
              required
              placeholder="Paste local bootstrap token"
              value={tokenInput}
              onChange={(e) => setTokenInput(e.target.value)}
              className="mt-3 w-full rounded border border-onyx-border bg-onyx-bg px-3 py-2 font-mono text-xs text-slate-100 focus:border-cyan-500 focus:outline-none"
            />
            <div className="mt-2.5 flex items-center justify-between gap-2">
              <label className="inline-flex cursor-pointer items-center gap-2 font-mono text-[11px] text-slate-300">
                <input
                  data-testid="unlock-modal-remember-checkbox"
                  type="checkbox"
                  checked={rememberToken}
                  onChange={(e) => setRememberToken(e.target.checked)}
                  className="rounded border-slate-600 bg-onyx-bg text-cyan-500"
                />
                <span>Remember &amp; Auto-Unlock on Load</span>
              </label>
              {savedTokenPresent && (
                <button
                  type="button"
                  onClick={() => clearSavedToken()}
                  className="font-mono text-[10px] text-rose-300 hover:underline"
                >
                  Clear Saved
                </button>
              )}
            </div>
            {authError && <p className="mt-2 font-mono text-xs text-rose-400">{authError}</p>}
            <div className="mt-4 flex justify-end gap-2 text-xs">
              <button
                type="button"
                onClick={() => setAuthModalOpen(false)}
                className="rounded border border-slate-700 px-3 py-1.5 text-slate-300 hover:bg-slate-800"
              >
                Cancel
              </button>
              <button
                type="submit"
                className="rounded border border-cyan-600 bg-cyan-950 px-3 py-1.5 font-mono font-medium text-cyan-200 hover:bg-cyan-900"
              >
                Exchange Token
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
