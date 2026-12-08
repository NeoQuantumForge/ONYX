import { useState } from "react";
import { Save, Trash2 } from "lucide-react";
import { ProvenanceBadge } from "../../components/ProvenanceBadge";
import type { ExecutionMode, NodeModel, NodeUpdateRequest } from "../../types/api";
import { NODE_KIND_META } from "./palette";

interface NodeConfigFormProps {
  node: NodeModel;
  topologyVersion: number;
  disabled: boolean;
  onSave: (nodeId: string, body: NodeUpdateRequest, baseVersion: number) => Promise<void>;
  onDelete: (nodeId: string, baseVersion: number) => Promise<void>;
}

export function NodeConfigForm({
  node,
  topologyVersion,
  disabled,
  onSave,
  onDelete,
}: NodeConfigFormProps) {
  const [name, setName] = useState(node.name);
  const [execution, setExecution] = useState<ExecutionMode>(node.execution);
  const [tagsText, setTagsText] = useState((node.tags ?? []).join(", "));
  const [config, setConfig] = useState<Record<string, unknown>>({ ...(node.config ?? {}) });
  const [archX, setArchX] = useState(String(Math.round(node.layout?.architect?.[0] ?? 0)));
  const [archY, setArchY] = useState(String(Math.round(node.layout?.architect?.[1] ?? 0)));
  const [lat, setLat] = useState(
    node.layout?.globe ? String(node.layout.globe.lat) : ""
  );
  const [lon, setLon] = useState(
    node.layout?.globe ? String(node.layout.globe.lon) : ""
  );
  const [geoBasis, setGeoBasis] = useState<"illustrative" | "declared">(
    node.layout?.globe?.basis ?? "illustrative"
  );
  const [dirty, setDirty] = useState(false);
  const [editBaseVersion, setEditBaseVersion] = useState(topologyVersion);
  const [formError, setFormError] = useState<string | null>(null);

  const markDirty = () => {
    if (!dirty) {
      setEditBaseVersion(topologyVersion);
      setDirty(true);
    }
  };

  const setCfgField = (key: string, value: unknown) => {
    markDirty();
    setConfig((prev) => ({ ...prev, [key]: value }));
  };

  const meta = NODE_KIND_META[node.kind];
  const isRelay =
    node.kind === "guard_relay" || node.kind === "middle_relay" || node.kind === "exit_relay";

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setFormError(null);

    const parsedX = Number(archX);
    const parsedY = Number(archY);
    if (Number.isNaN(parsedX) || Number.isNaN(parsedY)) {
      setFormError("Architect X/Y coordinates must be valid numbers.");
      return;
    }

    let globe: { lat: number; lon: number; basis: "illustrative" | "declared" } | null = null;
    if (lat.trim() !== "" || lon.trim() !== "") {
      const parsedLat = Number(lat);
      const parsedLon = Number(lon);
      if (
        Number.isNaN(parsedLat) ||
        Number.isNaN(parsedLon) ||
        parsedLat < -90 ||
        parsedLat > 90 ||
        parsedLon < -180 ||
        parsedLon > 180
      ) {
        setFormError("Globe latitude must be [-90, 90] and longitude [-180, 180].");
        return;
      }
      globe = { lat: parsedLat, lon: parsedLon, basis: geoBasis };
    }

    const cleanedConfig: Record<string, unknown> = { ...config };
    if (typeof cleanedConfig.address === "string" && cleanedConfig.address.trim() === "") {
      cleanedConfig.address = null;
    }

    const tags = tagsText
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);

    try {
      await onSave(
        node.id,
        {
          name: name.trim(),
          execution,
          config: cleanedConfig,
          layout: {
            architect: [parsedX, parsedY],
            globe,
          },
          tags,
        },
        dirty ? editBaseVersion : topologyVersion
      );
      setDirty(false);
    } catch (err) {
      setFormError(err instanceof Error ? err.message : "Failed to save node");
    }
  };

  return (
    <form onSubmit={(e) => void handleSubmit(e)} className="space-y-3 text-xs">
      <div className="flex items-center justify-between gap-2 border-b border-onyx-border pb-2">
        <div>
          <div className="font-mono text-xs font-semibold text-slate-100">{meta.label}</div>
          <div className="font-mono text-[10px] text-slate-500">{node.id}</div>
        </div>
        <ProvenanceBadge mode={execution === "simulated" ? "simulated" : "real"} />
      </div>

      {dirty && (
        <div className="rounded border border-amber-700/60 bg-amber-950/40 px-2.5 py-1.5 font-mono text-[10px] text-amber-200">
          Unsaved edits captured at version v{editBaseVersion}
        </div>
      )}

      <div className="space-y-2">
        <label className="block">
          <span className="font-mono text-[10px] uppercase text-slate-400">Node Name</span>
          <input
            aria-label="Node Name"
            type="text"
            required
            value={name}
            onChange={(e) => {
              markDirty();
              setName(e.target.value);
            }}
            className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2.5 py-1.5 font-mono text-xs text-slate-100 focus:border-cyan-500 focus:outline-none"
          />
        </label>

        <label className="block">
          <span className="font-mono text-[10px] uppercase text-slate-400">Execution Mode</span>
          <select
            aria-label="Execution Mode"
            value={execution}
            onChange={(e) => {
              markDirty();
              setExecution(e.target.value as ExecutionMode);
            }}
            className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2.5 py-1.5 font-mono text-xs text-slate-100 focus:border-cyan-500 focus:outline-none"
          >
            {meta.allowedExecutions.map((exec) => (
              <option key={exec} value={exec}>
                {exec}
              </option>
            ))}
          </select>
        </label>

        <label className="block">
          <span className="font-mono text-[10px] uppercase text-slate-400">
            Pinned Lab IPv4 Address (optional)
          </span>
          <input
            aria-label="Pinned IPv4 Address"
            type="text"
            placeholder="Auto-assigned inside lab CIDR"
            value={String(config.address ?? "")}
            onChange={(e) => setCfgField("address", e.target.value)}
            className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2.5 py-1.5 font-mono text-xs text-slate-100 focus:border-cyan-500 focus:outline-none"
          />
        </label>
      </div>

      {/* Kind-specific protocol registry parameters */}
      <div className="space-y-2 rounded border border-slate-800 bg-onyx-bg/70 p-2.5">
        <div className="font-mono text-[10px] font-semibold uppercase tracking-wider text-cyan-300">
          Kind Parameters ({node.kind})
        </div>

        {isRelay && (
          <>
            <div className="grid grid-cols-2 gap-2">
              <label className="block">
                <span className="font-mono text-[10px] text-slate-400">ORPort</span>
                <input
                  type="number"
                  min={1024}
                  max={65535}
                  value={Number(config.or_port ?? 9001)}
                  onChange={(e) => setCfgField("or_port", Number(e.target.value))}
                  className="mt-0.5 w-full rounded border border-onyx-border bg-onyx-panel px-2 py-1 font-mono text-xs text-slate-100"
                />
              </label>
              <label className="block">
                <span className="font-mono text-[10px] text-slate-400">Requested Role</span>
                <select
                  value={String(config.requested_role ?? "middle")}
                  onChange={(e) => setCfgField("requested_role", e.target.value)}
                  className="mt-0.5 w-full rounded border border-onyx-border bg-onyx-panel px-2 py-1 font-mono text-xs text-slate-100"
                >
                  <option value="guard">guard</option>
                  <option value="middle">middle</option>
                  <option value="exit">exit</option>
                </select>
              </label>
            </div>
            <div className="grid grid-cols-2 gap-2">
              <label className="block">
                <span className="font-mono text-[10px] text-slate-400">Exit Policy</span>
                <select
                  value={String(config.exit_policy ?? "reject_all")}
                  onChange={(e) => setCfgField("exit_policy", e.target.value)}
                  className="mt-0.5 w-full rounded border border-onyx-border bg-onyx-panel px-2 py-1 font-mono text-xs text-slate-100"
                >
                  <option value="reject_all">reject_all</option>
                  <option value="lab_only">lab_only</option>
                </select>
              </label>
              <label className="block">
                <span className="font-mono text-[10px] text-slate-400">BW Rate (kbit/s)</span>
                <input
                  type="number"
                  min={64}
                  placeholder="Unlimited"
                  value={config.bandwidth_rate_kbit == null ? "" : String(config.bandwidth_rate_kbit)}
                  onChange={(e) =>
                    setCfgField(
                      "bandwidth_rate_kbit",
                      e.target.value === "" ? null : Number(e.target.value)
                    )
                  }
                  className="mt-0.5 w-full rounded border border-onyx-border bg-onyx-panel px-2 py-1 font-mono text-xs text-slate-100"
                />
              </label>
            </div>
            <label className="block">
              <span className="font-mono text-[10px] text-slate-400">MyFamily Group</span>
              <input
                type="text"
                placeholder="Optional family label"
                value={String(config.my_family ?? "")}
                onChange={(e) =>
                  setCfgField("my_family", e.target.value.trim() ? e.target.value : null)
                }
                className="mt-0.5 w-full rounded border border-onyx-border bg-onyx-panel px-2 py-1 font-mono text-xs text-slate-100"
              />
            </label>
            <div className="flex flex-wrap gap-3 pt-1">
              <label className="inline-flex items-center gap-1.5 font-mono text-[11px] text-slate-300">
                <input
                  type="checkbox"
                  checked={Boolean(config.hsdir)}
                  onChange={(e) => setCfgField("hsdir", e.target.checked)}
                />
                Request HSDir
              </label>
              <label className="inline-flex items-center gap-1.5 font-mono text-[11px] text-slate-300">
                <input
                  type="checkbox"
                  checked={Boolean(config.dos_mitigation)}
                  onChange={(e) => setCfgField("dos_mitigation", e.target.checked)}
                />
                DoS Mitigation
              </label>
            </div>
          </>
        )}

        {node.kind === "directory_authority" && (
          <div className="grid grid-cols-2 gap-2">
            <label className="block">
              <span className="font-mono text-[10px] text-slate-400">ORPort</span>
              <input
                type="number"
                value={Number(config.or_port ?? 5000)}
                onChange={(e) => setCfgField("or_port", Number(e.target.value))}
                className="mt-0.5 w-full rounded border border-onyx-border bg-onyx-panel px-2 py-1 font-mono text-xs text-slate-100"
              />
            </label>
            <label className="block">
              <span className="font-mono text-[10px] text-slate-400">DirPort</span>
              <input
                type="number"
                value={Number(config.dir_port ?? 7000)}
                onChange={(e) => setCfgField("dir_port", Number(e.target.value))}
                className="mt-0.5 w-full rounded border border-onyx-border bg-onyx-panel px-2 py-1 font-mono text-xs text-slate-100"
              />
            </label>
            <label className="col-span-2 block">
              <span className="font-mono text-[10px] text-slate-400">
                Voting Interval (seconds)
              </span>
              <input
                type="number"
                min={10}
                max={300}
                value={Number(config.v3_auth_voting_interval_s ?? 20)}
                onChange={(e) => setCfgField("v3_auth_voting_interval_s", Number(e.target.value))}
                className="mt-0.5 w-full rounded border border-onyx-border bg-onyx-panel px-2 py-1 font-mono text-xs text-slate-100"
              />
            </label>
          </div>
        )}

        {node.kind === "tor_client" && (
          <div className="space-y-2">
            <div className="grid grid-cols-2 gap-2">
              <label className="block">
                <span className="font-mono text-[10px] text-slate-400">SocksPort</span>
                <input
                  type="number"
                  value={Number(config.socks_port ?? 9050)}
                  onChange={(e) => setCfgField("socks_port", Number(e.target.value))}
                  className="mt-0.5 w-full rounded border border-onyx-border bg-onyx-panel px-2 py-1 font-mono text-xs text-slate-100"
                />
              </label>
              <label className="block">
                <span className="font-mono text-[10px] text-slate-400">Padding</span>
                <select
                  value={String(config.padding_mode ?? "default")}
                  onChange={(e) => setCfgField("padding_mode", e.target.value)}
                  className="mt-0.5 w-full rounded border border-onyx-border bg-onyx-panel px-2 py-1 font-mono text-xs text-slate-100"
                >
                  <option value="default">default</option>
                  <option value="reduced">reduced</option>
                  <option value="disabled">disabled</option>
                </select>
              </label>
            </div>
            <div className="flex flex-wrap gap-3">
              <label className="inline-flex items-center gap-1.5 font-mono text-[11px] text-slate-300">
                <input
                  type="checkbox"
                  checked={Boolean(config.requires_exit_traffic ?? true)}
                  onChange={(e) => setCfgField("requires_exit_traffic", e.target.checked)}
                />
                Exit Traffic
              </label>
              <label className="inline-flex items-center gap-1.5 font-mono text-[11px] text-slate-300">
                <input
                  type="checkbox"
                  checked={Boolean(config.use_bridges)}
                  onChange={(e) => setCfgField("use_bridges", e.target.checked)}
                />
                Use Bridges
              </label>
            </div>
            {Boolean(config.use_bridges) && (
              <label className="block">
                <span className="font-mono text-[10px] text-slate-400">Bridge Transport</span>
                <select
                  value={String(config.bridge_transport ?? "none")}
                  onChange={(e) => setCfgField("bridge_transport", e.target.value)}
                  className="mt-0.5 w-full rounded border border-onyx-border bg-onyx-panel px-2 py-1 font-mono text-xs text-slate-100"
                >
                  <option value="none">none</option>
                  <option value="obfs4">obfs4</option>
                  <option value="webtunnel">webtunnel</option>
                  <option value="snowflake">snowflake</option>
                </select>
              </label>
            )}
          </div>
        )}

        {node.kind === "bridge" && (
          <div className="grid grid-cols-2 gap-2">
            <label className="block">
              <span className="font-mono text-[10px] text-slate-400">ORPort</span>
              <input
                type="number"
                value={Number(config.or_port ?? 9001)}
                onChange={(e) => setCfgField("or_port", Number(e.target.value))}
                className="mt-0.5 w-full rounded border border-onyx-border bg-onyx-panel px-2 py-1 font-mono text-xs text-slate-100"
              />
            </label>
            <label className="block">
              <span className="font-mono text-[10px] text-slate-400">Transport</span>
              <select
                value={String(config.transport ?? "obfs4")}
                onChange={(e) => setCfgField("transport", e.target.value)}
                className="mt-0.5 w-full rounded border border-onyx-border bg-onyx-panel px-2 py-1 font-mono text-xs text-slate-100"
              >
                <option value="none">none</option>
                <option value="obfs4">obfs4</option>
                <option value="webtunnel">webtunnel</option>
                <option value="snowflake">snowflake</option>
              </select>
            </label>
          </div>
        )}

        {node.kind === "onion_service" && (
          <div className="space-y-2">
            <div className="grid grid-cols-2 gap-2">
              <label className="block">
                <span className="font-mono text-[10px] text-slate-400">Virtual Port</span>
                <input
                  type="number"
                  value={Number(config.virtual_port ?? 80)}
                  onChange={(e) => setCfgField("virtual_port", Number(e.target.value))}
                  className="mt-0.5 w-full rounded border border-onyx-border bg-onyx-panel px-2 py-1 font-mono text-xs text-slate-100"
                />
              </label>
              <label className="block">
                <span className="font-mono text-[10px] text-slate-400">Target Port</span>
                <input
                  type="number"
                  value={Number(config.target_port ?? 8080)}
                  onChange={(e) => setCfgField("target_port", Number(e.target.value))}
                  className="mt-0.5 w-full rounded border border-onyx-border bg-onyx-panel px-2 py-1 font-mono text-xs text-slate-100"
                />
              </label>
            </div>
            <label className="block">
              <span className="font-mono text-[10px] text-slate-400">Target Lab Server</span>
              <input
                type="text"
                placeholder="e.g. server-01"
                value={String(config.target_server_node ?? "")}
                onChange={(e) =>
                  setCfgField("target_server_node", e.target.value.trim() ? e.target.value : null)
                }
                className="mt-0.5 w-full rounded border border-onyx-border bg-onyx-panel px-2 py-1 font-mono text-xs text-slate-100"
              />
            </label>
            <label className="inline-flex items-center gap-1.5 font-mono text-[11px] text-slate-300">
              <input
                type="checkbox"
                checked={Boolean(config.pow_defense_enabled)}
                onChange={(e) => setCfgField("pow_defense_enabled", e.target.checked)}
              />
              Enable v3 PoW Defence (if supported by Tor)
            </label>
          </div>
        )}

        {node.kind === "server" && (
          <div className="grid grid-cols-2 gap-2">
            <label className="block">
              <span className="font-mono text-[10px] text-slate-400">Service Type</span>
              <select
                value={String(config.service_type ?? "http")}
                onChange={(e) => setCfgField("service_type", e.target.value)}
                className="mt-0.5 w-full rounded border border-onyx-border bg-onyx-panel px-2 py-1 font-mono text-xs text-slate-100"
              >
                <option value="http">http</option>
                <option value="https">https</option>
                <option value="tcp_echo">tcp_echo</option>
                <option value="udp_echo">udp_echo</option>
                <option value="tcp_sink">tcp_sink</option>
                <option value="site_profile">site_profile</option>
              </select>
            </label>
            <label className="block">
              <span className="font-mono text-[10px] text-slate-400">Listen Port</span>
              <input
                type="number"
                value={Number(config.listen_port ?? 8080)}
                onChange={(e) => setCfgField("listen_port", Number(e.target.value))}
                className="mt-0.5 w-full rounded border border-onyx-border bg-onyx-panel px-2 py-1 font-mono text-xs text-slate-100"
              />
            </label>
          </div>
        )}

        {node.kind === "router" && (
          <div className="space-y-2">
            <label className="block">
              <span className="font-mono text-[10px] text-slate-400">Segment Name</span>
              <input
                type="text"
                value={String(config.segment_name ?? "")}
                onChange={(e) =>
                  setCfgField("segment_name", e.target.value.trim() ? e.target.value : null)
                }
                className="mt-0.5 w-full rounded border border-onyx-border bg-onyx-panel px-2 py-1 font-mono text-xs text-slate-100"
              />
            </label>
            <label className="inline-flex items-center gap-1.5 font-mono text-[11px] text-slate-300">
              <input
                type="checkbox"
                checked={Boolean(config.forwarding_enabled ?? true)}
                onChange={(e) => setCfgField("forwarding_enabled", e.target.checked)}
              />
              IP Forwarding Enabled
            </label>
          </div>
        )}

        {node.kind === "observer" && (
          <div className="grid grid-cols-2 gap-2">
            <label className="block">
              <span className="font-mono text-[10px] text-slate-400">Vantage Label</span>
              <input
                type="text"
                value={String(config.vantage_label ?? "")}
                onChange={(e) =>
                  setCfgField("vantage_label", e.target.value.trim() ? e.target.value : null)
                }
                className="mt-0.5 w-full rounded border border-onyx-border bg-onyx-panel px-2 py-1 font-mono text-xs text-slate-100"
              />
            </label>
            <label className="block">
              <span className="font-mono text-[10px] text-slate-400">Snaplen</span>
              <input
                type="number"
                min={64}
                max={262144}
                value={Number(config.capture_default_snaplen ?? 256)}
                onChange={(e) => setCfgField("capture_default_snaplen", Number(e.target.value))}
                className="mt-0.5 w-full rounded border border-onyx-border bg-onyx-panel px-2 py-1 font-mono text-xs text-slate-100"
              />
            </label>
          </div>
        )}

        {node.kind === "adversary" && (
          <div className="space-y-2">
            <label className="block">
              <span className="font-mono text-[10px] text-slate-400">Vantage Scope</span>
              <select
                value={String(config.vantage_scope ?? "local_passive")}
                onChange={(e) => setCfgField("vantage_scope", e.target.value)}
                className="mt-0.5 w-full rounded border border-onyx-border bg-onyx-panel px-2 py-1 font-mono text-xs text-slate-100"
              >
                <option value="local_passive">local_passive</option>
                <option value="relay_vantage">relay_vantage</option>
                <option value="correlating_observer">correlating_observer</option>
              </select>
            </label>
          </div>
        )}

        {(node.kind === "introduction_point" ||
          node.kind === "rendezvous_point" ||
          node.kind === "simulated_infrastructure") && (
          <div className="space-y-2">
            <label className="block">
              <span className="font-mono text-[10px] text-slate-400">Annotation</span>
              <textarea
                rows={2}
                value={String(config.annotation ?? "")}
                onChange={(e) => setCfgField("annotation", e.target.value)}
                className="mt-0.5 w-full rounded border border-onyx-border bg-onyx-panel px-2 py-1 font-mono text-xs text-slate-100"
              />
            </label>
            <label className="block">
              <span className="font-mono text-[10px] text-slate-400">Modelled Population</span>
              <input
                type="number"
                min={1}
                max={100000}
                value={Number(config.population_size ?? 1)}
                onChange={(e) => setCfgField("population_size", Number(e.target.value))}
                className="mt-0.5 w-full rounded border border-onyx-border bg-onyx-panel px-2 py-1 font-mono text-xs text-slate-100"
              />
            </label>
          </div>
        )}
      </div>

      {/* Dual-view layout coordinates */}
      <div className="space-y-2 rounded border border-slate-800 bg-onyx-bg/70 p-2.5">
        <div className="font-mono text-[10px] font-semibold uppercase tracking-wider text-slate-400">
          Dual-View Layout (Architect 2D / Globe 3D)
        </div>
        <div className="grid grid-cols-2 gap-2">
          <label className="block">
            <span className="font-mono text-[10px] text-slate-400">Architect X</span>
            <input
              type="number"
              value={archX}
              onChange={(e) => {
                markDirty();
                setArchX(e.target.value);
              }}
              className="mt-0.5 w-full rounded border border-onyx-border bg-onyx-panel px-2 py-1 font-mono text-xs text-slate-100"
            />
          </label>
          <label className="block">
            <span className="font-mono text-[10px] text-slate-400">Architect Y</span>
            <input
              type="number"
              value={archY}
              onChange={(e) => {
                markDirty();
                setArchY(e.target.value);
              }}
              className="mt-0.5 w-full rounded border border-onyx-border bg-onyx-panel px-2 py-1 font-mono text-xs text-slate-100"
            />
          </label>
        </div>
        <div className="grid grid-cols-3 gap-1.5">
          <label className="block">
            <span className="font-mono text-[10px] text-slate-400">Lat</span>
            <input
              type="text"
              placeholder="50.1"
              value={lat}
              onChange={(e) => {
                markDirty();
                setLat(e.target.value);
              }}
              className="mt-0.5 w-full rounded border border-onyx-border bg-onyx-panel px-1.5 py-1 font-mono text-xs text-slate-100"
            />
          </label>
          <label className="block">
            <span className="font-mono text-[10px] text-slate-400">Lon</span>
            <input
              type="text"
              placeholder="8.6"
              value={lon}
              onChange={(e) => {
                markDirty();
                setLon(e.target.value);
              }}
              className="mt-0.5 w-full rounded border border-onyx-border bg-onyx-panel px-1.5 py-1 font-mono text-xs text-slate-100"
            />
          </label>
          <label className="block">
            <span className="font-mono text-[10px] text-slate-400">Basis</span>
            <select
              value={geoBasis}
              onChange={(e) => {
                markDirty();
                setGeoBasis(e.target.value as "illustrative" | "declared");
              }}
              className="mt-0.5 w-full rounded border border-onyx-border bg-onyx-panel px-1 py-1 font-mono text-[11px] text-slate-100"
            >
              <option value="illustrative">illustrative</option>
              <option value="declared">declared</option>
            </select>
          </label>
        </div>
      </div>

      <label className="block">
        <span className="font-mono text-[10px] uppercase text-slate-400">
          Tags (comma-separated)
        </span>
        <input
          type="text"
          placeholder="entry, experiment-a"
          value={tagsText}
          onChange={(e) => {
            markDirty();
            setTagsText(e.target.value);
          }}
          className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2.5 py-1.5 font-mono text-xs text-slate-100"
        />
      </label>

      {formError && (
        <div className="rounded border border-rose-700/70 bg-rose-950/60 p-2 font-mono text-[11px] text-rose-200">
          {formError}
        </div>
      )}

      <div className="flex items-center justify-between gap-2 pt-1">
        <button
          type="button"
          disabled={disabled}
          onClick={() => void onDelete(node.id, topologyVersion)}
          className="inline-flex items-center gap-1 rounded border border-rose-700/70 bg-rose-950/50 px-2.5 py-1.5 font-mono text-[11px] text-rose-200 hover:bg-rose-900/60 disabled:opacity-50"
        >
          <Trash2 className="h-3.5 w-3.5" />
          Delete Node
        </button>

        <button
          type="submit"
          disabled={disabled}
          className="inline-flex items-center gap-1 rounded border border-cyan-600 bg-cyan-950/70 px-3 py-1.5 font-mono text-[11px] font-medium text-cyan-200 hover:bg-cyan-900/80 disabled:opacity-50"
        >
          <Save className="h-3.5 w-3.5" />
          Save Node
        </button>
      </div>
    </form>
  );
}
