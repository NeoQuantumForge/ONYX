import { useCallback, useEffect, useState } from "react";
import { ProvenanceBadge } from "../components/ProvenanceBadge";
import { MetricTile, Panel, StatusBadge } from "../components/ui";
import { BgpRaptorControls } from "../features/geo-lab";
import { ApiError, onyxApi } from "../services/api";
import { useGeoStore } from "../stores/geoStore";
import { useSystemStore } from "../stores/systemStore";
import { useTopologyStore } from "../stores/topologyStore";
import { useTorStore } from "../stores/torStore";
import { useUiStore } from "../stores/uiStore";
import type {
  AdversaryObservationsResponse,
  AdversaryProfileModel,
  AdversaryProfileResponse,
  VisibilityCheckResponse,
} from "../types/api";

type VantageChoice =
  | "client_uplink"
  | "relay_interfaces"
  | "server_uplink"
  | "exit_egress"
  | "bridge_port"
  | "link"
  | "loopback";

type DataSourceChoice =
  | "pcap_metadata"
  | "own_control_events"
  | "own_logs"
  | "interface_counters";

const VANTAGES: VantageChoice[] = [
  "client_uplink",
  "relay_interfaces",
  "server_uplink",
  "exit_egress",
  "bridge_port",
  "link",
  "loopback",
];

const DATA_SOURCES: DataSourceChoice[] = [
  "pcap_metadata",
  "own_control_events",
  "own_logs",
  "interface_counters",
];

const ALL_METADATA_FIELDS = [
  "packet_timestamps",
  "packet_sizes_ip",
  "tcp_segment_lengths",
  "tls_record_lengths",
  "connection_endpoints",
  "destination_host_port",
  "circuit_hop_neighbors",
  "orconn_events",
  "interface_byte_counters",
  "availability_metrics",
];

export function AdversaryConsolePage() {
  const auth = useSystemStore((s) => s.auth);
  const setAuthModalOpen = useUiStore((s) => s.setAuthModalOpen);
  const activeDeployment = useTorStore((s) => s.activeDeployment);
  const activeTopologyId = useTopologyStore((s) => s.activeTopologyId);
  const geoLoaded = useGeoStore((s) => s.loaded);
  const loadGeoState = useGeoStore((s) => s.loadGeoState);
  const bgpHijack = useGeoStore((s) => s.bgpHijack);
  const rpkiDefense = useGeoStore((s) => s.rpkiDefense);

  const [profiles, setProfiles] = useState<AdversaryProfileResponse[]>([]);
  const [selectedId, setSelectedId] = useState<string>("");
  const [observations, setObservations] = useState<AdversaryObservationsResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Visibility check tester state
  const [checkMode, setCheckMode] = useState<"vantage" | "ground_truth">("vantage");
  const [checkNode, setCheckNode] = useState("server-01");
  const [checkVantage, setCheckVantage] = useState<VantageChoice>("server_uplink");
  const [checkSource, setCheckSource] = useState<DataSourceChoice>("pcap_metadata");
  const [checkStep, setCheckStep] = useState<"inference" | "evaluation">("inference");
  const [checkResult, setCheckResult] = useState<
    | { kind: "allowed"; data: VisibilityCheckResponse }
    | { kind: "denied"; code: string; detail: string }
    | null
  >(null);

  // Custom profile creator state
  const [showCreator, setShowCreator] = useState(false);
  const [newId, setNewId] = useState("adv_custom_observer");
  const [newName, setNewName] = useState("Custom Laboratory Observer");
  const [newDesc, setNewDesc] = useState("Researcher-authored adversary profile scoped to a specific lab node.");
  const [newNode, setNewNode] = useState("guard-01");
  const [newVantage, setNewVantage] = useState<VantageChoice>("relay_interfaces");
  const [newSources, setNewSources] = useState<DataSourceChoice[]>(["pcap_metadata", "own_control_events"]);
  const [newMetadata, setNewMetadata] = useState<string[]>(["packet_timestamps", "packet_sizes_ip"]);
  const [newKnowledge, setNewKnowledge] = useState<"none" | "consensus" | "full_topology">("consensus");
  const [newCompute, setNewCompute] = useState<"commodity" | "cluster" | "unbounded">("commodity");

  const selectedProfile = profiles.find((p) => p.id === selectedId) ?? profiles[0] ?? null;
  const deployedNodes = activeDeployment?.nodes ?? [];
  const activeDeploymentId = activeDeployment?.id;

  const loadProfiles = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await onyxApi.listAdversaryProfiles();
      setProfiles(res.profiles);
      setSelectedId((prev) =>
        prev && res.profiles.some((p) => p.id === prev) ? prev : (res.profiles[0]?.id ?? "")
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load adversary profiles.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    onyxApi
      .listAdversaryProfiles()
      .then((res) => {
        if (cancelled) return;
        setProfiles(res.profiles);
        setSelectedId((prev) =>
          prev && res.profiles.some((p) => p.id === prev) ? prev : (res.profiles[0]?.id ?? "")
        );
      })
      .catch((err) => {
        if (cancelled) return;
        setError(err instanceof Error ? err.message : "Failed to load adversary profiles.");
      });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    if (!geoLoaded) {
      void loadGeoState(activeTopologyId);
    }
  }, [geoLoaded, activeTopologyId, loadGeoState]);

  const selectedProfileId = selectedProfile?.id ?? "";
  useEffect(() => {
    if (!selectedProfileId) return;
    let cancelled = false;
    onyxApi
      .getAdversaryObservations(selectedProfileId, {
        deployment_id: activeDeploymentId,
        limit: 30,
      })
      .then((res) => {
        if (!cancelled) setObservations(res);
      })
      .catch(() => {
        if (!cancelled) setObservations(null);
      });
    return () => {
      cancelled = true;
    };
  }, [selectedProfileId, activeDeploymentId]);

  const handleRunVisibilityCheck = async () => {
    if (!selectedProfile) return;
    setCheckResult(null);
    setError(null);
    try {
      const res = await onyxApi.checkAdversaryVisibility(selectedProfile.id, {
        deployment_id: activeDeployment?.id,
        node: checkMode === "vantage" ? checkNode : undefined,
        vantage: checkMode === "vantage" ? checkVantage : undefined,
        data_source: checkMode === "vantage" ? checkSource : "ground_truth",
        step: checkStep,
        request_ground_truth: checkMode === "ground_truth",
      });
      setCheckResult({ kind: "allowed", data: res });
    } catch (err) {
      if (err instanceof ApiError && err.status === 403) {
        setCheckResult({
          kind: "denied",
          code: err.code ?? "ADVERSARY_VISIBILITY_VIOLATION",
          detail: err.message,
        });
      } else {
        setError(err instanceof Error ? err.message : "Visibility check failed.");
      }
    }
  };

  const handleCreateProfile = async () => {
    if (!auth?.authenticated && auth?.auth_mode !== "local") {
      setAuthModalOpen(true);
      return;
    }
    setError(null);
    setNotice(null);
    const payload: AdversaryProfileModel = {
      id: newId.trim(),
      name: newName.trim(),
      description: newDesc.trim(),
      builtin: false,
      controlled_nodes: newNode.trim() ? [newNode.trim()] : [],
      observation_points: [
        {
          node: newNode.trim() || "guard-01",
          vantage: newVantage,
          data_sources: newSources.length > 0 ? newSources : ["pcap_metadata"],
        },
      ],
      metadata_available: newMetadata,
      network_knowledge: newKnowledge,
      computational_resources: newCompute,
      observation_duration_s: 1800,
      capabilities: ["observe"],
      assumptions: ["Custom laboratory adversary profile scoped to declared observation points."],
      limitations: [
        "Restricted strictly to declared observation_points by VisibilityContext.",
        "Laboratory model only; no real Tor relay or public user is affected.",
      ],
      expected_observations: [`Metadata from ${newNode.trim() || "guard-01"}:${newVantage}`],
      can_see: [`Declared sources (${newSources.join(", ")}) at ${newNode.trim() || "guard-01"}:${newVantage}`],
      cannot_see: ["Any node or vantage outside declared observation_points", "Ground truth during inference"],
    };
    try {
      const created = await onyxApi.createAdversaryProfile(payload);
      setNotice(`Created custom adversary profile '${created.profile.id}'.`);
      setShowCreator(false);
      await loadProfiles();
      setSelectedId(created.profile.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create adversary profile.");
    }
  };

  const handleDeleteProfile = async (profileId: string) => {
    if (!auth?.authenticated && auth?.auth_mode !== "local") {
      setAuthModalOpen(true);
      return;
    }
    setError(null);
    setNotice(null);
    try {
      await onyxApi.deleteAdversaryProfile(profileId);
      setNotice(`Deleted custom adversary profile '${profileId}'.`);
      await loadProfiles();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete profile.");
    }
  };

  const toggleSource = (src: DataSourceChoice) => {
    setNewSources((prev) => (prev.includes(src) ? prev.filter((s) => s !== src) : [...prev, src]));
  };

  const toggleMeta = (meta: string) => {
    setNewMetadata((prev) => (prev.includes(meta) ? prev.filter((m) => m !== meta) : [...prev, meta]));
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="font-mono text-lg font-bold tracking-tight text-slate-100">
              Adversary Console
            </h1>
            <ProvenanceBadge mode="simulated" />
            <StatusBadge variant="info" label="VISIBILITY ENFORCED" />
          </div>
          <p className="mt-0.5 text-xs text-slate-400">
            Adversary Model Engine profile editor and code-enforced VisibilityContext boundary
            inspector (ATTACK_LABORATORY.md §2).
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => void loadProfiles()}
            className="rounded border border-slate-700 bg-slate-900 px-3 py-1.5 font-mono text-xs text-slate-200 hover:border-cyan-500/60"
          >
            Refresh Profiles
          </button>
          <button
            type="button"
            onClick={() => setShowCreator((v) => !v)}
            className="rounded border border-cyan-500/50 bg-cyan-950/60 px-3 py-1.5 font-mono text-xs font-semibold text-cyan-200 hover:bg-cyan-900/60"
          >
            {showCreator ? "Close Editor" : "+ New Custom Profile"}
          </button>
        </div>
      </div>

      {error && (
        <div className="rounded-lg border border-rose-500/50 bg-rose-950/40 px-3 py-2 font-mono text-xs text-rose-200">
          {error}
        </div>
      )}
      {notice && (
        <div className="rounded-lg border border-emerald-500/40 bg-emerald-950/30 px-3 py-2 font-mono text-xs text-emerald-200">
          {notice}
        </div>
      )}

      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <MetricTile
          label="Total Profiles"
          value={String(profiles.length)}
          subtitle={`${profiles.filter((p) => p.builtin).length} built-in · ${profiles.filter((p) => !p.builtin).length} custom`}
          source="api:/adversary-profiles"
        />
        <MetricTile
          label="Selected Observation Points"
          value={selectedProfile ? String(selectedProfile.observation_points?.length ?? 0) : "—"}
          subtitle={selectedProfile ? selectedProfile.id : "Select a profile"}
          source="attacks.adversary"
        />
        <MetricTile
          label="Visible Captures"
          value={observations ? String(observations.visible_captures?.length ?? 0) : "—"}
          subtitle={
            observations ? `${observations.excluded_capture_count ?? 0} excluded by boundary` : "—"
          }
          source="attacks.visibility"
        />
        <MetricTile
          label="Visible Control Events"
          value={observations ? String(observations.visible_events?.length ?? 0) : "—"}
          subtitle={
            observations ? `${observations.excluded_event_count ?? 0} excluded by boundary` : "—"
          }
          source="attacks.visibility"
        />
      </div>

      {/* Phase 15: BGP Prefix Hijacking, Asymmetric RAPTOR & RPKI / Counter-RAPTOR Control Panel */}
      <Panel
        title="BGP Prefix Hijacking (RAPTOR) & RPKI / Counter-RAPTOR Defenses"
        actions={
          <div className="flex items-center gap-1.5">
            <ProvenanceBadge mode={bgpHijack.mode} />
            <StatusBadge
              variant={
                bgpHijack.active ? "failed" : rpkiDefense.enabled ? "ok" : "defined"
              }
              label={
                bgpHijack.active
                  ? "BGP HIJACK ACTIVE"
                  : rpkiDefense.enabled
                    ? "RPKI / ROV PROTECTED"
                    : "BGP IDLE"
              }
            />
          </div>
        }
      >
        <div className="space-y-3" data-testid="adversary-bgp-raptor-panel">
          <p className="text-xs text-slate-400">
            Announce a more-specific BGP prefix from a rogue Autonomous System via{" "}
            <code className="text-cyan-300">labd</code> routing rules to divert Guard/Exit traffic
            or asymmetric TCP ACK return paths (RAPTOR), then engage RPKI Route Origin Validation
            (ROV) &amp; Counter-RAPTOR guard weighting to deflect announcements and evacuate active
            ONYX circuits.
          </p>

          <BgpRaptorControls variant="adversary-console" />

          {rpkiDefense.guard_weights.length > 0 && (
            <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
              <div className="rounded border border-slate-800 bg-slate-950/70 p-2.5">
                <div className="mb-1.5 font-mono text-[10px] font-semibold uppercase text-emerald-300">
                  Counter-RAPTOR Guard Resilience Weights ({rpkiDefense.guard_weights.length})
                </div>
                <div className="space-y-1 font-mono text-[11px]">
                  {rpkiDefense.guard_weights.map((gw) => (
                    <div
                      key={gw.node_id}
                      className="flex items-center justify-between rounded border border-slate-800/80 bg-slate-900/60 px-2 py-1"
                    >
                      <span className="text-slate-200">
                        {gw.node_name} ({gw.country_code} · {gw.as_number})
                      </span>
                      <span className="text-emerald-300">
                        score {gw.resilience_score} · wt {(gw.selection_weight * 100).toFixed(1)}%
                      </span>
                    </div>
                  ))}
                </div>
              </div>

              <div className="rounded border border-slate-800 bg-slate-950/70 p-2.5">
                <div className="mb-1.5 font-mono text-[10px] font-semibold uppercase text-cyan-300">
                  RPKI ROA Table &amp; Deflected Announcements ({rpkiDefense.roa_entries.length}{" "}
                  ROAs)
                </div>
                {rpkiDefense.deflected_announcements.length > 0 ? (
                  <div className="space-y-1 font-mono text-[10px] text-emerald-200">
                    {rpkiDefense.deflected_announcements.slice(-4).map((def, idx) => (
                      <div
                        key={`${def.timestamp}-${idx}`}
                        className="rounded border border-emerald-700/50 bg-emerald-950/30 px-2 py-1"
                      >
                        <strong>{def.verdict.toUpperCase()}:</strong> {def.rogue_as} →{" "}
                        {def.announced_prefix} (expected {def.expected_origin_as}/
                        {def.max_length})
                      </div>
                    ))}
                  </div>
                ) : (
                  <div className="space-y-1 font-mono text-[10px] text-slate-400">
                    {rpkiDefense.roa_entries.slice(0, 4).map((roa) => (
                      <div
                        key={roa.node_id}
                        className="flex items-center justify-between rounded border border-slate-800/70 px-2 py-1"
                      >
                        <span className="text-slate-200">
                          {roa.node_name} ({roa.origin_as})
                        </span>
                        <span className={roa.roa_protected ? "text-emerald-300" : "text-slate-500"}>
                          {roa.prefix} · {roa.roa_protected ? "ROA ACTIVE" : "UNPROTECTED"}
                        </span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          )}
        </div>
      </Panel>

      {showCreator && (
        <Panel title="Create Custom Adversary Profile">
          <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
            <div>
              <label className="block font-mono text-[11px] text-slate-400">Profile ID</label>
              <input
                aria-label="Profile ID"
                value={newId}
                onChange={(e) => setNewId(e.target.value)}
                className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 font-mono text-xs text-slate-100"
              />
            </div>
            <div>
              <label className="block font-mono text-[11px] text-slate-400">Display Name</label>
              <input
                aria-label="Display Name"
                value={newName}
                onChange={(e) => setNewName(e.target.value)}
                className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 font-mono text-xs text-slate-100"
              />
            </div>
            <div>
              <label className="block font-mono text-[11px] text-slate-400">Network Knowledge</label>
              <select
                aria-label="Network Knowledge"
                value={newKnowledge}
                onChange={(e) =>
                  setNewKnowledge(e.target.value as "none" | "consensus" | "full_topology")
                }
                className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 font-mono text-xs text-slate-100"
              >
                <option value="none">none</option>
                <option value="consensus">consensus</option>
                <option value="full_topology">full_topology (lab-omniscient, unrealistic)</option>
              </select>
            </div>
            <div>
              <label className="block font-mono text-[11px] text-slate-400">Observation Node</label>
              <input
                aria-label="Observation Node"
                value={newNode}
                onChange={(e) => setNewNode(e.target.value)}
                list="deployed-node-suggestions"
                className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 font-mono text-xs text-slate-100"
              />
              <datalist id="deployed-node-suggestions">
                {deployedNodes.map((n) => (
                  <option key={n.node_id} value={n.node_name} />
                ))}
              </datalist>
            </div>
            <div>
              <label className="block font-mono text-[11px] text-slate-400">Vantage</label>
              <select
                aria-label="Profile Vantage"
                value={newVantage}
                onChange={(e) => setNewVantage(e.target.value as VantageChoice)}
                className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 font-mono text-xs text-slate-100"
              >
                {VANTAGES.map((v) => (
                  <option key={v} value={v}>
                    {v}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block font-mono text-[11px] text-slate-400">Compute Model</label>
              <select
                aria-label="Compute Model"
                value={newCompute}
                onChange={(e) =>
                  setNewCompute(e.target.value as "commodity" | "cluster" | "unbounded")
                }
                className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 font-mono text-xs text-slate-100"
              >
                <option value="commodity">commodity</option>
                <option value="cluster">cluster</option>
                <option value="unbounded">unbounded</option>
              </select>
            </div>
          </div>

          <div className="mt-3 grid grid-cols-1 gap-3 md:grid-cols-2">
            <div>
              <div className="font-mono text-[11px] text-slate-400">Permitted Data Sources</div>
              <div className="mt-1.5 flex flex-wrap gap-2">
                {DATA_SOURCES.map((src) => (
                  <label
                    key={src}
                    className="flex items-center gap-1.5 rounded border border-slate-800 bg-slate-950 px-2 py-1 font-mono text-[11px] text-slate-200"
                  >
                    <input
                      type="checkbox"
                      checked={newSources.includes(src)}
                      onChange={() => toggleSource(src)}
                    />
                    {src}
                  </label>
                ))}
              </div>
            </div>
            <div>
              <div className="font-mono text-[11px] text-slate-400">
                Declared Metadata (validated against sources)
              </div>
              <div className="mt-1.5 flex flex-wrap gap-1.5">
                {ALL_METADATA_FIELDS.map((meta) => (
                  <label
                    key={meta}
                    className="flex items-center gap-1 rounded border border-slate-800 bg-slate-950 px-2 py-0.5 font-mono text-[10px] text-slate-300"
                  >
                    <input
                      type="checkbox"
                      checked={newMetadata.includes(meta)}
                      onChange={() => toggleMeta(meta)}
                    />
                    {meta}
                  </label>
                ))}
              </div>
            </div>
          </div>

          <div className="mt-3">
            <label className="block font-mono text-[11px] text-slate-400">Description</label>
            <input
              value={newDesc}
              onChange={(e) => setNewDesc(e.target.value)}
              className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-100"
            />
          </div>

          <div className="mt-3 flex justify-end gap-2">
            <button
              type="button"
              onClick={() => void handleCreateProfile()}
              className="rounded border border-cyan-500 bg-cyan-600/20 px-4 py-1.5 font-mono text-xs font-semibold text-cyan-200 hover:bg-cyan-600/30"
            >
              Save Adversary Profile
            </button>
          </div>
        </Panel>
      )}

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        <div className="lg:col-span-4">
          <Panel title={`Adversary Profiles (${profiles.length})`}>
            {loading && profiles.length === 0 ? (
              <div className="py-6 text-center font-mono text-xs text-slate-400">
                Loading profiles...
              </div>
            ) : (
              <div className="space-y-2">
                {profiles.map((prof) => {
                  const active = selectedProfile?.id === prof.id;
                  return (
                    <button
                      key={prof.id}
                      type="button"
                      onClick={() => {
                        setSelectedId(prof.id);
                        setCheckResult(null);
                      }}
                      className={`w-full rounded-lg border p-2.5 text-left transition ${
                        active
                          ? "border-cyan-500/70 bg-cyan-950/30"
                          : "border-slate-800 bg-slate-950/60 hover:border-slate-700"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-mono text-xs font-semibold text-slate-100">
                          {prof.name}
                        </span>
                        <span
                          className={`rounded px-1.5 py-0.5 font-mono text-[10px] ${
                            prof.builtin
                              ? "border border-slate-700 bg-slate-900 text-slate-300"
                              : "border border-cyan-500/40 bg-cyan-950 text-cyan-300"
                          }`}
                        >
                          {prof.builtin ? "BUILTIN" : "CUSTOM"}
                        </span>
                      </div>
                      <div className="mt-1 font-mono text-[10px] text-slate-400">{prof.id}</div>
                      <div className="mt-1.5 flex flex-wrap gap-1">
                        {(prof.capabilities ?? []).map((cap) => (
                          <span
                            key={cap}
                            className="rounded border border-rose-500/30 bg-rose-950/30 px-1.5 py-0.5 font-mono text-[9px] text-rose-200"
                          >
                            {cap}
                          </span>
                        ))}
                      </div>
                    </button>
                  );
                })}
              </div>
            )}
          </Panel>
        </div>

        <div className="space-y-4 lg:col-span-8">
          {selectedProfile && (
            <>
              <Panel
                title={`${selectedProfile.name} (${selectedProfile.id})`}
                actions={
                  !selectedProfile.builtin ? (
                    <button
                      type="button"
                      onClick={() => void handleDeleteProfile(selectedProfile.id)}
                      className="rounded border border-rose-500/50 bg-rose-950/50 px-2.5 py-1 font-mono text-[11px] text-rose-200 hover:bg-rose-900/50"
                    >
                      Delete Custom Profile
                    </button>
                  ) : undefined
                }
              >
                <p className="text-xs text-slate-300">{selectedProfile.description}</p>

                <div className="mt-3 grid grid-cols-1 gap-3 md:grid-cols-3">
                  <div className="rounded border border-slate-800 bg-slate-950/70 p-2.5">
                    <div className="font-mono text-[10px] uppercase text-slate-400">
                      Network Knowledge
                    </div>
                    <div className="mt-1 font-mono text-xs font-semibold text-cyan-300">
                      {selectedProfile.network_knowledge}
                    </div>
                  </div>
                  <div className="rounded border border-slate-800 bg-slate-950/70 p-2.5">
                    <div className="font-mono text-[10px] uppercase text-slate-400">
                      Controlled Nodes
                    </div>
                    <div className="mt-1 font-mono text-xs text-slate-200">
                      {(selectedProfile.controlled_nodes ?? []).length > 0
                        ? (selectedProfile.controlled_nodes ?? []).join(", ")
                        : "None (passive observer)"}
                    </div>
                  </div>
                  <div className="rounded border border-slate-800 bg-slate-950/70 p-2.5">
                    <div className="font-mono text-[10px] uppercase text-slate-400">
                      Compute / Window
                    </div>
                    <div className="mt-1 font-mono text-xs text-slate-200">
                      {selectedProfile.computational_resources} ·{" "}
                      {selectedProfile.observation_duration_s}s
                    </div>
                  </div>
                </div>

                <div className="mt-3">
                  <div className="font-mono text-[11px] font-semibold text-slate-300">
                    Declared Observation Points (Visibility Boundary)
                  </div>
                  <div className="mt-1.5 space-y-1.5">
                    {(selectedProfile.observation_points ?? []).map((pt, idx) => (
                      <div
                        key={`${pt.node}-${pt.vantage}-${idx}`}
                        className="flex flex-wrap items-center justify-between gap-2 rounded border border-slate-800 bg-slate-950 px-2.5 py-1.5 font-mono text-xs"
                      >
                        <span className="text-cyan-300">
                          {pt.node} <span className="text-slate-500">→</span> {pt.vantage}
                        </span>
                        <div className="flex flex-wrap gap-1">
                          {pt.data_sources.map((ds) => (
                            <span
                              key={ds}
                              className="rounded border border-emerald-500/30 bg-emerald-950/40 px-1.5 py-0.5 text-[10px] text-emerald-200"
                            >
                              {ds}
                            </span>
                          ))}
                        </div>
                      </div>
                    ))}
                  </div>
                </div>

                <div className="mt-3 grid grid-cols-1 gap-3 md:grid-cols-2">
                  <div className="rounded border border-emerald-500/20 bg-emerald-950/10 p-2.5">
                    <div className="font-mono text-[10px] font-semibold uppercase text-emerald-300">
                      Can Observe
                    </div>
                    <ul className="mt-1 list-disc space-y-1 pl-4 text-xs text-slate-300">
                      {(selectedProfile.can_see ?? []).map((item, i) => (
                        <li key={i}>{item}</li>
                      ))}
                    </ul>
                  </div>
                  <div className="rounded border border-rose-500/20 bg-rose-950/10 p-2.5">
                    <div className="font-mono text-[10px] font-semibold uppercase text-rose-300">
                      Cannot Observe
                    </div>
                    <ul className="mt-1 list-disc space-y-1 pl-4 text-xs text-slate-300">
                      {(selectedProfile.cannot_see ?? []).map((item, i) => (
                        <li key={i}>{item}</li>
                      ))}
                    </ul>
                  </div>
                </div>

                <div className="mt-3 rounded border border-amber-500/30 bg-amber-950/20 p-2.5">
                  <div className="font-mono text-[10px] font-semibold uppercase text-amber-300">
                    Assumptions & Limitations
                  </div>
                  <ul className="mt-1 list-disc space-y-1 pl-4 text-xs text-amber-100/90">
                    {[...(selectedProfile.assumptions ?? []), ...(selectedProfile.limitations ?? [])].map(
                      (item, i) => (
                        <li key={i}>{item}</li>
                      )
                    )}
                  </ul>
                </div>
              </Panel>

              <Panel title="Code-Enforced VisibilityContext Boundary Check">
                <p className="text-xs text-slate-400">
                  Verify that requesting a capture/event outside this profile&apos;s observation
                  points or reading lab ground truth during inference is rejected with HTTP 403{" "}
                  <code className="text-rose-300">ADVERSARY_VISIBILITY_VIOLATION</code>.
                </p>

                <div className="mt-3 grid grid-cols-1 gap-2 md:grid-cols-4">
                  <div>
                    <label className="block font-mono text-[10px] text-slate-400">Check Mode</label>
                    <select
                      aria-label="Visibility Check Mode"
                      value={checkMode}
                      onChange={(e) => setCheckMode(e.target.value as "vantage" | "ground_truth")}
                      className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2 py-1.5 font-mono text-xs text-slate-100"
                    >
                      <option value="vantage">Node / Vantage / Source</option>
                      <option value="ground_truth">Ground-Truth Access</option>
                    </select>
                  </div>

                  {checkMode === "vantage" ? (
                    <>
                      <div>
                        <label className="block font-mono text-[10px] text-slate-400">Node</label>
                        <input
                          aria-label="Check Node"
                          value={checkNode}
                          onChange={(e) => setCheckNode(e.target.value)}
                          className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2 py-1.5 font-mono text-xs text-slate-100"
                        />
                      </div>
                      <div>
                        <label className="block font-mono text-[10px] text-slate-400">Vantage</label>
                        <select
                          aria-label="Check Vantage"
                          value={checkVantage}
                          onChange={(e) => setCheckVantage(e.target.value as VantageChoice)}
                          className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2 py-1.5 font-mono text-xs text-slate-100"
                        >
                          {VANTAGES.map((v) => (
                            <option key={v} value={v}>
                              {v}
                            </option>
                          ))}
                        </select>
                      </div>
                      <div>
                        <label className="block font-mono text-[10px] text-slate-400">
                          Data Source
                        </label>
                        <select
                          aria-label="Check Data Source"
                          value={checkSource}
                          onChange={(e) => setCheckSource(e.target.value as DataSourceChoice)}
                          className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2 py-1.5 font-mono text-xs text-slate-100"
                        >
                          {DATA_SOURCES.map((ds) => (
                            <option key={ds} value={ds}>
                              {ds}
                            </option>
                          ))}
                        </select>
                      </div>
                    </>
                  ) : (
                    <div>
                      <label className="block font-mono text-[10px] text-slate-400">
                        Pipeline Step
                      </label>
                      <select
                        aria-label="Pipeline Step"
                        value={checkStep}
                        onChange={(e) =>
                          setCheckStep(e.target.value as "inference" | "evaluation")
                        }
                        className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2 py-1.5 font-mono text-xs text-slate-100"
                      >
                        <option value="inference">inference (must deny)</option>
                        <option value="evaluation">evaluation (scoring allowed)</option>
                      </select>
                    </div>
                  )}
                </div>

                <div className="mt-3 flex items-center gap-3">
                  <button
                    type="button"
                    onClick={() => void handleRunVisibilityCheck()}
                    className="rounded border border-cyan-500/60 bg-cyan-950/60 px-3 py-1.5 font-mono text-xs font-semibold text-cyan-200 hover:bg-cyan-900/60"
                  >
                    Test Visibility Enforcement
                  </button>
                  {checkResult?.kind === "allowed" && (
                    <span
                      data-testid="visibility-check-result"
                      className="rounded border border-emerald-500/50 bg-emerald-950/50 px-2.5 py-1 font-mono text-xs text-emerald-200"
                    >
                      ALLOWED — {checkResult.data.reason}
                    </span>
                  )}
                  {checkResult?.kind === "denied" && (
                    <span
                      data-testid="visibility-check-result"
                      className="rounded border border-rose-500/60 bg-rose-950/60 px-2.5 py-1 font-mono text-xs text-rose-200"
                    >
                      BLOCKED ({checkResult.code}) — {checkResult.detail}
                    </span>
                  )}
                </div>
              </Panel>

              <Panel title="Visibility-Filtered Live Observations">
                {observations ? (
                  <div className="space-y-2 text-xs">
                    <div className="font-mono text-[11px] text-slate-400">
                      Showing {observations.visible_captures?.length ?? 0} permitted capture(s) (
                      {observations.excluded_capture_count ?? 0} excluded) and{" "}
                      {observations.visible_events?.length ?? 0} permitted control event(s) (
                      {observations.excluded_event_count ?? 0} excluded).
                    </div>
                    {(observations.visible_captures ?? []).length > 0 ? (
                      <div className="overflow-x-auto">
                        <table className="w-full text-left font-mono text-xs">
                          <thead className="border-b border-slate-800 text-[10px] uppercase text-slate-400">
                            <tr>
                              <th className="py-1.5 pr-3">Capture ID</th>
                              <th className="py-1.5 pr-3">Node</th>
                              <th className="py-1.5 pr-3">Vantage</th>
                              <th className="py-1.5 pr-3">Packets</th>
                              <th className="py-1.5">Status</th>
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-slate-800/70">
                            {(observations.visible_captures ?? []).map((cap, idx) => (
                              <tr key={String(cap.id ?? idx)}>
                                <td className="py-1.5 pr-3 text-cyan-300">{String(cap.id)}</td>
                                <td className="py-1.5 pr-3 text-slate-200">
                                  {String(cap.node_name ?? cap.node_id ?? "—")}
                                </td>
                                <td className="py-1.5 pr-3 text-slate-300">
                                  {String(cap.vantage ?? "—")}
                                </td>
                                <td className="py-1.5 pr-3 text-slate-300">
                                  {String(cap.packets ?? 0)}
                                </td>
                                <td className="py-1.5 text-slate-300">
                                  {String(cap.status ?? "—")}
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    ) : (
                      <div className="rounded border border-slate-800 bg-slate-950/60 p-3 font-mono text-xs text-slate-400">
                        No captures currently match this adversary profile&apos;s permitted
                        observation points.
                      </div>
                    )}
                  </div>
                ) : (
                  <div className="font-mono text-xs text-slate-400">
                    Select a profile to inspect filtered observations.
                  </div>
                )}
              </Panel>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
