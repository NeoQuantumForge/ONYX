import { useState } from "react";
import { Globe2, Layers, Sparkles, X } from "lucide-react";
import type { GeoBuildTopologyRequest, GeoCountryItem, TorBackend } from "../../types/api";

const COUNTRY_PRESETS: { label: string; codes: string[]; description: string }[] = [
  {
    label: "Global Diverse (12 Countries)",
    codes: ["PK", "DE", "CH", "US", "GB", "FR", "SG", "JP", "NL", "IS", "SE", "BR"],
    description: "Cross-continental low-correlation diversity spanning subsea & orbital corridors",
  },
  {
    label: "Five Eyes Correlation Demo",
    codes: ["US", "GB", "CA", "AU", "NZ"],
    description: "Places Guards and Exits inside Five Eyes to highlight jurisdiction correlation risk",
  },
  {
    label: "Censorship & WebTunnel Lab",
    codes: ["IR", "CN", "PK", "DE", "CH", "IS", "SE", "US"],
    description: "Clients in censored regions piercing National DPI via WebTunnel / LEO satellite",
  },
];

export interface MultiCountryBuilderPanelProps {
  countries: GeoCountryItem[];
  mutating: boolean;
  onBuild: (payload: GeoBuildTopologyRequest) => Promise<void>;
  onClose?: () => void;
}

export function MultiCountryBuilderPanel({
  countries,
  mutating,
  onBuild,
  onClose,
}: MultiCountryBuilderPanelProps) {
  const [name, setName] = useState("global-multi-country-tor");
  const [torBackend, setTorBackend] = useState<TorBackend>("namespaced");
  const [clients, setClients] = useState("1");
  const [bridges, setBridges] = useState("1");
  const [guards, setGuards] = useState("2");
  const [middles, setMiddles] = useState("2");
  const [exits, setExits] = useState("2");
  const [onionServices, setOnionServices] = useState("1");
  const [authorities, setAuthorities] = useState("2");
  const [selectedCountries, setSelectedCountries] = useState<string[]>([
    "PK",
    "DE",
    "CH",
    "US",
    "GB",
    "SG",
    "JP",
    "FR",
  ]);
  const [applyPhysics, setApplyPhysics] = useState(true);

  const toggleCountry = (code: string) => {
    setSelectedCountries((prev) =>
      prev.includes(code)
        ? prev.length > 1
          ? prev.filter((c) => c !== code)
          : prev
        : [...prev, code]
    );
  };

  const clampInt = (raw: string, min: number, max: number) => {
    const n = Math.floor(Number(raw));
    if (!Number.isFinite(n)) return min;
    return Math.max(min, Math.min(max, n));
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    await onBuild({
      name: name.trim() || "global-multi-country-tor",
      description: `Multi-country topology across ${selectedCountries.join(", ")} with distance-physics fiber RTT`,
      tor_backend: torBackend,
      clients: clampInt(clients, 1, 12),
      bridges: clampInt(bridges, 0, 8),
      guards: clampInt(guards, 1, 12),
      middles: clampInt(middles, 1, 12),
      exits: clampInt(exits, 1, 12),
      onion_services: clampInt(onionServices, 0, 6),
      authorities: clampInt(authorities, 1, 5),
      country_codes: selectedCountries,
      apply_physics: applyPhysics,
    });
  };

  const availableCountries =
    countries.length > 0
      ? countries
      : [
          { code: "PK", name: "Pakistan", jurisdiction_bloc: "non_aligned" },
          { code: "DE", name: "Germany", jurisdiction_bloc: "fourteen_eyes" },
          { code: "CH", name: "Switzerland", jurisdiction_bloc: "non_aligned" },
          { code: "US", name: "United States", jurisdiction_bloc: "five_eyes" },
          { code: "GB", name: "United Kingdom", jurisdiction_bloc: "five_eyes" },
          { code: "FR", name: "France", jurisdiction_bloc: "nine_eyes" },
          { code: "SG", name: "Singapore", jurisdiction_bloc: "non_aligned" },
          { code: "JP", name: "Japan", jurisdiction_bloc: "non_aligned" },
          { code: "NL", name: "Netherlands", jurisdiction_bloc: "nine_eyes" },
          { code: "IS", name: "Iceland", jurisdiction_bloc: "non_aligned" },
          { code: "SE", name: "Sweden", jurisdiction_bloc: "fourteen_eyes" },
          { code: "BR", name: "Brazil", jurisdiction_bloc: "non_aligned" },
          { code: "IR", name: "Iran", jurisdiction_bloc: "non_aligned" },
          { code: "CN", name: "China", jurisdiction_bloc: "non_aligned" },
        ];

  return (
    <form
      data-testid="multi-country-builder"
      onSubmit={(e) => void handleSubmit(e)}
      className="space-y-3 rounded-lg border border-cyan-600/50 bg-onyx-panel p-3 font-mono text-xs text-slate-200"
    >
      <div className="flex items-center justify-between border-b border-onyx-border pb-2">
        <div className="flex items-center gap-1.5 font-semibold text-cyan-300">
          <Globe2 className="h-4 w-4" />
          <span>Dynamic Multi-Country Node Builder & Distance Physics</span>
        </div>
        {onClose && (
          <button
            type="button"
            aria-label="Close Multi-Country Builder"
            onClick={onClose}
            className="rounded p-0.5 text-slate-400 hover:bg-slate-800 hover:text-slate-100"
          >
            <X className="h-4 w-4" />
          </button>
        )}
      </div>

      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
        <label className="block">
          <span className="text-[10px] text-slate-400">Topology Name</span>
          <input
            aria-label="Multi-country topology name"
            type="text"
            value={name}
            onChange={(e) => setName(e.target.value)}
            className="mt-0.5 w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1 text-xs text-slate-100 focus:border-cyan-500 focus:outline-none"
          />
        </label>
        <label className="block">
          <span className="text-[10px] text-slate-400">Tor Backend</span>
          <select
            aria-label="Multi-country Tor backend"
            value={torBackend}
            onChange={(e) => setTorBackend(e.target.value as TorBackend)}
            className="mt-0.5 w-full rounded border border-onyx-border bg-onyx-bg px-2 py-1 text-xs text-slate-100 focus:border-cyan-500 focus:outline-none"
          >
            <option value="namespaced">namespaced (labd + tc netem + nftables)</option>
            <option value="loopback">loopback (lightweight preview)</option>
          </select>
        </label>
      </div>

      {/* Exact Node Counts (1..N) */}
      <div>
        <div className="mb-1 flex items-center gap-1 text-[10px] uppercase tracking-wider text-slate-400">
          <Layers className="h-3 w-3 text-cyan-400" />
          Exact Node Role Counts
        </div>
        <div className="grid grid-cols-4 gap-1.5 sm:grid-cols-7">
          {(
            [
              ["Clients", clients, setClients, 1, 12],
              ["Bridges", bridges, setBridges, 0, 8],
              ["Guards", guards, setGuards, 1, 12],
              ["Middles", middles, setMiddles, 1, 12],
              ["Exits", exits, setExits, 1, 12],
              ["Onion HS", onionServices, setOnionServices, 0, 6],
              ["DirAuth", authorities, setAuthorities, 1, 5],
            ] as const
          ).map(([label, val, setter, min, max]) => (
            <label key={label} className="block">
              <span className="text-[9px] text-slate-400">{label}</span>
              <input
                aria-label={`Count ${label}`}
                type="number"
                min={min}
                max={max}
                value={val}
                onChange={(e) => setter(e.target.value)}
                className="mt-0.5 w-full rounded border border-onyx-border bg-onyx-bg px-1.5 py-1 text-xs text-slate-100 focus:border-cyan-500 focus:outline-none"
              />
            </label>
          ))}
        </div>
      </div>

      {/* Quick Presets */}
      <div className="flex flex-wrap gap-1.5">
        {COUNTRY_PRESETS.map((preset) => (
          <button
            key={preset.label}
            type="button"
            title={preset.description}
            onClick={() => setSelectedCountries(preset.codes)}
            className="rounded border border-slate-700 bg-onyx-bg px-2 py-0.5 text-[10px] text-cyan-200 hover:border-cyan-500"
          >
            {preset.label}
          </button>
        ))}
      </div>

      {/* Country Pinning Chips */}
      <div>
        <div className="mb-1 text-[10px] text-slate-400">
          Nominated Countries ({selectedCountries.length} selected)
        </div>
        <div className="flex max-h-24 flex-wrap gap-1 overflow-y-auto rounded border border-onyx-border bg-onyx-bg/70 p-1.5">
          {availableCountries.slice(0, 32).map((c) => {
            const active = selectedCountries.includes(c.code);
            return (
              <button
                key={c.code}
                type="button"
                onClick={() => toggleCountry(c.code)}
                className={`rounded border px-1.5 py-0.5 text-[10px] transition ${
                  active
                    ? "border-cyan-400 bg-cyan-950/80 text-cyan-100"
                    : "border-slate-800 bg-slate-950/60 text-slate-400 hover:border-slate-600"
                }`}
              >
                {c.code} · {c.name}
              </button>
            );
          })}
        </div>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
        <label className="inline-flex items-center gap-1.5 text-[11px] text-slate-300">
          <input
            type="checkbox"
            checked={applyPhysics}
            onChange={(e) => setApplyPhysics(e.target.checked)}
            className="rounded border-slate-600 bg-onyx-bg text-cyan-500"
          />
          Auto-compute fiber propagation RTT (~200 km/ms + jitter)
        </label>
        <button
          type="submit"
          disabled={mutating}
          data-testid="multi-country-build-submit"
          className="inline-flex items-center gap-1.5 rounded border border-cyan-500 bg-cyan-950/80 px-3 py-1.5 text-[11px] font-semibold text-cyan-100 hover:bg-cyan-900 disabled:opacity-50"
        >
          <Sparkles className="h-3.5 w-3.5" />
          {mutating ? "Building…" : "Build Multi-Country Topology"}
        </button>
      </div>
    </form>
  );
}
