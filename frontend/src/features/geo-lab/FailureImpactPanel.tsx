import { useCallback, useEffect, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { AlertTriangle, Cable, RefreshCw, Satellite, Scissors } from "lucide-react";
import { DataTable, type Column } from "../../components/ui/DataTable";
import { MetricTile } from "../../components/ui/MetricTile";
import { StatusBadge } from "../../components/ui/StatusBadge";
import { useOperatorAuth } from "../../hooks/useOperatorAuth";
import { onyxApi } from "../../services/api";
import { useGeoStore } from "../../stores/geoStore";
import { useTopologyStore } from "../../stores/topologyStore";
import { useUiStore } from "../../stores/uiStore";
import type {
  FailureImpactCableRow,
  FailureImpactCountryRow,
  FailureImpactLinkRow,
  FailureImpactNodeRow,
  FailureImpactReportResponse,
  FailureImpactSatelliteRow,
} from "../../types/api";

type ImpactTab = "cables" | "satellites" | "links" | "nodes" | "countries";

const DARK_TOOLTIP_STYLE = {
  backgroundColor: "#0b1120",
  border: "1px solid #334155",
  borderRadius: "6px",
  color: "#e2e8f0",
  fontSize: "11px",
  fontFamily: "monospace",
};

/**
 * Live Failure Impact Modeling Panel across Submarine Cables, Satellites, Links, Nodes, and Countries.
 * Shows rerouting, latency spikes, packet loss, bandwidth capacity shifts, and one-click fault injection.
 */
export function FailureImpactPanel() {
  const { ensureAuthorized } = useOperatorAuth();
  const activeTopologyId = useTopologyStore((s) => s.activeTopologyId);
  const version = useTopologyStore((s) => s.version);
  const cablesState = useGeoStore((s) => s.cables);
  const satellitesState = useGeoStore((s) => s.satellites);
  const bgpHijack = useGeoStore((s) => s.bgpHijack);
  const censorship = useGeoStore((s) => s.censorship);
  const toggleCable = useGeoStore((s) => s.toggleCable);
  const toggleSatellite = useGeoStore((s) => s.toggleSatellite);
  const openCountryDossier = useUiStore((s) => s.openCountryDossier);

  const [report, setReport] = useState<FailureImpactReportResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [tab, setTab] = useState<ImpactTab>("cables");

  const loadImpact = useCallback(async () => {
    setLoading(true);
    try {
      const data = await onyxApi.getFailureImpact(activeTopologyId);
      setReport(data);
    } catch {
      // ignore transient errors
    } finally {
      setLoading(false);
    }
  }, [activeTopologyId]);

  useEffect(() => {
    void loadImpact();
  }, [loadImpact, version, cablesState, satellitesState, bgpHijack.active, censorship]);

  const summary = report?.summary;

  const cableColumns: Column<FailureImpactCableRow>[] = [
    {
      key: "name",
      header: "Submarine Cable",
      sortValue: (r) => r.name,
      render: (r) => (
        <div>
          <div className="font-semibold text-slate-100">{r.name}</div>
          <div className="text-[10px] text-slate-400">{r.corridor} · {r.length_km} km</div>
        </div>
      ),
    },
    {
      key: "status",
      header: "Status",
      sortValue: (r) => r.status,
      render: (r) => (
        <StatusBadge
          variant={r.status === "severed" ? "failed" : "ok"}
          label={r.status.toUpperCase()}
        />
      ),
    },
    {
      key: "capacity_tbps",
      header: "Capacity",
      align: "right",
      sortValue: (r) => r.capacity_tbps,
      render: (r) => <span className="text-cyan-300">{r.capacity_tbps} Tbps</span>,
    },
    {
      key: "bound_links",
      header: "Bound / Rerouted",
      align: "right",
      sortValue: (r) => r.bound_links,
      render: (r) => (
        <span>
          {r.bound_links} / <span className={r.rerouted_links > 0 ? "text-amber-300" : "text-slate-400"}>{r.rerouted_links}</span>
        </span>
      ),
    },
    {
      key: "avg_latency_delta_ms",
      header: "RTT Δ",
      align: "right",
      sortValue: (r) => r.avg_latency_delta_ms,
      render: (r) => (
        <span className={r.avg_latency_delta_ms > 0 ? "text-rose-300" : "text-slate-400"}>
          +{r.avg_latency_delta_ms} ms
        </span>
      ),
    },
    {
      key: "affected_countries",
      header: "Countries",
      render: (r) => (
        <span className="text-[10px] text-slate-300">
          {r.affected_countries.join(", ") || "—"}
        </span>
      ),
    },
    {
      key: "action",
      header: "Fault Toggle",
      align: "right",
      render: (r) => (
        <button
          type="button"
          onClick={(e) => {
            e.stopPropagation();
            if (!ensureAuthorized()) return;
            void toggleCable(
              r.cable_id,
              r.status === "severed" ? "operational" : "severed",
              activeTopologyId
            );
          }}
          className={`inline-flex items-center gap-1 rounded border px-2 py-0.5 text-[10px] ${
            r.status === "severed"
              ? "border-emerald-600/70 bg-emerald-950/60 text-emerald-200"
              : "border-rose-600/70 bg-rose-950/60 text-rose-200"
          }`}
        >
          <Scissors className="h-2.5 w-2.5" />
          {r.status === "severed" ? "Restore" : "Cut Cable"}
        </button>
      ),
    },
  ];

  const satColumns: Column<FailureImpactSatelliteRow>[] = [
    {
      key: "name",
      header: "Satellite",
      sortValue: (r) => r.name,
      render: (r) => <span className="font-semibold text-slate-100">{r.name}</span>,
    },
    {
      key: "shell",
      header: "Orbit",
      sortValue: (r) => r.shell,
      render: (r) => <StatusBadge variant="info" label={`${r.shell} (${r.altitude_km} km)`} />,
    },
    {
      key: "status",
      header: "Status",
      sortValue: (r) => r.status,
      render: (r) => (
        <StatusBadge
          variant={r.status === "offline" ? "failed" : "ok"}
          label={r.status.toUpperCase()}
        />
      ),
    },
    {
      key: "base_rtt_ms",
      header: "Orbital RTT",
      align: "right",
      sortValue: (r) => r.base_rtt_ms,
      render: (r) => <span className="text-sky-300">{r.base_rtt_ms} ms</span>,
    },
    {
      key: "bound_links",
      header: "Active / Failover Links",
      align: "right",
      sortValue: (r) => r.bound_links,
      render: (r) => `${r.bound_links} / ${r.failover_links}`,
    },
    {
      key: "action",
      header: "Fault Toggle",
      align: "right",
      render: (r) => (
        <button
          type="button"
          onClick={(e) => {
            e.stopPropagation();
            if (!ensureAuthorized()) return;
            void toggleSatellite(
              r.satellite_id,
              r.status === "offline" ? "operational" : "offline",
              activeTopologyId
            );
          }}
          className={`rounded border px-2 py-0.5 text-[10px] ${
            r.status === "offline"
              ? "border-emerald-600/70 bg-emerald-950/60 text-emerald-200"
              : "border-amber-600/70 bg-amber-950/60 text-amber-200"
          }`}
        >
          {r.status === "offline" ? "Restore Sat" : "Take Offline"}
        </button>
      ),
    },
  ];

  const linkColumns: Column<FailureImpactLinkRow>[] = [
    {
      key: "pair",
      header: "Link Endpoints",
      sortValue: (r) => `${r.a_name}-${r.b_name}`,
      render: (r) => (
        <div>
          <span className="font-semibold text-slate-100">
            {r.a_name} ({r.country_a}) ↔ {r.b_name} ({r.country_b})
          </span>
          {r.failover_reason && (
            <div className="text-[10px] text-amber-300">{r.failover_reason}</div>
          )}
        </div>
      ),
    },
    {
      key: "active_medium",
      header: "Active Medium",
      sortValue: (r) => r.active_medium,
      render: (r) => (
        <span className="text-cyan-200">
          {r.active_medium}
          {r.cable_name ? ` (${r.cable_name})` : ""}
          {r.satellite_name ? ` (${r.satellite_name})` : ""}
        </span>
      ),
    },
    {
      key: "baseline_rtt_ms",
      header: "Base → Current RTT",
      align: "right",
      sortValue: (r) => r.current_rtt_ms,
      render: (r) => (
        <span>
          {r.baseline_rtt_ms} →{" "}
          <span className={r.rtt_delta_ms > 5 ? "font-semibold text-rose-300" : "text-cyan-300"}>
            {r.current_rtt_ms} ms
          </span>
        </span>
      ),
    },
    {
      key: "loss_pct",
      header: "Loss %",
      align: "right",
      sortValue: (r) => r.loss_pct,
      render: (r) => (
        <span className={r.loss_pct > 0 ? "font-semibold text-rose-300" : "text-emerald-300"}>
          {r.loss_pct}%
        </span>
      ),
    },
    {
      key: "bandwidth_mbps",
      header: "Est. Capacity",
      align: "right",
      sortValue: (r) => r.bandwidth_mbps,
      render: (r) => `${r.bandwidth_mbps} Mbps`,
    },
  ];

  const nodeColumns: Column<FailureImpactNodeRow>[] = [
    {
      key: "name",
      header: "Node",
      sortValue: (r) => r.name,
      render: (r) => (
        <div>
          <span className="font-semibold text-slate-100">{r.name}</span>
          <span className="ml-1.5 text-[10px] text-slate-400">{r.kind}</span>
        </div>
      ),
    },
    {
      key: "country_code",
      header: "Country",
      sortValue: (r) => r.country_code,
      render: (r) => (
        <button
          type="button"
          onClick={() => openCountryDossier(r.country_code)}
          className="text-cyan-300 hover:underline"
        >
          {r.country_code} ({r.country_name})
        </button>
      ),
    },
    {
      key: "degraded_links",
      header: "Degraded / Incident Links",
      align: "right",
      sortValue: (r) => r.degraded_links,
      render: (r) => (
        <span className={r.degraded_links > 0 ? "text-amber-300" : "text-slate-300"}>
          {r.degraded_links} / {r.incident_links}
        </span>
      ),
    },
    {
      key: "avg_rtt_ms",
      header: "Avg RTT",
      align: "right",
      sortValue: (r) => r.avg_rtt_ms,
      render: (r) => `${r.avg_rtt_ms} ms`,
    },
    {
      key: "max_loss_pct",
      header: "Max Loss",
      align: "right",
      sortValue: (r) => r.max_loss_pct,
      render: (r) => (
        <span className={r.max_loss_pct > 0 ? "text-rose-300" : "text-emerald-300"}>
          {r.max_loss_pct}%
        </span>
      ),
    },
  ];

  const countryColumns: Column<FailureImpactCountryRow>[] = [
    {
      key: "country_code",
      header: "Country",
      sortValue: (r) => r.country_code,
      render: (r) => (
        <button
          type="button"
          onClick={() => openCountryDossier(r.country_code)}
          className="font-semibold text-cyan-300 hover:underline"
        >
          {r.country_code} · {r.country_name}
        </button>
      ),
    },
    {
      key: "node_count",
      header: "Nodes / Links",
      align: "right",
      sortValue: (r) => r.node_count,
      render: (r) => `${r.node_count} / ${r.link_count}`,
    },
    {
      key: "avg_rtt_ms",
      header: "Base → Current RTT",
      align: "right",
      sortValue: (r) => r.avg_rtt_ms,
      render: (r) => `${r.avg_baseline_rtt_ms} → ${r.avg_rtt_ms} ms`,
    },
    {
      key: "avg_loss_pct",
      header: "Avg Loss",
      align: "right",
      sortValue: (r) => r.avg_loss_pct,
      render: (r) => `${r.avg_loss_pct}%`,
    },
    {
      key: "availability_pct",
      header: "Availability",
      align: "right",
      sortValue: (r) => r.availability_pct,
      render: (r) => (
        <StatusBadge
          variant={r.availability_pct >= 90 ? "ok" : r.availability_pct >= 50 ? "degraded" : "failed"}
          label={`${r.availability_pct}%`}
        />
      ),
    },
  ];

  const chartData = (report?.countries ?? []).slice(0, 10).map((c) => ({
    country: c.country_code,
    baselineRtt: c.avg_baseline_rtt_ms,
    currentRtt: c.avg_rtt_ms,
    lossPct: c.avg_loss_pct,
  }));

  return (
    <div
      data-testid="failure-impact-panel"
      className="space-y-3 rounded-lg border border-onyx-border bg-onyx-panel/90 p-3 font-mono text-xs"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <AlertTriangle className="h-4 w-4 text-amber-400" />
          <span className="font-semibold uppercase tracking-wider text-slate-100">
            Infrastructure Failure Impact Modeling (Subsea / Orbital / Nodes / Countries)
          </span>
        </div>
        <button
          type="button"
          onClick={() => void loadImpact()}
          className="inline-flex items-center gap-1 rounded border border-slate-700 bg-onyx-bg px-2 py-1 text-[10px] text-slate-300 hover:border-cyan-500 hover:text-cyan-200"
        >
          <RefreshCw className={`h-3 w-3 ${loading ? "animate-spin" : ""}`} />
          Recompute
        </button>
      </div>

      {/* Summary KPIs */}
      {summary && (
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-6">
          <MetricTile
            label="Availability Score"
            value={`${summary.availability_score_pct}%`}
            source="api:/geo/impact"
            accent={summary.availability_score_pct >= 90 ? "emerald" : summary.availability_score_pct >= 60 ? "amber" : "rose"}
          />
          <MetricTile
            label="Bandwidth Capacity"
            value={`${summary.bandwidth_capacity_pct}%`}
            source="api:/geo/impact"
            accent="cyan"
          />
          <MetricTile
            label="Avg Latency Shift"
            value={`+${summary.latency_delta_ms} ms`}
            subtitle={`${summary.avg_baseline_rtt_ms} → ${summary.avg_current_rtt_ms} ms`}
            source="api:/geo/impact"
            accent={summary.latency_delta_ms > 10 ? "rose" : "cyan"}
          />
          <MetricTile
            label="Rerouted / Severed"
            value={`${summary.rerouted_links} / ${summary.severed_links}`}
            subtitle={`of ${summary.total_links} links`}
            source="api:/geo/impact"
            accent={summary.severed_links > 0 ? "rose" : "amber"}
          />
          <MetricTile
            label="Mean Packet Loss"
            value={`${summary.avg_loss_pct}%`}
            source="api:/geo/impact"
            accent={summary.avg_loss_pct > 1 ? "rose" : "emerald"}
          />
          <MetricTile
            label="Impacted Countries"
            value={String(summary.affected_countries)}
            subtitle={`${summary.affected_circuits} active circuits`}
            source="api:/geo/impact"
            accent="cyan"
          />
        </div>
      )}

      {/* Per-Country Baseline vs Current RTT BarChart */}
      {chartData.length > 0 && (
        <div className="rounded border border-slate-800 bg-onyx-bg/80 p-2.5">
          <div className="mb-1 text-[10px] font-semibold uppercase tracking-wider text-slate-400">
            Per-Country Baseline vs Current RTT (ms) Under Active Outages / Shaping
          </div>
          <div className="h-44 w-full">
            <ResponsiveContainer width="100%" height="100%" minWidth={0}>
              <BarChart data={chartData} margin={{ top: 8, right: 16, left: 0, bottom: 4 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                <XAxis dataKey="country" stroke="#94a3b8" tick={{ fontSize: 10 }} />
                <YAxis stroke="#94a3b8" tick={{ fontSize: 10 }} unit=" ms" />
                <Tooltip contentStyle={DARK_TOOLTIP_STYLE} />
                <Legend wrapperStyle={{ fontSize: "10px" }} />
                <Bar dataKey="baselineRtt" name="Baseline RTT (ms)" fill="#38bdf8" radius={[3, 3, 0, 0]} />
                <Bar dataKey="currentRtt" name="Current RTT (ms)" fill="#f43f5e" radius={[3, 3, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      )}

      {/* Entity Breakdown Tabs */}
      <div className="flex flex-wrap gap-1 border-b border-slate-800 pb-2">
        {(
          [
            { id: "cables", label: `Submarine Cables (${report?.cables.length ?? 0})`, icon: Cable },
            { id: "satellites", label: `Satellites (${report?.satellites.length ?? 0})`, icon: Satellite },
            { id: "links", label: `Links (${report?.links.length ?? 0})` },
            { id: "nodes", label: `Nodes (${report?.nodes.length ?? 0})` },
            { id: "countries", label: `Countries (${report?.countries.length ?? 0})` },
          ] as const
        ).map((t) => (
          <button
            key={t.id}
            type="button"
            onClick={() => setTab(t.id)}
            className={`rounded border px-2.5 py-1 text-[10px] font-semibold transition ${
              tab === t.id
                ? "border-cyan-400 bg-cyan-950/70 text-cyan-200"
                : "border-slate-800 bg-slate-900/70 text-slate-400 hover:text-slate-200"
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      {tab === "cables" && (
        <DataTable
          rows={report?.cables ?? []}
          columns={cableColumns}
          rowKey={(r) => r.cable_id}
          searchPlaceholder="Filter submarine cables…"
          searchFilter={(r, q) =>
            `${r.name} ${r.corridor} ${r.affected_countries.join(" ")}`.toLowerCase().includes(q)
          }
          maxHeightClass="max-h-60"
        />
      )}
      {tab === "satellites" && (
        <DataTable
          rows={report?.satellites ?? []}
          columns={satColumns}
          rowKey={(r) => r.satellite_id}
          searchPlaceholder="Filter satellites (LEO/MEO/GEO)…"
          searchFilter={(r, q) => `${r.name} ${r.shell}`.toLowerCase().includes(q)}
          maxHeightClass="max-h-60"
        />
      )}
      {tab === "links" && (
        <DataTable
          rows={report?.links ?? []}
          columns={linkColumns}
          rowKey={(r) => r.link_id}
          searchPlaceholder="Filter links by node, country, cable, or medium…"
          searchFilter={(r, q) =>
            `${r.a_name} ${r.b_name} ${r.country_a} ${r.country_b} ${r.active_medium} ${r.cable_name ?? ""}`
              .toLowerCase()
              .includes(q)
          }
          maxHeightClass="max-h-60"
        />
      )}
      {tab === "nodes" && (
        <DataTable
          rows={report?.nodes ?? []}
          columns={nodeColumns}
          rowKey={(r) => r.node_id}
          searchPlaceholder="Filter nodes…"
          searchFilter={(r, q) =>
            `${r.name} ${r.kind} ${r.country_code} ${r.country_name}`.toLowerCase().includes(q)
          }
          maxHeightClass="max-h-60"
        />
      )}
      {tab === "countries" && (
        <DataTable
          rows={report?.countries ?? []}
          columns={countryColumns}
          rowKey={(r) => r.country_code}
          searchPlaceholder="Filter countries…"
          searchFilter={(r, q) =>
            `${r.country_code} ${r.country_name} ${r.region}`.toLowerCase().includes(q)
          }
          maxHeightClass="max-h-60"
        />
      )}
    </div>
  );
}
