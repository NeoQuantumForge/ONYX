import { AlertTriangle, CheckCircle2, ShieldAlert, ShieldCheck } from "lucide-react";
import type { TopologyValidationResponse, ValidationIssue } from "../../types/api";

interface ValidationPanelProps {
  validation: TopologyValidationResponse | null;
  running: boolean;
  onRunValidation: () => void;
  onSelectIssue: (issue: ValidationIssue) => void;
}

export function ValidationPanel({
  validation,
  running,
  onRunValidation,
  onSelectIssue,
}: ValidationPanelProps) {
  return (
    <div
      data-testid="validation-panel"
      className="rounded-lg border border-onyx-border bg-onyx-panel/95"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-onyx-border px-3 py-2">
        <div className="flex items-center gap-2 font-mono text-xs">
          {validation ? (
            validation.valid ? (
              <ShieldCheck className="h-4 w-4 text-emerald-400" />
            ) : (
              <ShieldAlert className="h-4 w-4 text-rose-400" />
            )
          ) : (
            <ShieldCheck className="h-4 w-4 text-slate-400" />
          )}
          <span className="font-semibold uppercase tracking-wider text-slate-200">
            Validation Rules (NETWORK_MODEL §2.4)
          </span>
          {validation && (
            <span
              className={`rounded px-2 py-0.5 text-[10px] font-semibold ${
                validation.valid
                  ? "bg-emerald-950 text-emerald-300 ring-1 ring-emerald-700/70"
                  : "bg-rose-950 text-rose-300 ring-1 ring-rose-700/70"
              }`}
            >
              {validation.valid
                ? `VALID (${validation.warning_count} warnings)`
                : `INVALID (${validation.error_count} errors, ${validation.warning_count} warnings)`}
            </span>
          )}
        </div>

        <div className="flex items-center gap-3 font-mono text-[11px] text-slate-400">
          {validation && (
            <span>
              Tor Daemons:{" "}
              <strong
                className={
                  validation.tor_process_count > validation.tor_process_limit
                    ? "text-rose-300"
                    : "text-cyan-300"
                }
              >
                {validation.tor_process_count}/{validation.tor_process_limit}
              </strong>{" "}
              ({validation.profile})
            </span>
          )}
          <button
            type="button"
            disabled={running}
            onClick={onRunValidation}
            className="rounded border border-cyan-700/70 bg-cyan-950/60 px-2.5 py-1 text-[11px] font-medium text-cyan-200 hover:bg-cyan-900/70 disabled:opacity-50"
          >
            {running ? "Validating…" : "Run Validation"}
          </button>
        </div>
      </div>

      <div className="max-h-40 overflow-y-auto px-3 py-2">
        {!validation ? (
          <p className="font-mono text-[11px] text-slate-500">
            Click <strong>Run Validation</strong> to evaluate directory authority quorum, relay
            path diversity, HSDir/onion counts, profile caps, L2/L3 fabric attachment, CIDR
            bounds, and pluggable transport binaries against live host capabilities.
          </p>
        ) : validation.issues.length === 0 ? (
          <div className="flex items-center gap-2 font-mono text-xs text-emerald-300">
            <CheckCircle2 className="h-4 w-4" />
            <span>
              All validation checks passed at v{validation.topology_version}. Ready for revision
              snapshot and deployment.
            </span>
          </div>
        ) : (
          <ul className="space-y-1.5">
            {validation.issues.map((issue, idx) => (
              <li key={`${issue.rule_id}-${issue.node_id ?? issue.link_id ?? idx}`}>
                <button
                  type="button"
                  onClick={() => onSelectIssue(issue)}
                  className={`flex w-full items-start gap-2 rounded border px-2.5 py-1.5 text-left font-mono text-[11px] transition ${
                    issue.level === "error"
                      ? "border-rose-800/70 bg-rose-950/40 text-rose-200 hover:bg-rose-950/70"
                      : "border-amber-800/70 bg-amber-950/30 text-amber-200 hover:bg-amber-950/60"
                  }`}
                >
                  <AlertTriangle
                    className={`mt-0.5 h-3.5 w-3.5 shrink-0 ${
                      issue.level === "error" ? "text-rose-400" : "text-amber-400"
                    }`}
                  />
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-semibold uppercase">{issue.level}</span>
                      <span className="rounded bg-black/30 px-1.5 py-0.5 text-[10px]">
                        {issue.rule_id}
                      </span>
                    </div>
                    <div className="mt-0.5 text-slate-200">{issue.message}</div>
                  </div>
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}
