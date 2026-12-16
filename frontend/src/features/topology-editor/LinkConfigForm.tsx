import { useState } from "react";
import { RotateCcw, Save, Trash2 } from "lucide-react";
import type {
  LinkConditions,
  LinkKind,
  LinkMedium,
  LinkModel,
  LinkUpdateRequest,
  TorBackend,
} from "../../types/api";
import { defaultLinkConditions } from "./palette";

interface LinkConfigFormProps {
  link: LinkModel;
  nodeNameA: string;
  nodeNameB: string;
  torBackend: TorBackend;
  topologyVersion: number;
  disabled: boolean;
  onSave: (linkId: string, body: LinkUpdateRequest, baseVersion: number) => Promise<void>;
  onDelete: (linkId: string, baseVersion: number) => Promise<void>;
}

export function LinkConfigForm({
  link,
  nodeNameA,
  nodeNameB,
  torBackend,
  topologyVersion,
  disabled,
  onSave,
  onDelete,
}: LinkConfigFormProps) {
  const [kind, setKind] = useState<LinkKind>(link.kind ?? "wan");
  const [conditions, setConditions] = useState<LinkConditions>({
    ...defaultLinkConditions(),
    ...(link.conditions ?? {}),
  });
  const [dirty, setDirty] = useState(false);
  const [editBaseVersion, setEditBaseVersion] = useState(topologyVersion);
  const [formError, setFormError] = useState<string | null>(null);

  const markDirty = () => {
    if (!dirty) {
      setEditBaseVersion(topologyVersion);
      setDirty(true);
    }
  };

  const updateCond = <K extends keyof LinkConditions>(key: K, value: LinkConditions[K]) => {
    markDirty();
    setConditions((prev) => ({ ...prev, [key]: value }));
  };

  const emulationDisabled = torBackend === "loopback" || kind === "logical";
  const emulationNotice =
    torBackend === "loopback"
      ? "Link emulation conditions are unavailable on the 'loopback' Tor backend (switch topology to 'namespaced' for kernel netem/tbf)."
      : kind === "logical"
        ? "Logical links are semantic annotations and are never deployed as kernel veth pairs."
        : null;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setFormError(null);
    try {
      await onSave(
        link.id,
        {
          kind,
          conditions,
        },
        dirty ? editBaseVersion : topologyVersion
      );
      setDirty(false);
    } catch (err) {
      setFormError(err instanceof Error ? err.message : "Failed to save link");
    }
  };

  return (
    <form onSubmit={(e) => void handleSubmit(e)} className="space-y-3 text-xs">
      <div className="border-b border-onyx-border pb-2">
        <div className="font-mono text-xs font-semibold text-slate-100">
          Link: {nodeNameA} ↔ {nodeNameB}
        </div>
        <div className="font-mono text-[10px] text-slate-500">{link.id}</div>
      </div>

      {dirty && (
        <div className="rounded border border-amber-700/60 bg-amber-950/40 px-2.5 py-1.5 font-mono text-[10px] text-amber-200">
          Unsaved edits captured at version v{editBaseVersion}
        </div>
      )}

      <label className="block">
        <span className="font-mono text-[10px] uppercase text-slate-400">Link Kind</span>
        <select
          aria-label="Link Kind"
          value={kind}
          onChange={(e) => {
            markDirty();
            setKind(e.target.value as LinkKind);
          }}
          className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2.5 py-1.5 font-mono text-xs text-slate-100"
        >
          <option value="wan">wan (deployable L3/L2 veth)</option>
          <option value="lan">lan (deployable local segment)</option>
          <option value="logical">logical (semantic only, never deployed)</option>
        </select>
      </label>

      <label className="block">
        <span className="font-mono text-[10px] uppercase text-slate-400">
          Physical / Transport Link Type
        </span>
        <select
          aria-label="Link Type"
          value={conditions.medium ?? "auto"}
          onChange={(e) => {
            const med = e.target.value as LinkMedium;
            updateCond("medium", med);
            if (med === "leo_satellite" && (conditions.delay_ms ?? 0) === 0) {
              updateCond("delay_ms", 35);
            } else if (med === "meo_satellite" && (conditions.delay_ms ?? 0) === 0) {
              updateCond("delay_ms", 135);
            } else if (med === "geo_satellite" && (conditions.delay_ms ?? 0) === 0) {
              updateCond("delay_ms", 575);
            }
          }}
          className="mt-1 w-full rounded border border-onyx-border bg-onyx-bg px-2.5 py-1.5 font-mono text-xs text-slate-100"
        >
          <option value="auto">Auto (resolve by corridor &amp; node preference)</option>
          <option value="subsea_fiber">Submarine Cable (Subsea Fiber)</option>
          <option value="terrestrial_fiber">Terrestrial Fiber</option>
          <option value="leo_satellite">LEO Satellite (~35 ms)</option>
          <option value="meo_satellite">MEO Satellite (~135 ms)</option>
          <option value="geo_satellite">GEO Satellite (~575 ms)</option>
          <option value="bridge_relay">Bridge / Relay Overlay Link</option>
        </select>
      </label>

      {emulationNotice && (
        <div className="rounded border border-amber-700/60 bg-amber-950/40 p-2 font-mono text-[11px] text-amber-200">
          {emulationNotice}
        </div>
      )}

      <div
        className={`space-y-2 rounded border border-slate-800 bg-onyx-bg/70 p-2.5 ${
          emulationDisabled ? "opacity-60" : ""
        }`}
      >
        <div className="flex items-center justify-between">
          <span className="font-mono text-[10px] font-semibold uppercase tracking-wider text-cyan-300">
            Netem / TBF Conditions
          </span>
          <button
            type="button"
            onClick={() => {
              markDirty();
              setConditions(defaultLinkConditions());
            }}
            className="inline-flex items-center gap-1 font-mono text-[10px] text-slate-400 hover:text-cyan-300"
          >
            <RotateCcw className="h-3 w-3" />
            Clear
          </button>
        </div>

        <div className="grid grid-cols-2 gap-2">
          <label className="block">
            <span className="font-mono text-[10px] text-slate-400">Delay (ms)</span>
            <input
              aria-label="Delay (ms)"
              type="number"
              step="0.5"
              min={0}
              max={10000}
              value={conditions.delay_ms ?? 0}
              onChange={(e) => updateCond("delay_ms", Number(e.target.value))}
              className="mt-0.5 w-full rounded border border-onyx-border bg-onyx-panel px-2 py-1 font-mono text-xs text-slate-100"
            />
          </label>
          <label className="block">
            <span className="font-mono text-[10px] text-slate-400">Jitter (ms)</span>
            <input
              aria-label="Jitter (ms)"
              type="number"
              step="0.5"
              min={0}
              max={5000}
              value={conditions.jitter_ms ?? 0}
              onChange={(e) => updateCond("jitter_ms", Number(e.target.value))}
              className="mt-0.5 w-full rounded border border-onyx-border bg-onyx-panel px-2 py-1 font-mono text-xs text-slate-100"
            />
          </label>
        </div>

        <div className="grid grid-cols-2 gap-2">
          <label className="block">
            <span className="font-mono text-[10px] text-slate-400">Jitter Dist</span>
            <select
              value={conditions.jitter_distribution ?? "normal"}
              onChange={(e) =>
                updateCond(
                  "jitter_distribution",
                  e.target.value as LinkConditions["jitter_distribution"]
                )
              }
              className="mt-0.5 w-full rounded border border-onyx-border bg-onyx-panel px-2 py-1 font-mono text-xs text-slate-100"
            >
              <option value="normal">normal</option>
              <option value="uniform">uniform</option>
              <option value="pareto">pareto</option>
              <option value="paretonormal">paretonormal</option>
            </select>
          </label>
          <label className="block">
            <span className="font-mono text-[10px] text-slate-400">Direction</span>
            <select
              value={conditions.direction ?? "both"}
              onChange={(e) =>
                updateCond("direction", e.target.value as LinkConditions["direction"])
              }
              className="mt-0.5 w-full rounded border border-onyx-border bg-onyx-panel px-2 py-1 font-mono text-xs text-slate-100"
            >
              <option value="both">both</option>
              <option value="a_to_b">a_to_b</option>
              <option value="b_to_a">b_to_a</option>
            </select>
          </label>
        </div>

        <div className="grid grid-cols-2 gap-2">
          <label className="block">
            <span className="font-mono text-[10px] text-slate-400">Loss (%)</span>
            <input
              aria-label="Loss (%)"
              type="number"
              step="0.1"
              min={0}
              max={100}
              value={conditions.loss_pct ?? 0}
              onChange={(e) => updateCond("loss_pct", Number(e.target.value))}
              className="mt-0.5 w-full rounded border border-onyx-border bg-onyx-panel px-2 py-1 font-mono text-xs text-slate-100"
            />
          </label>
          <label className="block">
            <span className="font-mono text-[10px] text-slate-400">Loss Corr (%)</span>
            <input
              type="number"
              step="0.5"
              min={0}
              max={100}
              value={conditions.loss_correlation_pct ?? 0}
              onChange={(e) => updateCond("loss_correlation_pct", Number(e.target.value))}
              className="mt-0.5 w-full rounded border border-onyx-border bg-onyx-panel px-2 py-1 font-mono text-xs text-slate-100"
            />
          </label>
        </div>

        <div className="grid grid-cols-3 gap-1.5">
          <label className="block">
            <span className="font-mono text-[10px] text-slate-400">Dup (%)</span>
            <input
              type="number"
              step="0.1"
              min={0}
              max={100}
              value={conditions.duplicate_pct ?? 0}
              onChange={(e) => updateCond("duplicate_pct", Number(e.target.value))}
              className="mt-0.5 w-full rounded border border-onyx-border bg-onyx-panel px-1.5 py-1 font-mono text-xs text-slate-100"
            />
          </label>
          <label className="block">
            <span className="font-mono text-[10px] text-slate-400">Reorder (%)</span>
            <input
              type="number"
              step="0.1"
              min={0}
              max={100}
              value={conditions.reorder_pct ?? 0}
              onChange={(e) => updateCond("reorder_pct", Number(e.target.value))}
              className="mt-0.5 w-full rounded border border-onyx-border bg-onyx-panel px-1.5 py-1 font-mono text-xs text-slate-100"
            />
          </label>
          <label className="block">
            <span className="font-mono text-[10px] text-slate-400">Corrupt (%)</span>
            <input
              type="number"
              step="0.1"
              min={0}
              max={100}
              value={conditions.corrupt_pct ?? 0}
              onChange={(e) => updateCond("corrupt_pct", Number(e.target.value))}
              className="mt-0.5 w-full rounded border border-onyx-border bg-onyx-panel px-1.5 py-1 font-mono text-xs text-slate-100"
            />
          </label>
        </div>

        <label className="block">
          <span className="font-mono text-[10px] text-slate-400">
            Rate Limit (kbit/s, empty = unlimited)
          </span>
          <input
            aria-label="Rate Limit (kbit/s)"
            type="number"
            min={8}
            placeholder="Unlimited"
            value={conditions.rate_kbit == null ? "" : String(conditions.rate_kbit)}
            onChange={(e) =>
              updateCond("rate_kbit", e.target.value === "" ? null : Number(e.target.value))
            }
            className="mt-0.5 w-full rounded border border-onyx-border bg-onyx-panel px-2 py-1 font-mono text-xs text-slate-100"
          />
        </label>
      </div>

      {formError && (
        <div className="rounded border border-rose-700/70 bg-rose-950/60 p-2 font-mono text-[11px] text-rose-200">
          {formError}
        </div>
      )}

      <div className="flex items-center justify-between gap-2 pt-1">
        <button
          type="button"
          disabled={disabled}
          onClick={() => void onDelete(link.id, topologyVersion)}
          className="inline-flex items-center gap-1 rounded border border-rose-700/70 bg-rose-950/50 px-2.5 py-1.5 font-mono text-[11px] text-rose-200 hover:bg-rose-900/60 disabled:opacity-50"
        >
          <Trash2 className="h-3.5 w-3.5" />
          Delete Link
        </button>

        <button
          type="submit"
          disabled={disabled}
          className="inline-flex items-center gap-1 rounded border border-cyan-600 bg-cyan-950/70 px-3 py-1.5 font-mono text-[11px] font-medium text-cyan-200 hover:bg-cyan-900/80 disabled:opacity-50"
        >
          <Save className="h-3.5 w-3.5" />
          Save Link
        </button>
      </div>
    </form>
  );
}
