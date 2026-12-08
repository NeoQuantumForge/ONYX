import { useState } from "react";
import { useOnyxStore } from "../stores/onyxStore";
import type { ResourceProfile } from "../types/api";

export function SettingsPage() {
  const auth = useOnyxStore((s) => s.auth);
  const health = useOnyxStore((s) => s.health);
  const environment = useOnyxStore((s) => s.environment);
  const diagnostics = useOnyxStore((s) => s.diagnostics);
  const switchProfile = useOnyxStore((s) => s.switchProfile);
  const setAuthModalOpen = useOnyxStore((s) => s.setAuthModalOpen);
  const logoutSession = useOnyxStore((s) => s.logoutSession);

  const [statusMessage, setStatusMessage] = useState<string | null>(null);

  const handleProfileChange = async (profile: ResourceProfile) => {
    setStatusMessage(null);
    try {
      await switchProfile(profile);
      setStatusMessage(`Active resource profile updated to '${profile}'.`);
    } catch (err) {
      setStatusMessage(err instanceof Error ? err.message : "Profile update failed");
    }
  };

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <div className="rounded-lg border border-onyx-border bg-onyx-panel p-5">
        <h2 className="text-base font-semibold text-slate-100">Operator Session Authentication</h2>
        <p className="mt-1 text-xs text-slate-400">
          State-changing endpoints and Emergency Stop require an HttpOnly SameSite=Strict session
          cookie + CSRF token exchanged from the local 0600 bootstrap token.
        </p>
        <div className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded border border-slate-800 bg-onyx-bg p-3 text-xs">
          <div>
            <div className="font-mono text-slate-200">
              Status:{" "}
              <span className={auth?.authenticated ? "text-emerald-300" : "text-amber-300"}>
                {auth?.authenticated ? `AUTHENTICATED (${auth.actor})` : "READ-ONLY OBSERVER"}
              </span>
            </div>
            {auth?.token_file_hint && (
              <div className="mt-1 font-mono text-[11px] text-slate-400">
                Bootstrap token file: {auth.token_file_hint} (`python -m app.cli token`)
              </div>
            )}
          </div>
          {auth?.authenticated ? (
            <button
              type="button"
              onClick={() => void logoutSession()}
              className="rounded border border-slate-700 bg-slate-800 px-3 py-1.5 font-mono text-xs text-slate-200 hover:bg-slate-700"
            >
              End Session
            </button>
          ) : (
            <button
              type="button"
              onClick={() => setAuthModalOpen(true)}
              className="rounded border border-cyan-700 bg-cyan-950 px-3 py-1.5 font-mono text-xs text-cyan-200 hover:bg-cyan-900"
            >
              Unlock Operator Session
            </button>
          )}
        </div>
      </div>

      <div className="rounded-lg border border-onyx-border bg-onyx-panel p-5">
        <h2 className="text-base font-semibold text-slate-100">Operating Resource Profile</h2>
        <p className="mt-1 text-xs text-slate-400">
          Controls dynamic RAM reserve thresholds, capture quotas, default encrypted snaplen, and
          optional ML workloads on your hardware.
        </p>
        <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-3">
          {(["lightweight", "research", "advanced"] as ResourceProfile[]).map((prof) => {
            const active = health?.active_profile === prof;
            return (
              <button
                key={prof}
                type="button"
                onClick={() => void handleProfileChange(prof)}
                className={`rounded border p-3 text-left text-xs transition ${
                  active
                    ? "border-cyan-500 bg-cyan-950/40 text-cyan-100"
                    : "border-slate-800 bg-onyx-bg text-slate-300 hover:border-slate-700"
                }`}
              >
                <div className="font-mono font-semibold uppercase">{prof}</div>
                <div className="mt-1 text-[11px] text-slate-400">
                  {prof === "lightweight" && "2.5 GiB RAM reserve · snaplen 128 B · ML disabled"}
                  {prof === "research" && "2.0 GiB RAM reserve · snaplen 256 B · stats + ML"}
                  {prof === "advanced" && "1.5 GiB RAM reserve · dynamic ceiling · full analytics"}
                </div>
              </button>
            );
          })}
        </div>
        {statusMessage && (
          <p className="mt-3 font-mono text-xs text-cyan-300">{statusMessage}</p>
        )}
      </div>

      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        <div className="rounded-lg border border-onyx-border bg-onyx-panel p-5">
          <h3 className="text-sm font-semibold text-slate-100">Host Reproducibility Snapshot</h3>
          <pre className="mt-3 overflow-auto rounded border border-slate-800 bg-onyx-bg p-3 font-mono text-[11px] text-slate-300">
            {JSON.stringify(environment, null, 2)}
          </pre>
        </div>

        <div className="rounded-lg border border-onyx-border bg-onyx-panel p-5">
          <h3 className="text-sm font-semibold text-slate-100">Internal Platform Diagnostics</h3>
          <pre className="mt-3 overflow-auto rounded border border-slate-800 bg-onyx-bg p-3 font-mono text-[11px] text-slate-300">
            {JSON.stringify(diagnostics, null, 2)}
          </pre>
        </div>
      </div>
    </div>
  );
}
