import { useEffect, useMemo, useState } from "react";
import { Panel, StatusBadge } from "../components/ui";
import { onyxApi } from "../services/api";
import { useSystemStore } from "../stores/systemStore";
import { useTopologyStore } from "../stores/topologyStore";
import { useTorStore } from "../stores/torStore";
import { useUiStore } from "../stores/uiStore";
import type {
  BridgeLineValidationReport,
  TorOptionsValidationReport,
  TorrcAuditReport,
} from "../types/api";

const SAMPLE_PRIVATE_OBFS4_BRIDGE =
  "Bridge obfs4 127.0.0.1:25001 AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA cert=AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA iat-mode=0";
const SAMPLE_PUBLIC_BRIDGE =
  "Bridge obfs4 198.51.100.42:443 AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA cert=AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA iat-mode=0";
const SAMPLE_PUBLIC_DIRAUTH_TORRC = [
  "TestingTorNetwork 1",
  "DirAuthority moria1 orport=9101 no-v2 v3ident=D586D18309DED4CD6D57C18FDB97EFA96D330566 128.31.0.39:9131 9695DFC35FFEB861329B9F1AB04C46397020CE31",
  "ExitPolicy reject *:*",
].join("\n");

export function ProtocolLaboratoryPage() {
  const auth = useSystemStore((s) => s.auth);
  const setAuthModalOpen = useUiStore((s) => s.setAuthModalOpen);
  const activeTopology = useTopologyStore((s) => s.activeTopology);
  const transports = useTorStore((s) => s.transports);
  const honestyNotice = useTorStore((s) => s.transportsHonestyNotice);
  const torOptions = useTorStore((s) => s.torOptions);
  const loadProtocolCatalogue = useTorStore((s) => s.loadProtocolCatalogue);

  const [optionSearch, setOptionSearch] = useState("");
  const [optionKey, setOptionKey] = useState("ConnectionPadding");
  const [optionVal, setOptionVal] = useState("auto");
  const [optReport, setOptReport] = useState<TorOptionsValidationReport | null>(null);

  const [bridgeInput, setBridgeInput] = useState(SAMPLE_PRIVATE_OBFS4_BRIDGE);
  const [bridgeReport, setBridgeReport] = useState<BridgeLineValidationReport | null>(null);

  const [torrcInput, setTorrcInput] = useState(SAMPLE_PUBLIC_DIRAUTH_TORRC);
  const [torrcReport, setTorrcReport] = useState<TorrcAuditReport | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  useEffect(() => {
    void loadProtocolCatalogue();
  }, [loadProtocolCatalogue]);

  const filteredOptions = useMemo(() => {
    const q = optionSearch.trim().toLowerCase();
    if (!q) return torOptions;
    return torOptions.filter(
      (o) =>
        o.option.toLowerCase().includes(q) ||
        o.scope.toLowerCase().includes(q) ||
        o.description.toLowerCase().includes(q)
    );
  }, [torOptions, optionSearch]);

  const topologyTransportNodes = useMemo(() => {
    if (!activeTopology) return [];
    return (activeTopology.nodes ?? []).filter(
      (n) => n.kind === "bridge" || n.kind === "tor_client"
    );
  }, [activeTopology]);

  const ensureAuth = (): boolean => {
    if (!auth?.authenticated) {
      setAuthModalOpen(true);
      return false;
    }
    return true;
  };

  const handleValidateOption = async () => {
    if (!ensureAuth() || !optionKey.trim()) return;
    setActionError(null);
    try {
      const res = await onyxApi.validateTorOptions({ [optionKey.trim()]: optionVal.trim() });
      setOptReport(res);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Option validation failed");
    }
  };

  const handleValidateBridge = async () => {
    if (!ensureAuth() || !bridgeInput.trim()) return;
    setActionError(null);
    try {
      const res = await onyxApi.validateBridgeLine(bridgeInput);
      setBridgeReport(res);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Bridge line validation failed");
    }
  };

  const handleAuditTorrc = async () => {
    if (!ensureAuth() || !torrcInput.trim()) return;
    setActionError(null);
    try {
      const res = await onyxApi.auditTorrc(torrcInput);
      setTorrcReport(res);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Torrc audit failed");
    }
  };

  return (
    <div className="space-y-4">
      <div>
        <h2 className="text-lg font-semibold text-slate-100">Protocol Laboratory</h2>
        <p className="mt-0.5 text-xs text-slate-400">
          Inspect and validate Tor options against the security allow-list, test bridge lines, audit
          torrc isolation rules, and compare pluggable transport capabilities.
        </p>
      </div>

      {honestyNotice && (
        <div className="rounded-md border border-amber-700/60 bg-amber-950/35 px-3.5 py-2.5 text-xs text-amber-200">
          <strong className="uppercase tracking-wider text-amber-300">
            Transport Obfuscation Scope:{" "}
          </strong>
          {honestyNotice}
        </div>
      )}

      {actionError && (
        <div className="rounded-md border border-rose-700/70 bg-rose-950/60 px-3 py-2 text-xs text-rose-200">
          {actionError}
        </div>
      )}

      {/* Pluggable Transport Feasibility & Capability Matrix */}
      <Panel
        title="Pluggable Transport Feasibility & Host Capability Matrix"
        subtitle="Live host binary detection paired with offline laboratory feasibility and requirements (TOR_INFRASTRUCTURE.md §7)."
        mode="real"
        source="/api/v1/protocols/transports"
      >
        <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
          {transports.map((t) => (
            <div
              key={t.id}
              className="rounded-lg border border-onyx-border bg-onyx-surface/70 p-3.5 text-xs"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="font-semibold text-slate-100">{t.name}</div>
                <div className="flex items-center gap-1.5">
                  <StatusBadge
                    variant={
                      t.feasibility === "full"
                        ? "ok"
                        : t.feasibility === "experimental"
                          ? "warning"
                          : "stopped"
                    }
                    label={t.feasibility.replace("_", " ")}
                  />
                  <StatusBadge
                    variant={t.deployable_in_lab ? "available" : "unavailable"}
                    label={t.deployable_in_lab ? "deployable" : "inspect only"}
                  />
                </div>
              </div>
              <p className="mt-1.5 text-[11px] text-cyan-200/90">{t.wire_protocol}</p>
              <div className="mt-2 font-mono text-[10px] text-slate-400">
                Binary: {t.binary_name ?? "none"}{" "}
                {t.binary_version ? `(${t.binary_version})` : t.binary_path ? `(${t.binary_path})` : "(not installed)"}
              </div>
              <div className="mt-2 space-y-1.5 text-[11px]">
                <div>
                  <span className="font-semibold text-slate-300">Lab Requirements: </span>
                  <span className="text-slate-400">
                    {(t.server_requirements ?? []).join(" · ")}
                  </span>
                </div>
                <div>
                  <span className="font-semibold text-slate-300">Limitations: </span>
                  <span className="text-slate-400">{(t.limitations ?? []).join(" ")}</span>
                </div>
              </div>
            </div>
          ))}
        </div>
      </Panel>

      {/* Bridge Line Validator + Torrc Security Audit */}
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
        <Panel
          title="Bridge Line Parser & Containment Validator"
          subtitle="Validates syntax, obfs4 cert/iat-mode parameters, host binary availability, and private lab CIDR containment."
          mode="real"
          source="POST /api/v1/protocols/validate-bridge-line"
        >
          <div className="space-y-2.5 text-xs">
            <div className="flex flex-wrap gap-1.5">
              <button
                type="button"
                onClick={() => setBridgeInput(SAMPLE_PRIVATE_OBFS4_BRIDGE)}
                className="rounded border border-onyx-border bg-onyx-surface px-2 py-1 text-[11px] text-slate-300 hover:border-onyx-accent"
              >
                Load Private obfs4
              </button>
              <button
                type="button"
                onClick={() => setBridgeInput(SAMPLE_PUBLIC_BRIDGE)}
                className="rounded border border-rose-800/70 bg-rose-950/40 px-2 py-1 text-[11px] text-rose-200 hover:border-rose-500"
              >
                Test Public IP Rejection
              </button>
            </div>
            <textarea
              rows={3}
              aria-label="Bridge line input"
              value={bridgeInput}
              onChange={(e) => setBridgeInput(e.target.value)}
              className="w-full rounded border border-onyx-border bg-slate-950/80 p-2 font-mono text-[11px] text-slate-100"
            />
            <button
              type="button"
              onClick={() => void handleValidateBridge()}
              className="rounded bg-onyx-accent px-3 py-1.5 text-xs font-semibold text-slate-950 hover:bg-cyan-300"
            >
              Validate Bridge Line
            </button>

            {bridgeReport && (
              <div
                className={`rounded border p-2.5 text-[11px] ${
                  bridgeReport.valid
                    ? "border-emerald-700/70 bg-emerald-950/35 text-emerald-100"
                    : "border-rose-700/70 bg-rose-950/40 text-rose-100"
                }`}
              >
                <div className="flex items-center justify-between">
                  <span className="font-semibold">
                    {bridgeReport.valid ? "Bridge Line Accepted (Lab-Safe)" : "Bridge Line Rejected"}
                  </span>
                  <div className="flex gap-1.5">
                    <StatusBadge
                      variant={bridgeReport.lab_address_safe ? "ok" : "failed"}
                      label={bridgeReport.lab_address_safe ? "LAB IP" : "NON-LAB IP"}
                    />
                    <StatusBadge
                      variant={bridgeReport.transport_available ? "available" : "unavailable"}
                      label={`PT:${bridgeReport.transport}`}
                    />
                  </div>
                </div>
                {(bridgeReport.errors ?? []).length > 0 && (
                  <ul className="mt-1.5 list-disc space-y-0.5 pl-4 text-rose-200">
                    {(bridgeReport.errors ?? []).map((e) => (
                      <li key={e}>{e}</li>
                    ))}
                  </ul>
                )}
                {(bridgeReport.warnings ?? []).length > 0 && (
                  <ul className="mt-1.5 list-disc space-y-0.5 pl-4 text-amber-200">
                    {(bridgeReport.warnings ?? []).map((w) => (
                      <li key={w}>{w}</li>
                    ))}
                  </ul>
                )}
              </div>
            )}
          </div>
        </Panel>

        <Panel
          title="Torrc Isolation Audit Sandbox"
          subtitle="Runs ONYX's strict preflight torrc auditor (rejects public DirAuthority, FallbackDir, open ExitPolicy)."
          mode="real"
          source="POST /api/v1/protocols/audit-torrc"
        >
          <div className="space-y-2.5 text-xs">
            <textarea
              rows={5}
              aria-label="Torrc snippet input"
              value={torrcInput}
              onChange={(e) => setTorrcInput(e.target.value)}
              className="w-full rounded border border-onyx-border bg-slate-950/80 p-2 font-mono text-[11px] text-slate-100"
            />
            <button
              type="button"
              onClick={() => void handleAuditTorrc()}
              className="rounded bg-onyx-accent px-3 py-1.5 text-xs font-semibold text-slate-950 hover:bg-cyan-300"
            >
              Run Security Audit
            </button>

            {torrcReport && (
              <div
                className={`rounded border p-2.5 text-[11px] ${
                  torrcReport.passed
                    ? "border-emerald-700/70 bg-emerald-950/35 text-emerald-100"
                    : "border-rose-700/70 bg-rose-950/40 text-rose-100"
                }`}
              >
                <div className="flex items-center justify-between">
                  <span className="font-semibold">
                    {torrcReport.passed ? "Torrc Passed Isolation Audit" : "Torrc Rejected by Isolation Audit"}
                  </span>
                  <StatusBadge
                    variant={torrcReport.passed ? "ok" : "failed"}
                    label={`${(torrcReport.errors ?? []).length} error(s)`}
                  />
                </div>
                {(torrcReport.errors ?? []).length > 0 && (
                  <ul className="mt-1.5 list-disc space-y-0.5 pl-4 text-rose-200">
                    {(torrcReport.errors ?? []).map((err, idx) => (
                      <li key={`${err.rule_id}-${idx}`}>
                        <span className="font-mono font-semibold">{err.rule_id}</span>: {err.message}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            )}
          </div>
        </Panel>
      </div>

      {/* Tor Option Allow-List & Validator */}
      <Panel
        title={`Curated Tor Option Allow-List (${torOptions.length})`}
        subtitle="SECURITY_MODEL.md §5: only allow-listed options may be configured; forbidden directives like DirAuthority/ControlPort are rejected."
        mode="real"
        source="/api/v1/protocols/options"
      >
        <div className="mb-3 flex flex-wrap items-end gap-2 rounded border border-onyx-border/70 bg-onyx-surface/60 p-3 text-xs">
          <div>
            <label className="block text-[10px] uppercase tracking-wider text-slate-400">
              Test Option Name
            </label>
            <input
              type="text"
              value={optionKey}
              onChange={(e) => setOptionKey(e.target.value)}
              className="mt-1 rounded border border-onyx-border bg-slate-950/80 px-2 py-1 font-mono text-xs text-slate-100"
            />
          </div>
          <div>
            <label className="block text-[10px] uppercase tracking-wider text-slate-400">
              Value
            </label>
            <input
              type="text"
              value={optionVal}
              onChange={(e) => setOptionVal(e.target.value)}
              className="mt-1 w-32 rounded border border-onyx-border bg-slate-950/80 px-2 py-1 font-mono text-xs text-slate-100"
            />
          </div>
          <button
            type="button"
            onClick={() => void handleValidateOption()}
            className="rounded border border-cyan-600/70 bg-cyan-950/60 px-3 py-1.5 text-xs font-medium text-cyan-200 hover:bg-cyan-900/60"
          >
            Validate Option
          </button>
          <div className="ml-auto">
            <input
              type="search"
              placeholder="Filter allow-list…"
              value={optionSearch}
              onChange={(e) => setOptionSearch(e.target.value)}
              className="rounded border border-onyx-border bg-slate-950/80 px-2.5 py-1 text-xs text-slate-100"
            />
          </div>
        </div>

        {optReport && (
          <div className="mb-3 space-y-1">
            {(optReport.findings ?? []).map((f, idx) => (
              <div
                key={`${f.option}-${idx}`}
                className={`rounded border px-3 py-1.5 text-xs ${
                  f.status === "rejected"
                    ? "border-rose-700/70 bg-rose-950/40 text-rose-200"
                    : f.status === "warning"
                      ? "border-amber-700/70 bg-amber-950/40 text-amber-200"
                      : "border-emerald-700/70 bg-emerald-950/40 text-emerald-200"
                }`}
              >
                <span className="font-mono font-semibold">
                  {f.option} {f.value}
                </span>{" "}
                — [{f.status.toUpperCase()}] {f.message}
              </div>
            ))}
          </div>
        )}

        <div className="max-h-72 overflow-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-onyx-border text-[11px] uppercase tracking-wider text-slate-400">
              <tr>
                <th className="py-1.5 pr-3">Option</th>
                <th className="py-1.5 pr-3">Scope</th>
                <th className="py-1.5 pr-3">Default / Bounds</th>
                <th className="py-1.5 pr-3">Deviation</th>
                <th className="py-1.5">Description</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-onyx-border/40">
              {filteredOptions.map((opt) => (
                <tr key={opt.option} className="hover:bg-slate-800/30">
                  <td className="py-1.5 pr-3 font-mono font-medium text-cyan-200">{opt.option}</td>
                  <td className="py-1.5 pr-3 font-mono text-[11px] text-slate-300">{opt.scope}</td>
                  <td className="py-1.5 pr-3 font-mono text-[11px] text-slate-300">
                    {opt.default_value}
                    {opt.allowed_values && opt.allowed_values.length > 0
                      ? ` (${opt.allowed_values.join("|")})`
                      : opt.min_value !== null && opt.min_value !== undefined
                        ? ` [${opt.min_value}..${opt.max_value}]`
                        : ""}
                  </td>
                  <td className="py-1.5 pr-3">
                    {opt.public_network_deviation ? (
                      <StatusBadge variant="warning" label="LAB DEVIATION" />
                    ) : (
                      <StatusBadge variant="ok" label="STANDARD" />
                    )}
                  </td>
                  <td className="py-1.5 text-slate-300">{opt.description}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Panel>

      {/* Active Topology Transport Comparison */}
      <Panel
        title="Active Topology Client & Bridge Transport Comparison"
        subtitle={
          activeTopology
            ? `Comparing bridge/client transport configurations in '${activeTopology.name}'`
            : "Load or select a topology in Network Architect to compare transport settings."
        }
        mode="real"
        source="/api/v1/topologies/{id}"
      >
        {topologyTransportNodes.length === 0 ? (
          <p className="text-xs text-slate-400">
            No bridge or Tor client nodes present in the currently selected topology.
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-onyx-border text-[11px] uppercase tracking-wider text-slate-400">
                <tr>
                  <th className="py-1.5 pr-3">Node</th>
                  <th className="py-1.5 pr-3">Kind</th>
                  <th className="py-1.5 pr-3">Transport</th>
                  <th className="py-1.5">Padding / Bridge Mode</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-onyx-border/40">
                {topologyTransportNodes.map((n) => (
                  <tr key={n.id}>
                    <td className="py-1.5 pr-3 font-medium text-slate-100">{n.name}</td>
                    <td className="py-1.5 pr-3 font-mono text-[11px] text-slate-300">{n.kind}</td>
                    <td className="py-1.5 pr-3 font-mono text-[11px] text-cyan-300">
                      {n.kind === "bridge"
                        ? String(n.config?.transport ?? "none")
                        : n.config?.use_bridges
                          ? String(n.config?.bridge_transport ?? "none")
                          : "direct guard"}
                    </td>
                    <td className="py-1.5 font-mono text-[11px] text-slate-400">
                      {n.kind === "tor_client"
                        ? `padding=${String(n.config?.padding_mode ?? "default")} · use_bridges=${String(Boolean(n.config?.use_bridges))}`
                        : `or_port=${String(n.config?.or_port ?? "auto")}`}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Panel>
    </div>
  );
}
