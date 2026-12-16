import { useState } from "react";
import {
  BookmarkPlus,
  Copy,
  Download,
  FilePlus2,
  History,
  Settings2,
  ShieldCheck,
  Trash2,
  Upload,
} from "lucide-react";
import type {
  TopologyModel,
  TopologyRevisionSummary,
  TopologySummaryResponse,
  TorBackend,
} from "../../types/api";

interface TopologyToolbarProps {
  topologies: TopologySummaryResponse[];
  activeTopology: TopologyModel | null;
  revisions: TopologyRevisionSummary[];
  documentSha256: string | null;
  mutating: boolean;
  authenticated: boolean;
  includeVerification?: boolean;
  onToggleIncludeVerification?: (include: boolean) => void;
  onPromptAuth: () => void;
  onSelectTopology: (id: string) => void;
  onCreateTopology: (payload: {
    name: string;
    description: string;
    tor_backend: TorBackend;
    lab_cidr: string;
  }) => Promise<void>;
  onUpdateTopologyMeta: (
    payload: {
      name: string;
      description: string;
      tor_backend: TorBackend;
      lab_cidr: string;
    },
    baseVersion: number
  ) => Promise<void>;
  onDeleteTopology: () => Promise<void>;
  onDuplicateTopology: () => Promise<void>;
  onSaveRevision: (label?: string) => Promise<void>;
  onValidate: () => Promise<void>;
  onExport: (format: "json" | "yaml") => Promise<void>;
  onImport: (format: "json" | "yaml", content: string, name?: string) => Promise<void>;
}

export function TopologyToolbar({
  topologies,
  activeTopology,
  revisions,
  documentSha256,
  mutating,
  authenticated,
  includeVerification = false,
  onToggleIncludeVerification,
  onPromptAuth,
  onSelectTopology,
  onCreateTopology,
  onUpdateTopologyMeta,
  onDeleteTopology,
  onDuplicateTopology,
  onSaveRevision,
  onValidate,
  onExport,
  onImport,
}: TopologyToolbarProps) {
  const [newModalOpen, setNewModalOpen] = useState(false);
  const [newName, setNewName] = useState("");
  const [newDesc, setNewDesc] = useState("");
  const [newBackend, setNewBackend] = useState<TorBackend>("namespaced");
  const [newCidr, setNewCidr] = useState("10.66.1.0/24");

  const [metaModalOpen, setMetaModalOpen] = useState(false);
  const [editName, setEditName] = useState("");
  const [editDesc, setEditDesc] = useState("");
  const [editBackend, setEditBackend] = useState<TorBackend>("namespaced");
  const [editCidr, setEditCidr] = useState("10.66.1.0/24");
  const [metaBaseVersion, setMetaBaseVersion] = useState<number>(1);

  const [revModalOpen, setRevModalOpen] = useState(false);
  const [revLabel, setRevLabel] = useState("");

  const [importModalOpen, setImportModalOpen] = useState(false);
  const [importFormat, setImportFormat] = useState<"json" | "yaml">("json");
  const [importContent, setImportContent] = useState("");
  const [importNameOverride, setImportNameOverride] = useState("");
  const [importError, setImportError] = useState<string | null>(null);

  const requireAuthThen = (fn: () => void) => {
    if (!authenticated) {
      onPromptAuth();
      return;
    }
    fn();
  };

  const openMetaModal = () => {
    if (!activeTopology) return;
    setEditName(activeTopology.name);
    setEditDesc(activeTopology.description ?? "");
    setEditBackend(activeTopology.tor_backend);
    setEditCidr(activeTopology.lab_cidr);
    setMetaBaseVersion(activeTopology.version);
    setMetaModalOpen(true);
  };

  const handleCreateSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newName.trim()) return;
    await onCreateTopology({
      name: newName.trim(),
      description: newDesc.trim(),
      tor_backend: newBackend,
      lab_cidr: newCidr.trim(),
    });
    setNewName("");
    setNewDesc("");
    setNewModalOpen(false);
  };

  const handleMetaSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editName.trim()) return;
    await onUpdateTopologyMeta(
      {
        name: editName.trim(),
        description: editDesc.trim(),
        tor_backend: editBackend,
        lab_cidr: editCidr.trim(),
      },
      metaBaseVersion
    );
    setMetaModalOpen(false);
  };

  const handleImportFile = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const text = await file.text();
    setImportContent(text);
    if (file.name.endsWith(".yaml") || file.name.endsWith(".yml")) {
      setImportFormat("yaml");
    } else if (file.name.endsWith(".json")) {
      setImportFormat("json");
    }
  };

  const handleImportSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setImportError(null);
    try {
      await onImport(
        importFormat,
        importContent,
        importNameOverride.trim() ? importNameOverride.trim() : undefined
      );
      setImportContent("");
      setImportNameOverride("");
      setImportModalOpen(false);
    } catch (err) {
      setImportError(err instanceof Error ? err.message : "Import failed");
    }
  };

  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-onyx-border bg-onyx-panel px-3 py-2">
        <div className="flex flex-wrap items-center gap-2">
          <select
            aria-label="Select topology"
            value={activeTopology?.id ?? ""}
            onChange={(e) => {
              if (e.target.value) onSelectTopology(e.target.value);
            }}
            className="min-w-[200px] rounded border border-onyx-border bg-onyx-bg px-2.5 py-1.5 font-mono text-xs text-slate-100 focus:border-cyan-500 focus:outline-none"
          >
            {topologies.length === 0 && <option value="">No topologies saved</option>}
            {topologies.map((t) => (
              <option key={t.id} value={t.id}>
                {t.name} (v{t.version} · {t.node_count}n/{t.link_count}l)
              </option>
            ))}
          </select>

          {onToggleIncludeVerification && (
            <label
              title="Show automated phase14–18 verification runs and duplicate preset copies"
              className="inline-flex cursor-pointer items-center gap-1 rounded border border-onyx-border bg-onyx-bg px-2 py-1 font-mono text-[10px] text-slate-400 hover:text-slate-200"
            >
              <input
                type="checkbox"
                checked={includeVerification}
                onChange={(e) => onToggleIncludeVerification(e.target.checked)}
                className="rounded border-slate-600 bg-onyx-bg text-cyan-500"
              />
              <span>Archive</span>
            </label>
          )}

          <button
            type="button"
            onClick={() => requireAuthThen(() => setNewModalOpen(true))}
            className="inline-flex items-center gap-1.5 rounded border border-cyan-600/80 bg-cyan-950/60 px-2.5 py-1.5 font-mono text-xs font-medium text-cyan-200 hover:bg-cyan-900/70"
          >
            <FilePlus2 className="h-3.5 w-3.5" />
            New
          </button>

          <button
            type="button"
            onClick={() => requireAuthThen(() => setImportModalOpen(true))}
            className="inline-flex items-center gap-1.5 rounded border border-onyx-border bg-onyx-bg px-2.5 py-1.5 font-mono text-xs text-slate-200 hover:bg-onyx-surface"
          >
            <Upload className="h-3.5 w-3.5" />
            Import
          </button>

          {activeTopology && (
            <div className="hidden items-center gap-2 border-l border-onyx-border pl-2 font-mono text-[11px] text-slate-400 lg:flex">
              <span
                data-testid="topology-version-pill"
                className="rounded border border-cyan-800/70 bg-cyan-950/40 px-2 py-0.5 text-cyan-300"
              >
                v{activeTopology.version}
              </span>
              <span className="uppercase">{activeTopology.tor_backend}</span>
              <span>{activeTopology.lab_cidr}</span>
              {documentSha256 && (
                <span title={`Canonical SHA-256: ${documentSha256}`} className="text-slate-500">
                  sha:{documentSha256.slice(0, 8)}
                </span>
              )}
            </div>
          )}
        </div>

        {activeTopology && (
          <div className="flex flex-wrap items-center gap-1.5">
            <button
              type="button"
              disabled={mutating}
              onClick={() => requireAuthThen(openMetaModal)}
              title="Topology metadata & backend settings"
              className="inline-flex items-center gap-1 rounded border border-onyx-border bg-onyx-bg px-2 py-1.5 font-mono text-[11px] text-slate-200 hover:bg-onyx-surface disabled:opacity-50"
            >
              <Settings2 className="h-3.5 w-3.5" />
              Settings
            </button>

            <button
              type="button"
              disabled={mutating}
              onClick={() => requireAuthThen(() => void onValidate())}
              className="inline-flex items-center gap-1 rounded border border-emerald-700/70 bg-emerald-950/50 px-2 py-1.5 font-mono text-[11px] text-emerald-200 hover:bg-emerald-900/60 disabled:opacity-50"
            >
              <ShieldCheck className="h-3.5 w-3.5" />
              Validate
            </button>

            <button
              type="button"
              disabled={mutating}
              onClick={() => setRevModalOpen(true)}
              className="inline-flex items-center gap-1 rounded border border-onyx-border bg-onyx-bg px-2 py-1.5 font-mono text-[11px] text-slate-200 hover:bg-onyx-surface disabled:opacity-50"
            >
              <History className="h-3.5 w-3.5" />
              Revisions ({revisions.length})
            </button>

            <button
              type="button"
              disabled={mutating}
              onClick={() => requireAuthThen(() => void onDuplicateTopology())}
              className="inline-flex items-center gap-1 rounded border border-onyx-border bg-onyx-bg px-2 py-1.5 font-mono text-[11px] text-slate-200 hover:bg-onyx-surface disabled:opacity-50"
            >
              <Copy className="h-3.5 w-3.5" />
              Duplicate
            </button>

            <button
              type="button"
              onClick={() => void onExport("json")}
              className="inline-flex items-center gap-1 rounded border border-onyx-border bg-onyx-bg px-2 py-1.5 font-mono text-[11px] text-slate-200 hover:bg-onyx-surface"
            >
              <Download className="h-3.5 w-3.5" />
              JSON
            </button>

            <button
              type="button"
              onClick={() => void onExport("yaml")}
              className="inline-flex items-center gap-1 rounded border border-onyx-border bg-onyx-bg px-2 py-1.5 font-mono text-[11px] text-slate-200 hover:bg-onyx-surface"
            >
              <Download className="h-3.5 w-3.5" />
              YAML
            </button>

            <button
              type="button"
              disabled={mutating}
              onClick={() => requireAuthThen(() => void onDeleteTopology())}
              title="Delete topology"
              className="inline-flex items-center gap-1 rounded border border-rose-800/70 bg-rose-950/40 px-2 py-1.5 font-mono text-[11px] text-rose-200 hover:bg-rose-900/60 disabled:opacity-50"
            >
              <Trash2 className="h-3.5 w-3.5" />
            </button>
          </div>
        )}
      </div>

      {/* New Topology Modal */}
      {newModalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4">
          <form
            onSubmit={(e) => void handleCreateSubmit(e)}
            className="w-full max-w-md space-y-3 rounded-lg border border-onyx-border bg-onyx-panel p-5 shadow-xl"
          >
            <h3 className="font-mono text-sm font-semibold text-slate-100">
              Create New Topology
            </h3>
            <label className="block text-xs">
              <span className="font-mono text-[10px] uppercase text-slate-400">Name</span>
              <input
                aria-label="Topology Name"
                type="text"
                required
                placeholder="e.g. lab-small-14"
                value={newName}
                onChange={(e) => setNewName(e.target.value)}
                className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-3 py-1.5 font-mono text-xs text-slate-100"
              />
            </label>
            <label className="block text-xs">
              <span className="font-mono text-[10px] uppercase text-slate-400">Description</span>
              <textarea
                rows={2}
                value={newDesc}
                onChange={(e) => setNewDesc(e.target.value)}
                className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-3 py-1.5 font-mono text-xs text-slate-100"
              />
            </label>
            <div className="grid grid-cols-2 gap-3 text-xs">
              <label className="block">
                <span className="font-mono text-[10px] uppercase text-slate-400">Tor Backend</span>
                <select
                  aria-label="Tor Backend"
                  value={newBackend}
                  onChange={(e) => setNewBackend(e.target.value as TorBackend)}
                  className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2.5 py-1.5 font-mono text-xs text-slate-100"
                >
                  <option value="namespaced">namespaced</option>
                  <option value="loopback">loopback</option>
                </select>
              </label>
              <label className="block">
                <span className="font-mono text-[10px] uppercase text-slate-400">Lab CIDR</span>
                <input
                  aria-label="Lab CIDR"
                  type="text"
                  required
                  value={newCidr}
                  onChange={(e) => setNewCidr(e.target.value)}
                  className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2.5 py-1.5 font-mono text-xs text-slate-100"
                />
              </label>
            </div>
            <div className="flex justify-end gap-2 pt-2 text-xs">
              <button
                type="button"
                onClick={() => setNewModalOpen(false)}
                className="rounded border border-slate-700 px-3 py-1.5 text-slate-300 hover:bg-slate-800"
              >
                Cancel
              </button>
              <button
                type="submit"
                className="rounded border border-cyan-600 bg-cyan-950 px-3 py-1.5 font-mono font-medium text-cyan-200 hover:bg-cyan-900"
              >
                Create Topology
              </button>
            </div>
          </form>
        </div>
      )}

      {/* Topology Metadata Modal */}
      {metaModalOpen && activeTopology && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4">
          <form
            onSubmit={(e) => void handleMetaSubmit(e)}
            className="w-full max-w-md space-y-3 rounded-lg border border-onyx-border bg-onyx-panel p-5 shadow-xl"
          >
            <div className="flex items-center justify-between">
              <h3 className="font-mono text-sm font-semibold text-slate-100">
                Topology Settings
              </h3>
              <span className="font-mono text-[11px] text-cyan-300">
                If-Match: v{metaBaseVersion}
              </span>
            </div>
            <label className="block text-xs">
              <span className="font-mono text-[10px] uppercase text-slate-400">Name</span>
              <input
                aria-label="Edit Topology Name"
                type="text"
                required
                value={editName}
                onChange={(e) => setEditName(e.target.value)}
                className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-3 py-1.5 font-mono text-xs text-slate-100"
              />
            </label>
            <label className="block text-xs">
              <span className="font-mono text-[10px] uppercase text-slate-400">Description</span>
              <textarea
                rows={2}
                value={editDesc}
                onChange={(e) => setEditDesc(e.target.value)}
                className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-3 py-1.5 font-mono text-xs text-slate-100"
              />
            </label>
            <div className="grid grid-cols-2 gap-3 text-xs">
              <label className="block">
                <span className="font-mono text-[10px] uppercase text-slate-400">Tor Backend</span>
                <select
                  value={editBackend}
                  onChange={(e) => setEditBackend(e.target.value as TorBackend)}
                  className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2.5 py-1.5 font-mono text-xs text-slate-100"
                >
                  <option value="namespaced">namespaced</option>
                  <option value="loopback">loopback</option>
                </select>
              </label>
              <label className="block">
                <span className="font-mono text-[10px] uppercase text-slate-400">Lab CIDR</span>
                <input
                  type="text"
                  required
                  value={editCidr}
                  onChange={(e) => setEditCidr(e.target.value)}
                  className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2.5 py-1.5 font-mono text-xs text-slate-100"
                />
              </label>
            </div>
            <div className="flex justify-end gap-2 pt-2 text-xs">
              <button
                type="button"
                onClick={() => setMetaModalOpen(false)}
                className="rounded border border-slate-700 px-3 py-1.5 text-slate-300 hover:bg-slate-800"
              >
                Cancel
              </button>
              <button
                type="submit"
                className="rounded border border-cyan-600 bg-cyan-950 px-3 py-1.5 font-mono font-medium text-cyan-200 hover:bg-cyan-900"
              >
                Save Settings
              </button>
            </div>
          </form>
        </div>
      )}

      {/* Revisions Modal */}
      {revModalOpen && activeTopology && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4">
          <div className="w-full max-w-lg space-y-4 rounded-lg border border-onyx-border bg-onyx-panel p-5 shadow-xl">
            <div className="flex items-center justify-between">
              <h3 className="font-mono text-sm font-semibold text-slate-100">
                Immutable Revisions — {activeTopology.name}
              </h3>
              <button
                type="button"
                onClick={() => setRevModalOpen(false)}
                className="font-mono text-xs text-slate-400 hover:text-slate-100"
              >
                Close
              </button>
            </div>

            <form
              onSubmit={(e) => {
                e.preventDefault();
                requireAuthThen(() => {
                  void onSaveRevision(revLabel.trim() || undefined).then(() => setRevLabel(""));
                });
              }}
              className="flex gap-2"
            >
              <input
                type="text"
                placeholder="Optional revision label (e.g. baseline-v1)"
                value={revLabel}
                onChange={(e) => setRevLabel(e.target.value)}
                className="flex-1 rounded border border-onyx-border bg-onyx-bg px-3 py-1.5 font-mono text-xs text-slate-100"
              />
              <button
                type="submit"
                disabled={mutating}
                className="inline-flex items-center gap-1.5 rounded border border-cyan-600 bg-cyan-950 px-3 py-1.5 font-mono text-xs font-medium text-cyan-200 hover:bg-cyan-900 disabled:opacity-50"
              >
                <BookmarkPlus className="h-3.5 w-3.5" />
                Save Snapshot
              </button>
            </form>

            <div className="max-h-64 divide-y divide-slate-800 overflow-y-auto rounded border border-slate-800 bg-onyx-bg">
              {revisions.length === 0 ? (
                <div className="p-4 text-center font-mono text-xs text-slate-500">
                  No immutable revisions saved yet.
                </div>
              ) : (
                revisions.map((rev) => (
                  <div
                    key={rev.revision}
                    className="flex items-center justify-between gap-2 px-3 py-2 font-mono text-xs"
                  >
                    <div>
                      <span className="font-semibold text-cyan-300">rev #{rev.revision}</span>
                      {rev.label && <span className="ml-2 text-slate-200">{rev.label}</span>}
                      <div className="text-[10px] text-slate-500">{rev.created_at}</div>
                    </div>
                    <code className="rounded bg-slate-900 px-2 py-0.5 text-[10px] text-slate-300">
                      {rev.sha256.slice(0, 16)}…
                    </code>
                  </div>
                ))
              )}
            </div>
          </div>
        </div>
      )}

      {/* Import JSON/YAML Modal */}
      {importModalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4">
          <form
            onSubmit={(e) => void handleImportSubmit(e)}
            className="w-full max-w-xl space-y-3 rounded-lg border border-onyx-border bg-onyx-panel p-5 shadow-xl"
          >
            <h3 className="font-mono text-sm font-semibold text-slate-100">
              Import Topology (JSON / YAML)
            </h3>

            <div className="grid grid-cols-2 gap-3 text-xs">
              <label className="block">
                <span className="font-mono text-[10px] uppercase text-slate-400">Format</span>
                <select
                  aria-label="Import Format"
                  value={importFormat}
                  onChange={(e) => setImportFormat(e.target.value as "json" | "yaml")}
                  className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2.5 py-1.5 font-mono text-xs text-slate-100"
                >
                  <option value="json">JSON</option>
                  <option value="yaml">YAML</option>
                </select>
              </label>

              <label className="block">
                <span className="font-mono text-[10px] uppercase text-slate-400">
                  Name Override (optional)
                </span>
                <input
                  type="text"
                  placeholder="Preserve exported name"
                  value={importNameOverride}
                  onChange={(e) => setImportNameOverride(e.target.value)}
                  className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2.5 py-1.5 font-mono text-xs text-slate-100"
                />
              </label>
            </div>

            <label className="block text-xs">
              <span className="font-mono text-[10px] uppercase text-slate-400">Load File</span>
              <input
                type="file"
                accept=".json,.yaml,.yml,application/json,text/yaml"
                onChange={(e) => void handleImportFile(e)}
                className="mt-1 block w-full font-mono text-xs text-slate-300"
              />
            </label>

            <label className="block text-xs">
              <span className="font-mono text-[10px] uppercase text-slate-400">
                Document Content
              </span>
              <textarea
                aria-label="Import Document Content"
                required
                rows={8}
                placeholder="Paste exported JSON or YAML topology document…"
                value={importContent}
                onChange={(e) => setImportContent(e.target.value)}
                className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg p-2.5 font-mono text-xs text-cyan-200"
              />
            </label>

            {importError && (
              <div className="rounded border border-rose-700/70 bg-rose-950/60 p-2 font-mono text-xs text-rose-200">
                {importError}
              </div>
            )}

            <div className="flex justify-end gap-2 pt-1 text-xs">
              <button
                type="button"
                onClick={() => setImportModalOpen(false)}
                className="rounded border border-slate-700 px-3 py-1.5 text-slate-300 hover:bg-slate-800"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={mutating}
                className="rounded border border-cyan-600 bg-cyan-950 px-3 py-1.5 font-mono font-medium text-cyan-200 hover:bg-cyan-900 disabled:opacity-50"
              >
                Import Topology
              </button>
            </div>
          </form>
        </div>
      )}
    </>
  );
}
