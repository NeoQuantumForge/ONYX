import { useState, type ReactNode } from "react";
import { AlertOctagon, KeyRound, Radio, ShieldAlert } from "lucide-react";
import { NAV_SECTIONS } from "./navigation";
import { useOnyxStore } from "../stores/onyxStore";

interface AppShellProps {
  children: ReactNode;
}

const GROUPS = [
  "Core & Topology",
  "Tor & Protocols",
  "Security Labs",
  "Packet & Analytics",
  "Operations",
] as const;

export function AppShell({ children }: AppShellProps) {
  const activeSection = useOnyxStore((s) => s.activeSection);
  const setActiveSection = useOnyxStore((s) => s.setActiveSection);
  const wsStatus = useOnyxStore((s) => s.wsStatus);
  const lastSeq = useOnyxStore((s) => s.lastSeq);
  const health = useOnyxStore((s) => s.health);
  const auth = useOnyxStore((s) => s.auth);
  const events = useOnyxStore((s) => s.events);
  const errorBanner = useOnyxStore((s) => s.errorBanner);
  const setErrorBanner = useOnyxStore((s) => s.setErrorBanner);
  const authModalOpen = useOnyxStore((s) => s.authModalOpen);
  const setAuthModalOpen = useOnyxStore((s) => s.setAuthModalOpen);
  const unlockWithToken = useOnyxStore((s) => s.unlockWithToken);
  const triggerEmergencyStop = useOnyxStore((s) => s.triggerEmergencyStop);

  const [tokenInput, setTokenInput] = useState("");
  const [authError, setAuthError] = useState<string | null>(null);
  const [panicPending, setPanicPending] = useState(false);

  const latestEvent = events[events.length - 1];

  const handlePanic = async () => {
    if (!auth?.authenticated) {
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
      await unlockWithToken(tokenInput);
      setTokenInput("");
    } catch (err) {
      setAuthError(err instanceof Error ? err.message : "Token exchange failed");
    }
  };

  return (
    <div className="flex h-screen flex-col bg-onyx-bg text-slate-100">
      {/* Top command header */}
      <header className="flex h-14 shrink-0 items-center justify-between border-b border-onyx-border bg-onyx-panel px-4">
        <div className="flex items-center gap-3">
          <div className="flex h-8 w-8 items-center justify-center rounded border border-cyan-500/40 bg-cyan-950/60 font-mono text-sm font-bold text-cyan-300">
            OX
          </div>
          <div>
            <div className="flex items-center gap-2">
              <span className="font-mono text-sm font-bold tracking-wider text-slate-100">
                ONYX
              </span>
              <span className="rounded bg-slate-800 px-1.5 py-0.5 font-mono text-[10px] text-slate-300">
                v{health?.version ?? "0.1.0"}
              </span>
            </div>
            <div className="text-[11px] text-slate-400">
              Onion Network eXperimentation &amp; Analysis
            </div>
          </div>
        </div>

        <div className="flex items-center gap-3">
          <div className="hidden items-center gap-2 rounded border border-onyx-border bg-onyx-bg px-2.5 py-1 font-mono text-xs sm:flex">
            <Radio
              className={`h-3.5 w-3.5 ${
                wsStatus === "connected"
                  ? "text-emerald-400"
                  : wsStatus === "connecting"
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

          <button
            type="button"
            onClick={() => setAuthModalOpen(true)}
            className={`inline-flex items-center gap-1.5 rounded border px-2.5 py-1 font-mono text-xs ${
              auth?.authenticated
                ? "border-emerald-700/60 bg-emerald-950/60 text-emerald-300"
                : "border-amber-700/60 bg-amber-950/50 text-amber-200"
            }`}
          >
            <KeyRound className="h-3.5 w-3.5" />
            {auth?.authenticated ? "Operator" : "Unlock"}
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

      {/* Main workspace split: 17-section navigation + active view */}
      <div className="flex min-h-0 flex-1">
        <aside className="w-60 shrink-0 overflow-y-auto border-r border-onyx-border bg-onyx-panel/90 p-3">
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
                      {!item.activeInPhase1 && (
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

        <main className="min-w-0 flex-1 overflow-y-auto p-6">{children}</main>
      </div>

      {/* Bottom live event stream drawer strip */}
      <footer className="flex h-8 shrink-0 items-center justify-between border-t border-onyx-border bg-onyx-panel px-4 font-mono text-[11px] text-slate-400">
        <div className="truncate">
          {latestEvent ? (
            <span>
              Latest event <span className="text-cyan-300">#{latestEvent.seq}</span> ·{" "}
              <span className="text-slate-200">{latestEvent.event_type}</span> ({latestEvent.mode})
            </span>
          ) : (
            <span>Event bus idle</span>
          )}
        </div>
        <div className="hidden sm:block">Localhost Laboratory Isolation Active</div>
      </footer>

      {/* Bootstrap token exchange modal */}
      {authModalOpen && (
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
