import { useState } from "react";
import { Panel, StatusBadge } from "../components/ui";
import { onyxApi } from "../services/api";
import { useSystemStore } from "../stores/systemStore";
import { useUiStore } from "../stores/uiStore";
import type { LabdSelfTestResponse, ResourceProfile } from "../types/api";

const PROFILE_DESCRIPTIONS: Record<ResourceProfile, string> = {
  lightweight: "Conservative RAM reserve, compact header snaplen, ML analytics disabled.",
  research: "Balanced RAM reserve, extended TLS header snaplen, full statistical & ML workloads.",
  advanced: "High-ceiling dynamic admission for concurrent deployments and full analytics.",
};

export function SettingsPage() {
  const auth = useSystemStore((s) => s.auth);
  const health = useSystemStore((s) => s.health);
  const capabilities = useSystemStore((s) => s.capabilities);
  const resources = useSystemStore((s) => s.resources);
  const environment = useSystemStore((s) => s.environment);
  const diagnostics = useSystemStore((s) => s.diagnostics);
  const switchProfile = useSystemStore((s) => s.switchProfile);
  const saveOperatorToken = useSystemStore((s) => s.saveOperatorToken);
  const setAutoUnlockEnabled = useSystemStore((s) => s.setAutoUnlockEnabled);
  const clearSavedToken = useSystemStore((s) => s.clearSavedToken);
  const savedTokenPresent = useSystemStore((s) => s.savedTokenPresent);
  const savedTokenPreview = useSystemStore((s) => s.savedTokenPreview);
  const autoUnlockEnabled = useSystemStore((s) => s.autoUnlockEnabled);
  const autoUnlockNote = useSystemStore((s) => s.autoUnlockNote);
  const rotateBootstrapToken = useSystemStore((s) => s.rotateBootstrapToken);
  const logoutSession = useSystemStore((s) => s.logoutSession);
  const setAuthModalOpen = useUiStore((s) => s.setAuthModalOpen);

  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [authStatusMsg, setAuthStatusMsg] = useState<string | null>(null);
  const [tokenInput, setTokenInput] = useState("");
  const [savingToken, setSavingToken] = useState(false);
  const [rotatingToken, setRotatingToken] = useState(false);
  const [updatingProfile, setUpdatingProfile] = useState(false);
  const [selfTestResult, setSelfTestResult] = useState<LabdSelfTestResponse | null>(null);
  const [selfTestBusy, setSelfTestBusy] = useState(false);
  const [selfTestError, setSelfTestError] = useState<string | null>(null);

  const isLocalAutoAuth = auth?.auth_mode === "local";

  const handleRunSelfTest = async () => {
    if (!auth?.authenticated && !isLocalAutoAuth) {
      setAuthModalOpen(true);
      return;
    }
    setSelfTestBusy(true);
    setSelfTestError(null);
    try {
      const res = await onyxApi.runLabdSelfTest();
      setSelfTestResult(res);
    } catch (err) {
      setSelfTestError(err instanceof Error ? err.message : "labd self-test failed");
    } finally {
      setSelfTestBusy(false);
    }
  };

  const handleSaveToken = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!tokenInput.trim()) return;
    setSavingToken(true);
    setAuthStatusMsg(null);
    try {
      await saveOperatorToken(tokenInput.trim(), autoUnlockEnabled);
      setTokenInput("");
      setAuthStatusMsg(
        autoUnlockEnabled
          ? "Operator token saved in browser storage and session unlocked. Future reloads will auto-unlock automatically."
          : "Operator session unlocked (token was not saved because auto-unlock is unchecked)."
      );
    } catch (err) {
      setAuthStatusMsg(err instanceof Error ? err.message : "Token exchange failed");
    } finally {
      setSavingToken(false);
    }
  };

  const handleClearSavedToken = () => {
    clearSavedToken();
    setTokenInput("");
    setAuthStatusMsg("Saved operator token cleared from localStorage.");
  };

  const handleRotateToken = async () => {
    if (!auth?.authenticated && !isLocalAutoAuth) {
      setAuthModalOpen(true);
      return;
    }
    setRotatingToken(true);
    setAuthStatusMsg(null);
    try {
      const hint = await rotateBootstrapToken();
      setAuthStatusMsg(
        `Bootstrap token rotated (0600 at ${hint}). Prior sessions invalidated; current session refreshed.`
      );
    } catch (err) {
      setAuthStatusMsg(err instanceof Error ? err.message : "Token rotation failed");
    } finally {
      setRotatingToken(false);
    }
  };

  const handleProfileChange = async (profile: ResourceProfile) => {
    if (auth?.auth_mode === "token" && !auth.authenticated) {
      setAuthModalOpen(true);
      return;
    }
    setStatusMessage(null);
    setUpdatingProfile(true);
    try {
      await switchProfile(profile);
      setStatusMessage(`Active resource profile updated to '${profile}'.`);
    } catch (err) {
      setStatusMessage(err instanceof Error ? err.message : "Profile update failed");
    } finally {
      setUpdatingProfile(false);
    }
  };

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <Panel
        title="Operator Session & Access Mode"
        subtitle={
          isLocalAutoAuth
            ? "Local Lab Mode is active: loopback operator actions are enabled automatically without manual token entry."
            : "Strict Token Mode is active: paste your local bootstrap token once so ONYX auto-unlocks on reload."
        }
        source="api:/auth/status"
      >
        <div
          data-testid="operator-token-settings-card"
          className="space-y-3 rounded border border-slate-800 bg-onyx-bg p-3 text-xs"
        >
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <div className="flex flex-wrap items-center gap-2 font-mono text-slate-200">
                <span>Status:</span>
                <StatusBadge
                  variant={auth?.authenticated || isLocalAutoAuth ? "ok" : "warning"}
                  label={
                    isLocalAutoAuth
                      ? "LOCAL LAB MODE (AUTO-AUTHENTICATED)"
                      : auth?.authenticated
                        ? `AUTHENTICATED (${auth.actor})`
                        : "READ-ONLY OBSERVER"
                  }
                />
                {!isLocalAutoAuth &&
                  (savedTokenPresent ? (
                    <span
                      data-testid="settings-saved-token-badge"
                      className="rounded border border-emerald-700/60 bg-emerald-950/50 px-2 py-0.5 text-[10px] text-emerald-300"
                    >
                      Saved Token: {savedTokenPreview ?? "••••••••"}
                    </span>
                  ) : (
                    <span className="rounded border border-slate-700 bg-slate-900 px-2 py-0.5 text-[10px] text-slate-400">
                      No Saved Token
                    </span>
                  ))}
              </div>
              {isLocalAutoAuth ? (
                <div className="mt-1.5 font-mono text-[11px] text-slate-400">
                  Cross-origin &amp; Host checks remain enforced. To require bootstrap tokens, start
                  the backend with <code className="text-cyan-300">ONYX_AUTH_MODE=token</code>.
                </div>
              ) : (
                auth?.token_file_hint && (
                  <div className="mt-1.5 font-mono text-[11px] text-slate-400">
                    Bootstrap token file: {auth.token_file_hint} (`python -m app.cli token`)
                  </div>
                )
              )}
            </div>
            {!isLocalAutoAuth &&
              (auth?.authenticated ? (
                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    disabled={rotatingToken}
                    onClick={() => void handleRotateToken()}
                    className="rounded border border-amber-700/70 bg-amber-950/60 px-3 py-1.5 font-mono text-xs text-amber-200 hover:bg-amber-900/70 disabled:opacity-50"
                  >
                    {rotatingToken ? "Rotating…" : "Rotate Bootstrap Token"}
                  </button>
                  <button
                    type="button"
                    onClick={() => void logoutSession()}
                    className="rounded border border-slate-700 bg-slate-800 px-3 py-1.5 font-mono text-xs text-slate-200 hover:bg-slate-700"
                  >
                    End Session
                  </button>
                </div>
              ) : (
                <button
                  type="button"
                  onClick={() => setAuthModalOpen(true)}
                  className="rounded border border-cyan-700 bg-cyan-950 px-3 py-1.5 font-mono text-xs text-cyan-200 hover:bg-cyan-900"
                >
                  Unlock Operator Session
                </button>
              ))}
          </div>

          {isLocalAutoAuth ? (
            <details
              data-testid="settings-advanced-token-controls"
              className="border-t border-slate-800/90 pt-2.5"
            >
              <summary className="cursor-pointer font-mono text-[11px] text-slate-400 hover:text-slate-200">
                Optional: Bootstrap Token Controls (for CLI scripts or opt-in ONYX_AUTH_MODE=token)
              </summary>
              <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2 text-[11px]">
                <span className="font-mono text-slate-400">
                  Token file: {auth?.token_file_hint ?? "~/.local/state/onyx/runtime/api-token"}
                </span>
                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    disabled={rotatingToken}
                    onClick={() => void handleRotateToken()}
                    className="rounded border border-amber-700/70 bg-amber-950/60 px-2.5 py-1 font-mono text-[11px] text-amber-200 hover:bg-amber-900/70 disabled:opacity-50"
                  >
                    {rotatingToken ? "Rotating…" : "Rotate Bootstrap Token"}
                  </button>
                  {savedTokenPresent && (
                    <button
                      type="button"
                      data-testid="settings-clear-token-btn"
                      onClick={handleClearSavedToken}
                      className="rounded border border-rose-800/70 bg-rose-950/50 px-2.5 py-1 font-mono text-[11px] text-rose-200 hover:bg-rose-900/60"
                    >
                      Clear Saved Token
                    </button>
                  )}
                </div>
              </div>
            </details>
          ) : (
            /* Persistent Operator Token Form (opt-in token mode) */
            <form
              onSubmit={(e) => void handleSaveToken(e)}
              className="space-y-2 border-t border-slate-800/90 pt-3"
            >
              <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
                <input
                  data-testid="settings-token-input"
                  aria-label="Local bootstrap operator token"
                  type="password"
                  placeholder="Paste local bootstrap/operator token once to save & auto-unlock…"
                  value={tokenInput}
                  onChange={(e) => setTokenInput(e.target.value)}
                  className="flex-1 rounded border border-onyx-border bg-onyx-panel px-3 py-1.5 font-mono text-xs text-slate-100 placeholder:text-slate-500 focus:border-cyan-500 focus:outline-none"
                />
                <div className="flex items-center gap-2">
                  <button
                    type="submit"
                    data-testid="settings-save-token-btn"
                    disabled={savingToken || !tokenInput.trim()}
                    className="rounded border border-cyan-600 bg-cyan-950 px-3 py-1.5 font-mono text-xs font-medium text-cyan-200 hover:bg-cyan-900 disabled:opacity-50"
                  >
                    {savingToken ? "Unlocking…" : "Save & Unlock"}
                  </button>
                  <button
                    type="button"
                    data-testid="settings-clear-token-btn"
                    disabled={!savedTokenPresent}
                    onClick={handleClearSavedToken}
                    className="rounded border border-rose-800/70 bg-rose-950/50 px-3 py-1.5 font-mono text-xs text-rose-200 hover:bg-rose-900/60 disabled:opacity-40"
                  >
                    Clear Token
                  </button>
                </div>
              </div>

              <label className="inline-flex cursor-pointer items-center gap-2 font-mono text-[11px] text-slate-300">
                <input
                  data-testid="settings-auto-unlock-checkbox"
                  type="checkbox"
                  checked={autoUnlockEnabled}
                  onChange={(e) => setAutoUnlockEnabled(e.target.checked)}
                  className="rounded border-slate-600 bg-onyx-panel text-cyan-500"
                />
                <span>Remember &amp; Auto-Unlock on Load (stored locally in browser localStorage)</span>
              </label>
            </form>
          )}
        </div>
        {(authStatusMsg || (!isLocalAutoAuth && autoUnlockNote)) && (
          <p data-testid="settings-auth-note" className="mt-2 font-mono text-[11px] text-cyan-300">
            {authStatusMsg ?? autoUnlockNote}
          </p>
        )}
      </Panel>

      <Panel
        title="Operating Resource Profile"
        subtitle="Controls dynamic RAM reserve thresholds, capture quotas, default encrypted snaplen, and optional ML workloads."
        mode="real"
        source="api:/system/profile"
      >
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
          {(["lightweight", "research", "advanced"] as ResourceProfile[]).map((prof) => {
            const active = health?.active_profile === prof;
            return (
              <button
                key={prof}
                type="button"
                disabled={updatingProfile}
                onClick={() => void handleProfileChange(prof)}
                className={`rounded border p-3 text-left text-xs transition disabled:opacity-60 ${
                  active
                    ? "border-cyan-500 bg-cyan-950/40 text-cyan-100"
                    : "border-slate-800 bg-onyx-bg text-slate-300 hover:border-slate-700"
                }`}
              >
                <div className="flex items-center justify-between">
                  <span className="font-mono font-semibold uppercase">{prof}</span>
                  {active && <StatusBadge variant="info" label="ACTIVE" />}
                </div>
                <div className="mt-1.5 text-[11px] leading-relaxed text-slate-400">
                  {PROFILE_DESCRIPTIONS[prof]}
                </div>
              </button>
            );
          })}
        </div>

        {resources && (
          <div className="mt-4 grid grid-cols-1 gap-2 rounded border border-slate-800 bg-onyx-bg p-3 font-mono text-[11px] sm:grid-cols-3">
            <div>
              <span className="text-slate-500">Effective Tor ceiling: </span>
              <span className="text-cyan-300">
                {resources.admission.effective_tor_process_ceiling} daemons
              </span>
            </div>
            <div>
              <span className="text-slate-500">ML workloads: </span>
              <span className="text-slate-200">
                {resources.admission.allow_ml_workloads ? "Enabled" : "Disabled"}
              </span>
            </div>
            <div>
              <span className="text-slate-500">Timing safe: </span>
              <span
                className={
                  resources.admission.timing_experiment_safe ? "text-emerald-300" : "text-amber-300"
                }
              >
                {resources.admission.timing_experiment_safe ? "Yes" : "Contended"}
              </span>
            </div>
          </div>
        )}

        {statusMessage && (
          <p className="mt-3 font-mono text-xs text-cyan-300">{statusMessage}</p>
        )}
      </Panel>

      <Panel
        title="Lab Daemon & Kernel Networking Prerequisites"
        mode="real"
        source="api:/system/capabilities"
      >
        <div className="grid grid-cols-1 gap-3 text-xs sm:grid-cols-2">
          <div className="rounded border border-slate-800 bg-onyx-bg p-3 font-mono">
            <div className="flex items-center justify-between">
              <span className="text-slate-400">onyx-labd socket</span>
              <StatusBadge
                variant={capabilities?.labd_reachable ? "connected" : "unavailable"}
                label={capabilities?.labd_reachable ? "REACHABLE" : "NOT RUNNING"}
              />
            </div>
            <div className="mt-1.5 break-all text-[11px] text-slate-300">
              {capabilities?.labd_socket ?? "—"}
            </div>
            <div className="mt-3 flex items-center gap-2">
              <button
                type="button"
                disabled={!capabilities?.labd_reachable || selfTestBusy}
                onClick={() => void handleRunSelfTest()}
                className="rounded border border-cyan-700 bg-cyan-950/70 px-2.5 py-1 font-mono text-[11px] text-cyan-200 hover:bg-cyan-900 disabled:cursor-not-allowed disabled:opacity-50"
              >
                {selfTestBusy ? "Running self-test…" : "Run labd Self-Test"}
              </button>
              {selfTestResult && (
                <StatusBadge
                  variant={selfTestResult.passed ? "ok" : "failed"}
                  label={selfTestResult.passed ? "SELF-TEST PASSED" : "SELF-TEST FAILED"}
                />
              )}
            </div>
            {selfTestError && (
              <div className="mt-2 text-[11px] text-rose-300">{selfTestError}</div>
            )}
            {selfTestResult && (
              <ul className="mt-2 space-y-1 text-[11px] text-slate-300">
                {(selfTestResult.checks ?? []).map((chk, i) => (
                  <li key={i} className="flex items-center justify-between gap-2">
                    <span>{String(chk.check ?? "check")}</span>
                    <span className={chk.passed ? "text-emerald-300" : "text-rose-300"}>
                      {chk.passed ? "PASS" : "FAIL"}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </div>

          <div className="rounded border border-slate-800 bg-onyx-bg p-3 font-mono">
            <div className="text-slate-400">Kernel Modules</div>
            <div className="mt-1.5 flex flex-wrap gap-1.5">
              {capabilities ? (
                Object.entries(capabilities.kernel_modules_present).map(([mod, present]) => (
                  <StatusBadge
                    key={mod}
                    variant={present ? "found" : "missing"}
                    label={mod}
                  />
                ))
              ) : (
                <span className="text-slate-500">—</span>
              )}
            </div>
          </div>
        </div>
      </Panel>

      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        <Panel title="Host Reproducibility Snapshot" source="api:/system/environment">
          <pre className="max-h-80 overflow-auto rounded border border-slate-800 bg-onyx-bg p-3 font-mono text-[11px] text-slate-300">
            {JSON.stringify(environment, null, 2)}
          </pre>
        </Panel>

        <Panel title="Internal Platform Diagnostics" source="api:/system/diagnostics">
          <pre className="max-h-80 overflow-auto rounded border border-slate-800 bg-onyx-bg p-3 font-mono text-[11px] text-slate-300">
            {JSON.stringify(diagnostics, null, 2)}
          </pre>
        </Panel>
      </div>
    </div>
  );
}
