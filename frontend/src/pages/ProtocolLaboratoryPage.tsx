import { useEffect, useMemo, useState } from "react";
import { DataTable, Panel, StatusBadge, type Column } from "../components/ui";
import { ProtocolQuickManager, TunnelAttackSuitePanel } from "../features/geo-lab";
import { useOperatorAuth } from "../hooks/useOperatorAuth";
import { onyxApi } from "../services/api";
import { useGeoStore } from "../stores/geoStore";
import { useTopologyStore } from "../stores/topologyStore";
import { useTorStore } from "../stores/torStore";
import { useUiStore } from "../stores/uiStore";
import type {
  BridgeLineValidationReport,
  NodeModel,
  TorOptionsValidationReport,
  TorrcAuditReport,
  TunnelRole,
  TunnelTransportId,
  WebTunnelPlanResponse,
} from "../types/api";

const SAMPLE_PRIVATE_OBFS4_BRIDGE =
  "Bridge obfs4 127.0.0.1:25001 AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA cert=AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA iat-mode=0";
const SAMPLE_PRIVATE_WEBTUNNEL_BRIDGE =
  "Bridge webtunnel 127.0.0.1:8443 AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA url=https://127.0.0.1:8443/onyx_lab_tunnel_01 ver=0.0.1";
const SAMPLE_PUBLIC_BRIDGE =
  "Bridge obfs4 198.51.100.42:443 AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA cert=AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA iat-mode=0";
const SAMPLE_PUBLIC_DIRAUTH_TORRC = [
  "TestingTorNetwork 1",
  "DirAuthority moria1 orport=9101 no-v2 v3ident=D586D18309DED4CD6D57C18FDB97EFA96D330566 128.31.0.39:9131 9695DFC35FFEB861329B9F1AB04C46397020CE31",
  "ExitPolicy reject *:*",
].join("\n");

export function ProtocolLaboratoryPage() {
  const { ensureAuthorized: ensureAuth } = useOperatorAuth();
  const activeTopology = useTopologyStore((s) => s.activeTopology);
  const loadTopology = useTopologyStore((s) => s.loadTopology);
  const geoNodes = useGeoStore((s) => s.nodes);
  const navigateWithContext = useUiStore((s) => s.navigateWithContext);
  const transports = useTorStore((s) => s.transports);
  const tunnelLab = useTorStore((s) => s.tunnelLab);
  const busyAction = useTorStore((s) => s.busyAction);
  const honestyNotice = useTorStore((s) => s.transportsHonestyNotice);
  const torOptions = useTorStore((s) => s.torOptions);
  const loadProtocolCatalogue = useTorStore((s) => s.loadProtocolCatalogue);
  const loadTunnelLabState = useTorStore((s) => s.loadTunnelLabState);
  const runTunnelAction = useTorStore((s) => s.runTunnelAction);
  const launchTunnelAttack = useTorStore((s) => s.launchTunnelAttack);

  const [optionSearch, setOptionSearch] = useState("");
  const [optionKey, setOptionKey] = useState("ConnectionPadding");
  const [optionVal, setOptionVal] = useState("auto");
  const [optReport, setOptReport] = useState<TorOptionsValidationReport | null>(null);

  const [bridgeInput, setBridgeInput] = useState(SAMPLE_PRIVATE_OBFS4_BRIDGE);
  const [bridgeReport, setBridgeReport] = useState<BridgeLineValidationReport | null>(null);

  const [torrcInput, setTorrcInput] = useState(SAMPLE_PUBLIC_DIRAUTH_TORRC);
  const [torrcReport, setTorrcReport] = useState<TorrcAuditReport | null>(null);
  const [wtBridgeIp, setWtBridgeIp] = useState("127.0.0.1");
  const [wtHttpsPort, setWtHttpsPort] = useState("8443");
  const [wtBackendPort, setWtBackendPort] = useState("15000");
  const [wtPlan, setWtPlan] = useState<WebTunnelPlanResponse | null>(null);
  const [wtBusy, setWtBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [tunnelNotice, setTunnelNotice] = useState<string | null>(null);
  const [cardDrafts, setCardDrafts] = useState<
    Record<
      string,
      {
        role?: TunnelRole;
        iat_mode?: number;
        padding_mode?: "default" | "reduced" | "disabled";
        front_domain?: string;
        secret_path?: string;
        stun_server?: string;
      }
    >
  >({});

  useEffect(() => {
    void loadProtocolCatalogue();
    void loadTunnelLabState();
  }, [loadProtocolCatalogue, loadTunnelLabState]);

  const handleCardTunnelAction = async (
    transportId: TunnelTransportId,
    action: "start" | "stop" | "probe" | "configure"
  ) => {
    if (!ensureAuth()) return;
    setActionError(null);
    setTunnelNotice(null);
    const draft = cardDrafts[transportId] ?? {};
    try {
      const res = await runTunnelAction({
        transport: transportId,
        action,
        role: draft.role ?? null,
        iat_mode: draft.iat_mode ?? null,
        padding_mode: draft.padding_mode ?? null,
        front_domain: draft.front_domain ?? null,
        secret_path: draft.secret_path ?? null,
        stun_server: draft.stun_server ?? null,
        topology_id: activeTopology?.id ?? null,
      });
      setTunnelNotice(
        `${res.session.name}: ${action.toUpperCase()} completed (${res.session.execution_mode.toUpperCase()} · status ${res.session.status.toUpperCase()} · ${res.measurements_recorded} frames logged).`
      );
    } catch (err) {
      setActionError(err instanceof Error ? err.message : `Tunnel ${action} failed`);
    }
  };

  const handleCardQuickAttack = async (transportId: TunnelTransportId) => {
    if (!ensureAuth()) return;
    setActionError(null);
    setTunnelNotice(null);
    const draft = cardDrafts[transportId] ?? {};
    try {
      const res = await launchTunnelAttack({
        attack_type: "active_probing_dpi",
        transport: transportId,
        role: draft.role ?? "bridge",
        iat_mode: draft.iat_mode ?? null,
        intensity: 0.75,
        topology_id: activeTopology?.id ?? null,
      });
      setTunnelNotice(
        `Triggered ${res.attack.title} on ${res.attack.transport}/${res.attack.role} (${res.measurements_recorded} frames pushed to Tunnel Observatory & Perf Lab).`
      );
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Tunnel attack failed");
    }
  };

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

  const handlePlanWebTunnel = async () => {
    if (!ensureAuth()) return;
    setActionError(null);
    setWtBusy(true);
    try {
      const res = await onyxApi.planWebTunnelOffline({
        bridge_ip: wtBridgeIp.trim(),
        https_port: Number(wtHttpsPort) || 8443,
        backend_port: Number(wtBackendPort) || 15000,
        provision_pki: true,
      });
      setWtPlan(res);
      setBridgeInput(res.bridge_line);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "WebTunnel offline plan failed");
    } finally {
      setWtBusy(false);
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

      {/* Direct Protocol & Pluggable Transport Apply Controls */}
      <ProtocolQuickManager />

      {/* Synced Active Topology Node Protocol & Transport Matrix */}
      {activeTopology && (activeTopology.nodes ?? []).length > 0 && (
        <Panel
          title={`Synced Active Topology Transport Matrix — ${activeTopology.name}`}
          subtitle="Live per-node transport, bridge, padding, and Equi-X PoW posture synchronized with Globe Mode & Network Architect."
          mode="real"
          source="network.topology"
          actions={
            <button
              type="button"
              onClick={() => void loadTopology(activeTopology.id)}
              className="rounded border border-slate-700 bg-onyx-bg px-2 py-0.5 font-mono text-[10px] text-slate-300 hover:border-cyan-500"
            >
              Sync Topology
            </button>
          }
        >
          <DataTable
            rows={activeTopology.nodes ?? []}
            rowKey={(n) => n.id}
            searchPlaceholder="Filter node, kind, country, or transport…"
            searchFilter={(n, q) =>
              `${n.name} ${n.kind} ${geoNodes[n.id]?.country_code ?? ""} ${String(n.config?.transport ?? n.config?.bridge_transport ?? "")}`
                .toLowerCase()
                .includes(q)
            }
            maxHeightClassName="max-h-56"
            columns={
              [
                {
                  key: "name",
                  header: "Node",
                  sortValue: (n) => n.name,
                  render: (n) => (
                    <button
                      type="button"
                      onClick={() => navigateWithContext("network-architect", { nodeId: n.id })}
                      className="font-mono font-semibold text-cyan-300 hover:underline"
                    >
                      {n.name}
                    </button>
                  ),
                },
                {
                  key: "kind",
                  header: "Role",
                  sortValue: (n) => n.kind,
                  render: (n) => <span className="font-mono text-slate-300">{n.kind}</span>,
                },
                {
                  key: "country",
                  header: "Country",
                  sortValue: (n) => geoNodes[n.id]?.country_code ?? "",
                  render: (n) => (
                    <span className="font-mono text-slate-200">
                      {geoNodes[n.id]?.country_code ?? "—"}
                    </span>
                  ),
                },
                {
                  key: "pt",
                  header: "Transport / Bridge",
                  sortValue: (n) => String(n.config?.transport ?? n.config?.bridge_transport ?? "direct"),
                  render: (n) => (
                    <span className="font-mono text-emerald-300">
                      {String(n.config?.transport ?? n.config?.bridge_transport ?? "standard Tor")}
                    </span>
                  ),
                },
                {
                  key: "padding",
                  header: "Padding / PoW",
                  render: (n) => (
                    <span className="font-mono text-[11px] text-slate-300">
                      {n.kind === "tor_client"
                        ? `padding:${String(n.config?.padding_mode ?? "default")}`
                        : n.kind === "onion_service"
                          ? `pow:${n.config?.pow_defense_enabled ? "ON" : "OFF"}`
                          : "—"}
                    </span>
                  ),
                },
              ] as Column<NodeModel>[]
            }
          />
        </Panel>
      )}

      {/* Interactive Pluggable Transport Control Matrix (No Inspect-Only Dead Ends) */}
      <Panel
        title="Interactive Pluggable Transport Control & Capability Matrix"
        subtitle="Configure roles, IAT obfuscation, fronting/STUN parameters, and run Start / Probe / Attack directly across Plain Tor, obfs4, WebTunnel, Snowflake, and meek."
        mode="real"
        source="/api/v1/protocols/transports"
      >
        {tunnelNotice && (
          <div className="mb-3 rounded border border-emerald-700/60 bg-emerald-950/40 px-3 py-1.5 font-mono text-[11px] text-emerald-200">
            {tunnelNotice}
          </div>
        )}
        <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
          {transports.map((t) => {
            const tid = t.id as TunnelTransportId;
            const sess = tunnelLab?.sessions.find((s) => s.transport === tid);
            const draft = cardDrafts[tid] ?? {};
            const currentRole: TunnelRole = draft.role ?? sess?.role ?? "bridge";
            const currentIat = draft.iat_mode ?? sess?.iat_mode ?? 0;
            const currentPadding = draft.padding_mode ?? sess?.padding_mode ?? "default";
            const currentFront = draft.front_domain ?? sess?.front_domain ?? "";
            const currentPath = draft.secret_path ?? sess?.secret_path ?? "";
            const currentStun = draft.stun_server ?? sess?.stun_server ?? "";

            return (
              <div
                key={t.id}
                data-testid={`transport-card-${t.id}`}
                className="space-y-2.5 rounded-lg border border-onyx-border bg-onyx-surface/70 p-3.5 text-xs"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="font-semibold text-slate-100">{t.name}</div>
                  <div className="flex flex-wrap items-center gap-1.5">
                    <StatusBadge
                      variant={
                        sess?.status === "running"
                          ? "ok"
                          : sess?.status === "degraded"
                            ? "warning"
                            : sess?.status === "blocked"
                              ? "failed"
                              : "stopped"
                      }
                      label={(sess?.status ?? "ready").toUpperCase()}
                    />
                    <StatusBadge
                      variant={t.available ? "available" : "info"}
                      label={t.available ? "LIVE BINARY" : "LAB SIMULATION"}
                    />
                  </div>
                </div>
                <p className="text-[11px] text-cyan-200/90">{t.wire_protocol}</p>
                <div className="font-mono text-[10px] text-slate-400">
                  Binary: {t.binary_name ?? "lab-emulated"}{" "}
                  {t.binary_version
                    ? `(${t.binary_version})`
                    : t.binary_path
                      ? `(${t.binary_path})`
                      : "(interactive lab simulator)"}
                </div>

                {/* Live Telemetry Strip from Backend Tunnel Lab */}
                {sess && (
                  <div className="grid grid-cols-4 gap-1.5 rounded border border-slate-800 bg-onyx-bg/80 p-2 font-mono text-[10px]">
                    <div>
                      <div className="text-slate-500">RTT</div>
                      <div className="text-cyan-300">{sess.last_rtt_ms} ms</div>
                    </div>
                    <div>
                      <div className="text-slate-500">GOODPUT</div>
                      <div className="text-emerald-300">{sess.last_goodput_mbps} Mb/s</div>
                    </div>
                    <div>
                      <div className="text-slate-500">DPI DETECT</div>
                      <div className="text-rose-300">{sess.dpi_detectability_pct}%</div>
                    </div>
                    <div>
                      <div className="text-slate-500">WF TOP-1</div>
                      <div className="text-amber-300">{sess.wf_accuracy_pct}%</div>
                    </div>
                  </div>
                )}

                {/* Interactive Parameters */}
                <div className="grid grid-cols-3 gap-1.5 font-mono text-[10px]">
                  <label className="block">
                    <span className="text-slate-400">Role</span>
                    <select
                      aria-label={`${t.id} role`}
                      value={currentRole}
                      onChange={(e) =>
                        setCardDrafts((prev) => ({
                          ...prev,
                          [tid]: { ...prev[tid], role: e.target.value as TunnelRole },
                        }))
                      }
                      className="mt-0.5 w-full rounded border border-slate-700 bg-onyx-bg px-1.5 py-1 text-[10px] text-slate-200"
                    >
                      <option value="bridge">bridge</option>
                      <option value="proxy">proxy</option>
                      <option value="guard">guard</option>
                      <option value="middle">middle</option>
                      <option value="exit">exit</option>
                      <option value="client">client</option>
                    </select>
                  </label>
                  <label className="block">
                    <span className="text-slate-400">IAT Mode</span>
                    <select
                      aria-label={`${t.id} iat`}
                      value={currentIat}
                      onChange={(e) =>
                        setCardDrafts((prev) => ({
                          ...prev,
                          [tid]: { ...prev[tid], iat_mode: Number(e.target.value) },
                        }))
                      }
                      className="mt-0.5 w-full rounded border border-slate-700 bg-onyx-bg px-1.5 py-1 text-[10px] text-slate-200"
                    >
                      <option value={0}>iat=0 (off)</option>
                      <option value={1}>iat=1 (burst)</option>
                      <option value={2}>iat=2 (full)</option>
                    </select>
                  </label>
                  <label className="block">
                    <span className="text-slate-400">Padding</span>
                    <select
                      aria-label={`${t.id} padding`}
                      value={currentPadding}
                      onChange={(e) =>
                        setCardDrafts((prev) => ({
                          ...prev,
                          [tid]: {
                            ...prev[tid],
                            padding_mode: e.target.value as "default" | "reduced" | "disabled",
                          },
                        }))
                      }
                      className="mt-0.5 w-full rounded border border-slate-700 bg-onyx-bg px-1.5 py-1 text-[10px] text-slate-200"
                    >
                      <option value="default">default</option>
                      <option value="reduced">reduced</option>
                      <option value="disabled">disabled</option>
                    </select>
                  </label>
                </div>

                {(tid === "webtunnel" || tid === "snowflake" || tid === "meek") && (
                  <div className="grid grid-cols-2 gap-1.5 font-mono text-[10px]">
                    <label className="block">
                      <span className="text-slate-400">
                        {tid === "snowflake" ? "Broker Front" : "Front Domain"}
                      </span>
                      <input
                        type="text"
                        value={currentFront}
                        onChange={(e) =>
                          setCardDrafts((prev) => ({
                            ...prev,
                            [tid]: { ...prev[tid], front_domain: e.target.value },
                          }))
                        }
                        className="mt-0.5 w-full rounded border border-slate-700 bg-onyx-bg px-1.5 py-1 text-[10px] text-slate-200"
                      />
                    </label>
                    <label className="block">
                      <span className="text-slate-400">
                        {tid === "snowflake" ? "STUN / ICE" : "Secret / Poll Path"}
                      </span>
                      <input
                        type="text"
                        value={tid === "snowflake" ? currentStun : currentPath}
                        onChange={(e) =>
                          setCardDrafts((prev) => ({
                            ...prev,
                            [tid]:
                              tid === "snowflake"
                                ? { ...prev[tid], stun_server: e.target.value }
                                : { ...prev[tid], secret_path: e.target.value },
                          }))
                        }
                        className="mt-0.5 w-full rounded border border-slate-700 bg-onyx-bg px-1.5 py-1 text-[10px] text-slate-200"
                      />
                    </label>
                  </div>
                )}

                {/* Interactive Action Buttons */}
                <div className="flex flex-wrap items-center gap-1.5 pt-1 font-mono text-[10px]">
                  <button
                    type="button"
                    disabled={Boolean(busyAction)}
                    onClick={() => void handleCardTunnelAction(tid, "start")}
                    className="rounded border border-emerald-600/70 bg-emerald-950/60 px-2 py-1 font-semibold text-emerald-200 hover:bg-emerald-900/70 disabled:opacity-50"
                  >
                    Start / Simulate
                  </button>
                  <button
                    type="button"
                    disabled={Boolean(busyAction)}
                    onClick={() => void handleCardTunnelAction(tid, "probe")}
                    className="rounded border border-cyan-600/70 bg-cyan-950/60 px-2 py-1 text-cyan-200 hover:bg-cyan-900/70 disabled:opacity-50"
                  >
                    Run Probe
                  </button>
                  <button
                    type="button"
                    disabled={Boolean(busyAction)}
                    onClick={() => void handleCardTunnelAction(tid, "stop")}
                    className="rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-300 hover:bg-slate-800 disabled:opacity-50"
                  >
                    Stop
                  </button>
                  <button
                    type="button"
                    disabled={Boolean(busyAction)}
                    onClick={() => void handleCardQuickAttack(tid)}
                    className="rounded border border-rose-600/70 bg-rose-950/60 px-2 py-1 text-rose-200 hover:bg-rose-900/70 disabled:opacity-50"
                  >
                    DPI Attack
                  </button>
                  <button
                    type="button"
                    onClick={() => navigateWithContext("tunnel-observatory")}
                    className="ml-auto rounded border border-indigo-700/60 bg-indigo-950/50 px-2 py-1 text-indigo-200 hover:bg-indigo-900/60"
                  >
                    Observatory →
                  </button>
                </div>

                <div className="space-y-1 border-t border-slate-800/70 pt-1.5 text-[11px]">
                  <div>
                    <span className="font-semibold text-slate-300">Lab Requirements: </span>
                    <span className="text-slate-400">
                      {(t.server_requirements ?? []).join(" · ")}
                    </span>
                  </div>
                  <div>
                    <span className="font-semibold text-slate-300">Provenance &amp; Scope: </span>
                    <span className="text-slate-400">{(t.limitations ?? []).join(" ")}</span>
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      </Panel>

      {/* Full Interactive Tunnel Attack & Compromise Suite */}
      <TunnelAttackSuitePanel />

      {/* Phase 13 WebTunnel Offline Stretch: Lab-CA PKI & TLS Fronting Planner */}
      <Panel
        title="WebTunnel Offline Stretch — Lab-CA PKI & TLS 1.3 Fronting Planner"
        subtitle="Provisions a per-installation Lab Root CA (`0600` keys in ONYX_RUNTIME_DIR/pki), verifies SAN leaf certificates, and generates lab-contained WebTunnel fronting snippets."
        mode="real"
        source="POST /api/v1/protocols/webtunnel/plan"
      >
        <div className="space-y-3 text-xs">
          <div className="flex flex-wrap items-end gap-2">
            <div>
              <label className="mb-1 block font-mono text-[10px] text-slate-400">
                Lab Bridge IP (loopback or Lab CIDR)
              </label>
              <input
                type="text"
                value={wtBridgeIp}
                onChange={(e) => setWtBridgeIp(e.target.value)}
                className="w-40 rounded border border-onyx-border bg-slate-950/80 px-2 py-1.5 font-mono text-[11px] text-slate-100"
              />
            </div>
            <div>
              <label className="mb-1 block font-mono text-[10px] text-slate-400">HTTPS Port</label>
              <input
                type="number"
                value={wtHttpsPort}
                onChange={(e) => setWtHttpsPort(e.target.value)}
                className="w-24 rounded border border-onyx-border bg-slate-950/80 px-2 py-1.5 font-mono text-[11px] text-slate-100"
              />
            </div>
            <div>
              <label className="mb-1 block font-mono text-[10px] text-slate-400">Backend Port</label>
              <input
                type="number"
                value={wtBackendPort}
                onChange={(e) => setWtBackendPort(e.target.value)}
                className="w-24 rounded border border-onyx-border bg-slate-950/80 px-2 py-1.5 font-mono text-[11px] text-slate-100"
              />
            </div>
            <button
              type="button"
              disabled={wtBusy}
              onClick={() => void handlePlanWebTunnel()}
              className="rounded bg-onyx-accent px-3 py-1.5 font-mono text-xs font-semibold text-slate-950 hover:bg-cyan-300 disabled:opacity-50"
            >
              {wtBusy ? "Provisioning Lab CA…" : "Provision Lab-CA & Build WebTunnel Plan"}
            </button>
          </div>

          {wtPlan && (
            <div className="space-y-2.5 rounded border border-onyx-border bg-onyx-bg p-3 font-mono text-[11px]">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="text-slate-200">
                  Bridge URL: <span className="text-cyan-300">{wtPlan.bridge_url}</span>
                </div>
                <div className="flex flex-wrap gap-1.5">
                  <StatusBadge
                    variant={wtPlan.leaf_cert_verified ? "ok" : "warning"}
                    label={wtPlan.leaf_cert_verified ? "LAB-CA VERIFIED" : "CA PENDING"}
                  />
                  <StatusBadge
                    variant={wtPlan.fronting_proxy_ready ? "ok" : "unavailable"}
                    label={wtPlan.fronting_proxy_ready ? "TLS PROXY READY" : "PROXY UNAVAILABLE"}
                  />
                  <StatusBadge
                    variant={wtPlan.live_deployable ? "available" : "warning"}
                    label={wtPlan.live_deployable ? "DAEMONS READY" : "WEBTUNNEL BIN MISSING"}
                  />
                </div>
              </div>
              {wtPlan.lab_ca && (
                <div className="text-[10px] text-slate-400">
                  Lab CA: {wtPlan.lab_ca.cert_path} · key perms {wtPlan.lab_ca.key_permissions_octal} ·
                  SHA-256 {wtPlan.lab_ca.sha256_fingerprint.slice(0, 16)}…
                </div>
              )}
              <div className="rounded border border-slate-800 bg-slate-950/80 p-2 text-[10px] text-emerald-200 break-all">
                {wtPlan.bridge_line}
              </div>
              {wtPlan.remedy && (
                <div className="text-[11px] font-sans text-amber-300">{wtPlan.remedy}</div>
              )}
            </div>
          )}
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
                onClick={() => setBridgeInput(SAMPLE_PRIVATE_WEBTUNNEL_BRIDGE)}
                className="rounded border border-onyx-border bg-onyx-surface px-2 py-1 text-[11px] text-slate-300 hover:border-onyx-accent"
              >
                Load Private WebTunnel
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
