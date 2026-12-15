import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Archive,
  CheckCircle2,
  Download,
  FileCode2,
  FileSpreadsheet,
  FileText,
  RefreshCw,
  ShieldCheck,
  Trash2,
} from "lucide-react";
import { ProvenanceBadge } from "../components/ProvenanceBadge";
import { MetricTile, Panel, StatusBadge } from "../components/ui";
import { ResearchBundleExportButton } from "../features/geo-lab";
import { onyxApi } from "../services/api";
import type { ReportResponse, RunComparisonResponse, RunResponse } from "../types/api";

function formatBytes(n: number): string {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KiB`;
  return `${(n / (1024 * 1024)).toFixed(2)} MiB`;
}

function modeGroupBadge(group: string): "real" | "simulated" | "inferred" {
  const g = group.toUpperCase();
  if (g === "SIMULATED") return "simulated";
  if (g === "INFERRED") return "inferred";
  return "real";
}

export function ReportsPage() {
  const [reports, setReports] = useState<ReportResponse[]>([]);
  const [runs, setRuns] = useState<RunResponse[]>([]);
  const [comparisons, setComparisons] = useState<RunComparisonResponse[]>([]);
  const [selectedReportId, setSelectedReportId] = useState<string>("");

  const [selectedRunIds, setSelectedRunIds] = useState<string[]>([]);
  const [selectedComparisonId, setSelectedComparisonId] = useState<string>("");
  const [format, setFormat] = useState<"pdf" | "csv" | "json">("pdf");
  const [title, setTitle] = useState<string>("");

  const [loading, setLoading] = useState(false);
  const [generating, setGenerating] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const selectedReport = useMemo(
    () => reports.find((r) => r.id === selectedReportId) ?? reports[0] ?? null,
    [reports, selectedReportId]
  );

  const refreshAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [repRes, runRes, cmpRes] = await Promise.all([
        onyxApi.listReports(),
        onyxApi.listRuns(),
        onyxApi.listRunComparisons(),
      ]);
      setReports(repRes.reports);
      setRuns(runRes.runs);
      setComparisons(cmpRes.comparisons);
      if (!selectedReportId && repRes.reports.length > 0) {
        setSelectedReportId(repRes.reports[0].id);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load reports");
    } finally {
      setLoading(false);
    }
  }, [selectedReportId]);

  useEffect(() => {
    let active = true;
    const run = async () => {
      await Promise.resolve();
      if (active) {
        await refreshAll();
      }
    };
    void run();
    return () => {
      active = false;
    };
  }, [refreshAll]);

  const handleGenerate = async () => {
    if (selectedRunIds.length === 0) {
      setError("Select at least one experiment run to include in the report.");
      return;
    }
    setGenerating(true);
    setError(null);
    setNotice(null);
    try {
      const created = await onyxApi.createReport(
        {
          run_ids: selectedRunIds,
          format,
          title: title.trim() || undefined,
          comparison_id: selectedComparisonId || undefined,
        },
        true
      );
      setNotice(
        `Generated ${created.format.toUpperCase()} report ${created.id} (${formatBytes(
          created.size_bytes
        )}, SHA-256 verified).`
      );
      await refreshAll();
      setSelectedReportId(created.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Report generation failed");
    } finally {
      setGenerating(false);
    }
  };

  const handleDelete = async (reportId: string) => {
    setError(null);
    try {
      await onyxApi.deleteReport(reportId);
      setNotice(`Deleted report ${reportId}.`);
      if (selectedReportId === reportId) {
        setSelectedReportId("");
      }
      await refreshAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete report");
    }
  };

  const groupedSections = useMemo(() => {
    const groups: Record<string, Array<Record<string, unknown>>> = {
      REAL: [],
      SIMULATED: [],
      INFERRED: [],
      METADATA: [],
    };
    if (!selectedReport) return groups;
    for (const sec of selectedReport.sections_included) {
      const mg = String(sec.mode_group ?? "METADATA").toUpperCase();
      (groups[mg] ?? groups.METADATA).push(sec);
    }
    return groups;
  }, [selectedReport]);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <FileText className="h-5 w-5 text-cyan-400" />
            <h1 className="text-lg font-semibold text-slate-100">Reproducible Research Reports</h1>
            <ProvenanceBadge mode="inferred" />
          </div>
          <p className="mt-0.5 text-xs text-slate-400">
            Generate 18-section PDF (ReportLab + matplotlib), schema-validated CSV, and JSON
            reports with provenance mode grouping and SHA-256 verified PCAP/PCAPNG bundles.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <ResearchBundleExportButton variant="reports" compact />
          <button
            type="button"
            onClick={() => void refreshAll()}
            disabled={loading}
            className="inline-flex items-center gap-1.5 rounded border border-cyan-700/70 bg-cyan-950/60 px-3 py-1.5 font-mono text-xs text-cyan-200 hover:bg-cyan-900/50 disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            Refresh
          </button>
        </div>
      </div>

      {/* KPI Strip */}
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <MetricTile
          label="Generated Reports"
          value={String(reports.length)}
          subtitle={`${reports.filter((r) => r.status === "completed").length} completed`}
          mode="real"
          source="api:/reports"
        />
        <MetricTile
          label="PDF Reports"
          value={String(reports.filter((r) => r.format === "pdf").length)}
          subtitle="ReportLab + matplotlib figures"
          mode="inferred"
          source="api:/reports"
        />
        <MetricTile
          label="Data Exports (CSV/JSON)"
          value={String(
            reports.filter((r) => r.format === "csv" || r.format === "json").length
          )}
          subtitle="Schema-validated artefacts"
          mode="real"
          source="api:/reports"
        />
        <MetricTile
          label="Available Runs"
          value={String(runs.length)}
          subtitle={`${comparisons.length} saved comparison(s)`}
          mode="real"
          source="api:/runs"
        />
      </div>

      {error && (
        <div className="rounded border border-rose-700/70 bg-rose-950/50 px-3 py-2 text-xs text-rose-200">
          {error}
        </div>
      )}
      {notice && (
        <div className="rounded border border-emerald-700/70 bg-emerald-950/50 px-3 py-2 text-xs text-emerald-200">
          {notice}
        </div>
      )}

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        {/* Left: Generator Form */}
        <Panel title="Generate Report" source="api:POST /reports">
          <div className="space-y-3 text-xs">
            <label className="block space-y-1">
              <span className="text-slate-300">Report Title (optional)</span>
              <input
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="e.g. S06 High Latency Emulation Study"
                className="w-full rounded border border-onyx-border bg-onyx-bg px-2.5 py-1.5 text-slate-100"
              />
            </label>

            <div>
              <span className="mb-1 block text-slate-300">Output Format</span>
              <div className="grid grid-cols-3 gap-1.5">
                {(
                  [
                    { id: "pdf", label: "PDF", icon: FileText },
                    { id: "csv", label: "CSV", icon: FileSpreadsheet },
                    { id: "json", label: "JSON", icon: FileCode2 },
                  ] as const
                ).map(({ id, label, icon: Icon }) => (
                  <button
                    key={id}
                    type="button"
                    onClick={() => setFormat(id)}
                    className={`inline-flex items-center justify-center gap-1 rounded border py-1.5 font-mono text-xs ${
                      format === id
                        ? "border-cyan-500/80 bg-cyan-950/70 text-cyan-100"
                        : "border-onyx-border bg-onyx-bg text-slate-300 hover:bg-onyx-surface"
                    }`}
                  >
                    <Icon className="h-3.5 w-3.5" /> {label}
                  </button>
                ))}
              </div>
            </div>

            <div>
              <div className="mb-1 flex items-center justify-between text-slate-300">
                <span>Select Experiment Runs ({selectedRunIds.length})</span>
                {runs.length > 0 && (
                  <button
                    type="button"
                    onClick={() =>
                      setSelectedRunIds(
                        selectedRunIds.length === runs.length ? [] : runs.map((r) => r.id)
                      )
                    }
                    className="font-mono text-[10px] text-cyan-300 hover:underline"
                  >
                    {selectedRunIds.length === runs.length ? "Clear" : "Select All"}
                  </button>
                )}
              </div>
              <div className="max-h-48 space-y-1 overflow-y-auto rounded border border-slate-800 bg-onyx-bg p-2">
                {runs.length === 0 ? (
                  <p className="text-slate-500">No runs available yet.</p>
                ) : (
                  runs.map((r) => {
                    const checked = selectedRunIds.includes(r.id);
                    return (
                      <label
                        key={r.id}
                        className="flex cursor-pointer items-center justify-between gap-2 rounded px-1.5 py-1 hover:bg-onyx-surface"
                      >
                        <span className="flex items-center gap-2 font-mono text-[11px] text-slate-200">
                          <input
                            type="checkbox"
                            checked={checked}
                            onChange={(e) =>
                              setSelectedRunIds((prev) =>
                                e.target.checked
                                  ? [...prev, r.id]
                                  : prev.filter((id) => id !== r.id)
                              )
                            }
                          />
                          {r.id} (rep {r.repetition})
                        </span>
                        <StatusBadge
                          label={r.status}
                          variant={r.status === "completed" ? "ok" : "defined"}
                        />
                      </label>
                    );
                  })
                )}
              </div>
            </div>

            <label className="block space-y-1">
              <span className="text-slate-300">Attach Multi-Run Comparison (optional)</span>
              <select
                aria-label="Attach comparison"
                value={selectedComparisonId}
                onChange={(e) => setSelectedComparisonId(e.target.value)}
                className="w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1.5 font-mono text-xs text-slate-200"
              >
                <option value="">None</option>
                {comparisons.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name} ({c.id})
                  </option>
                ))}
              </select>
            </label>

            <button
              type="button"
              disabled={generating || selectedRunIds.length === 0}
              onClick={() => void handleGenerate()}
              className="inline-flex w-full items-center justify-center gap-1.5 rounded border border-cyan-500/80 bg-cyan-950/80 px-3 py-2 font-mono text-xs font-semibold text-cyan-100 hover:bg-cyan-900/70 disabled:opacity-50"
            >
              <FileText className="h-4 w-4" />
              {generating ? "Generating Report…" : `Generate ${format.toUpperCase()} Report`}
            </button>
          </div>
        </Panel>

        {/* Middle + Right: Reports Ledger & 18-Section Provenance Inspector */}
        <div className="lg:col-span-2 space-y-4">
          <Panel title="Generated Reports Ledger" source="api:/reports">
            {reports.length === 0 ? (
              <p className="text-xs text-slate-500">
                No reports generated yet. Select one or more completed runs on the left to build a
                reproducible PDF, CSV, or JSON report.
              </p>
            ) : (
              <div className="max-h-64 space-y-2 overflow-y-auto">
                {reports.map((rep) => (
                  <div
                    key={rep.id}
                    onClick={() => setSelectedReportId(rep.id)}
                    className={`cursor-pointer rounded border p-3 text-xs ${
                      selectedReport?.id === rep.id
                        ? "border-cyan-500/70 bg-cyan-950/30"
                        : "border-onyx-border bg-onyx-bg/70 hover:border-slate-600"
                    }`}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <span className="font-semibold text-slate-100">{rep.title}</span>
                        <span className="rounded border border-cyan-700/70 bg-cyan-950/60 px-1.5 py-0.5 font-mono text-[10px] uppercase text-cyan-200">
                          {rep.format}
                        </span>
                        <StatusBadge
                          label={rep.status.toUpperCase()}
                          variant={
                            rep.status === "completed"
                              ? "ok"
                              : rep.status === "failed"
                                ? "failed"
                                : "info"
                          }
                        />
                      </div>
                      <div className="flex items-center gap-1.5">
                        {rep.status === "completed" && (
                          <>
                            <a
                              href={onyxApi.getReportDownloadUrl(rep.id)}
                              onClick={(e) => e.stopPropagation()}
                              className="inline-flex items-center gap-1 rounded border border-emerald-700/70 bg-emerald-950/60 px-2 py-0.5 font-mono text-[10px] text-emerald-200 hover:bg-emerald-900/50"
                            >
                              <Download className="h-3 w-3" /> {rep.format.toUpperCase()}
                            </a>
                            <a
                              href={onyxApi.getReportPcapBundleUrl(rep.id)}
                              onClick={(e) => e.stopPropagation()}
                              className="inline-flex items-center gap-1 rounded border border-onyx-border bg-onyx-bg px-2 py-0.5 font-mono text-[10px] text-slate-200 hover:bg-onyx-surface"
                            >
                              <Archive className="h-3 w-3" /> PCAP Bundle ({rep.pcap_bundle.length})
                            </a>
                          </>
                        )}
                        <button
                          type="button"
                          aria-label={`Delete report ${rep.id}`}
                          onClick={(e) => {
                            e.stopPropagation();
                            void handleDelete(rep.id);
                          }}
                          className="rounded border border-rose-800/70 px-1.5 py-0.5 text-rose-300 hover:bg-rose-950/60"
                        >
                          <Trash2 className="h-3 w-3" />
                        </button>
                      </div>
                    </div>
                    <div className="mt-1.5 flex flex-wrap items-center gap-4 font-mono text-[10px] text-slate-400">
                      <span>{rep.id}</span>
                      <span>{formatBytes(rep.size_bytes)}</span>
                      <span>{rep.sections_included.length}/18 sections</span>
                      <span>runs={rep.run_ids.length}</span>
                      {rep.sha256 && <span>sha256={rep.sha256.slice(0, 16)}…</span>}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </Panel>

          {selectedReport && (
            <Panel
              title={`Provenance & 18-Section Integrity Inspector — ${selectedReport.id}`}
              subtitle={`Schema v${selectedReport.schema_version} · ${selectedReport.sections_included.length} canonical sections grouped by provenance mode`}
              source="api:/reports/{id}"
            >
              <div className="space-y-3 text-xs">
                <div className="flex flex-wrap items-center justify-between gap-2 rounded border border-emerald-800/60 bg-emerald-950/20 px-3 py-2 font-mono text-[11px] text-emerald-200">
                  <span className="inline-flex items-center gap-1.5">
                    <ShieldCheck className="h-4 w-4" />
                    SHA-256: {selectedReport.sha256 ?? "pending"}
                  </span>
                  <span className="inline-flex items-center gap-1">
                    <CheckCircle2 className="h-3.5 w-3.5" />
                    {selectedReport.metadata.schema_validated ? "SCHEMA VALIDATED" : "PENDING"}
                  </span>
                </div>

                {/* Mode-Grouped 18 Sections */}
                <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                  {(["REAL", "SIMULATED", "INFERRED", "METADATA"] as const).map((group) => (
                    <div
                      key={group}
                      className="rounded border border-slate-800 bg-onyx-bg/80 p-2.5"
                    >
                      <div className="mb-1.5 flex items-center justify-between">
                        <span className="font-mono text-[11px] font-semibold text-slate-200">
                          {group} ({groupedSections[group].length})
                        </span>
                        <ProvenanceBadge mode={modeGroupBadge(group)} />
                      </div>
                      <ul className="space-y-1 text-[11px] text-slate-300">
                        {groupedSections[group].map((sec) => (
                          <li key={String(sec.id)} className="font-mono">
                            {String(sec.title)}
                          </li>
                        ))}
                      </ul>
                    </div>
                  ))}
                </div>

                {/* PCAP/PCAPNG Artefact Hash Table */}
                {selectedReport.pcap_bundle.length > 0 && (
                  <div className="rounded border border-slate-800 bg-onyx-bg p-2.5">
                    <div className="mb-1.5 font-semibold text-slate-200">
                      Associated PCAP/PCAPNG Artefacts ({selectedReport.pcap_bundle.length})
                    </div>
                    <div className="space-y-1 font-mono text-[10px] text-slate-300">
                      {selectedReport.pcap_bundle.map((cap, i) => (
                        <div
                          key={`${String(cap.capture_id)}-${i}`}
                          className="flex flex-wrap items-center justify-between gap-2 rounded border border-slate-800/70 bg-onyx-panel px-2 py-1"
                        >
                          <span>
                            {String(cap.capture_id)} · {String(cap.vantage)} ({String(cap.format)})
                          </span>
                          <span className="text-cyan-300">
                            {String(cap.sha256 ?? "").slice(0, 20)}…
                          </span>
                          <StatusBadge
                            label={cap.verified ? "VERIFIED" : "UNVERIFIED"}
                            variant={cap.verified ? "ok" : "warning"}
                          />
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            </Panel>
          )}
        </div>
      </div>
    </div>
  );
}
