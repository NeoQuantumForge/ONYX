import { useMemo, useState } from "react";
import { Globe2, Layers, Search, Sparkles, X } from "lucide-react";
import type { GeoBuildTopologyRequest, GeoCountryItem, TorBackend } from "../../types/api";

const COUNTRY_PRESETS: { label: string; codes: string[]; description: string }[] = [
  {
    label: "Phase 18 Global 8-Nation (RU/CN/AU/BR/AR/DE/SG/US)",
    codes: ["RU", "CN", "AU", "BR", "AR", "DE", "SG", "US"],
    description:
      "All-continent multi-instance scaling across Russia, China, Australia, Brazil, Argentina, Germany, Singapore & USA",
  },
  {
    label: "Global Diverse (14 Countries)",
    codes: ["RU", "CN", "AU", "BR", "AR", "DE", "SG", "US", "PK", "CH", "GB", "FR", "JP", "IS"],
    description: "Cross-continental low-correlation diversity spanning subsea & orbital corridors",
  },
  {
    label: "Five Eyes Correlation Demo",
    codes: ["US", "GB", "CA", "AU", "NZ"],
    description: "Places Guards and Exits inside Five Eyes to highlight jurisdiction correlation risk",
  },
  {
    label: "Censorship & WebTunnel Lab",
    codes: ["CN", "RU", "IR", "PK", "DE", "CH", "IS", "SG", "US"],
    description: "Clients in censored regions piercing National DPI via WebTunnel / LEO satellite",
  },
];

const FALLBACK_COUNTRIES: Array<{ code: string; name: string; region: string; jurisdiction_bloc: string }> = [
  { code: "RU", name: "Russia", region: "Eurasia", jurisdiction_bloc: "non_aligned" },
  { code: "CN", name: "China", region: "East Asia", jurisdiction_bloc: "non_aligned" },
  { code: "AU", name: "Australia", region: "Oceania", jurisdiction_bloc: "five_eyes" },
  { code: "BR", name: "Brazil", region: "South America", jurisdiction_bloc: "non_aligned" },
  { code: "AR", name: "Argentina", region: "South America", jurisdiction_bloc: "non_aligned" },
  { code: "DE", name: "Germany", region: "Europe", jurisdiction_bloc: "fourteen_eyes" },
  { code: "SG", name: "Singapore", region: "Southeast Asia", jurisdiction_bloc: "non_aligned" },
  { code: "US", name: "United States", region: "North America", jurisdiction_bloc: "five_eyes" },
  { code: "PK", name: "Pakistan", region: "South Asia", jurisdiction_bloc: "non_aligned" },
  { code: "CH", name: "Switzerland", region: "Europe", jurisdiction_bloc: "non_aligned" },
  { code: "GB", name: "United Kingdom", region: "Europe", jurisdiction_bloc: "five_eyes" },
  { code: "FR", name: "France", region: "Europe", jurisdiction_bloc: "nine_eyes" },
  { code: "JP", name: "Japan", region: "East Asia", jurisdiction_bloc: "non_aligned" },
  { code: "NL", name: "Netherlands", region: "Europe", jurisdiction_bloc: "nine_eyes" },
  { code: "IS", name: "Iceland", region: "Europe", jurisdiction_bloc: "non_aligned" },
  { code: "SE", name: "Sweden", region: "Europe", jurisdiction_bloc: "fourteen_eyes" },
  { code: "IR", name: "Iran", region: "Middle East", jurisdiction_bloc: "non_aligned" },
];

type RoleCountryKey = "clients" | "bridges" | "guards" | "middles" | "exits" | "onion_services";

const ROLE_COUNTRY_FIELDS: Array<{ key: RoleCountryKey; label: string; placeholder: string }> = [
  { key: "clients", label: "Clients", placeholder: "e.g. CN, RU" },
  { key: "bridges", label: "Bridges", placeholder: "e.g. SG, DE" },
  { key: "guards", label: "Guards", placeholder: "e.g. DE, BR" },
  { key: "middles", label: "Middles", placeholder: "e.g. SG, AR, AU" },
  { key: "exits", label: "Exits", placeholder: "e.g. US, AU" },
  { key: "onion_services", label: "Onion HS", placeholder: "e.g. BR, AR" },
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
  const [clients, setClients] = useState("2");
  const [bridges, setBridges] = useState("2");
  const [guards, setGuards] = useState("3");
  const [middles, setMiddles] = useState("3");
  const [exits, setExits] = useState("3");
  const [onionServices, setOnionServices] = useState("2");
  const [authorities, setAuthorities] = useState("2");
  const [selectedCountries, setSelectedCountries] = useState<string[]>([
    "RU",
    "CN",
    "AU",
    "BR",
    "AR",
    "DE",
    "SG",
    "US",
  ]);
  const [countrySearch, setCountrySearch] = useState("");
  const [showRoleOverrides, setShowRoleOverrides] = useState(false);
  const [roleCountryInputs, setRoleCountryInputs] = useState<Record<RoleCountryKey, string>>({
    clients: "",
    bridges: "",
    guards: "",
    middles: "",
    exits: "",
    onion_services: "",
  });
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
    const parsedRoleCountries: Record<string, string[]> = {};
    for (const field of ROLE_COUNTRY_FIELDS) {
      const codes = roleCountryInputs[field.key]
        .split(/[\s,;]+/)
        .map((s) => s.trim().toUpperCase())
        .filter((s) => /^[A-Z]{2}$/.test(s));
      if (codes.length > 0) {
        parsedRoleCountries[field.key] = codes;
      }
    }

    await onBuild({
      name: name.trim() || "global-multi-country-tor",
      description: `Multi-country 1..N topology across ${selectedCountries.join(", ")} with distance-physics fiber RTT`,
      tor_backend: torBackend,
      clients: clampInt(clients, 1, 24),
      bridges: clampInt(bridges, 0, 16),
      guards: clampInt(guards, 1, 24),
      middles: clampInt(middles, 1, 24),
      exits: clampInt(exits, 1, 24),
      onion_services: clampInt(onionServices, 0, 12),
      authorities: clampInt(authorities, 1, 5),
      country_codes: selectedCountries,
      role_countries: Object.keys(parsedRoleCountries).length > 0 ? parsedRoleCountries : null,
      apply_physics: applyPhysics,
    });
  };

  const availableCountries = useMemo(() => {
    const base = countries.length > 0 ? countries : FALLBACK_COUNTRIES;
    const q = countrySearch.trim().toLowerCase();
    if (!q) return base;
    return base.filter(
      (c) =>
        c.code.toLowerCase().includes(q) ||
        c.name.toLowerCase().includes(q) ||
        ("region" in c && String(c.region).toLowerCase().includes(q))
    );
  }, [countries, countrySearch]);

  return (
    <form
      data-testid="multi-country-builder"
      onSubmit={(e) => void handleSubmit(e)}
      className="space-y-3 rounded-lg border border-cyan-600/50 bg-onyx-panel p-3 font-mono text-xs text-slate-200"
    >
      <div className="flex items-center justify-between border-b border-onyx-border pb-2">
        <div className="flex items-center gap-1.5 font-semibold text-cyan-300">
          <Globe2 className="h-4 w-4" />
          <span>Dynamic Multi-Country (1..N) Node Builder &amp; Distance Physics</span>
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
        <div className="mb-1 flex items-center justify-between gap-2 text-[10px] uppercase tracking-wider text-slate-400">
          <span className="inline-flex items-center gap-1">
            <Layers className="h-3 w-3 text-cyan-400" />
            Exact Multi-Instance (1..N) Node Role Counts
          </span>
          <button
            type="button"
            data-testid="toggle-role-countries-btn"
            onClick={() => setShowRoleOverrides((v) => !v)}
            className="rounded border border-slate-700 bg-onyx-bg px-2 py-0.5 text-[9px] text-cyan-300 hover:border-cyan-500"
          >
            {showRoleOverrides ? "Hide Per-Role Countries" : "Pin Per-Role Countries"}
          </button>
        </div>
        <div className="grid grid-cols-4 gap-1.5 sm:grid-cols-7">
          {(
            [
              ["Clients", clients, setClients, 1, 24],
              ["Bridges", bridges, setBridges, 0, 16],
              ["Guards", guards, setGuards, 1, 24],
              ["Middles", middles, setMiddles, 1, 24],
              ["Exits", exits, setExits, 1, 24],
              ["Onion HS", onionServices, setOnionServices, 0, 12],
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

      {/* Optional Per-Role Nominated Countries */}
      {showRoleOverrides && (
        <div
          data-testid="role-country-overrides"
          className="grid grid-cols-2 gap-1.5 rounded border border-slate-800 bg-onyx-bg/80 p-2 sm:grid-cols-3"
        >
          {ROLE_COUNTRY_FIELDS.map((f) => (
            <label key={f.key} className="block">
              <span className="text-[9px] text-cyan-300">{f.label} Countries</span>
              <input
                aria-label={`${f.label} nominated countries`}
                type="text"
                placeholder={f.placeholder}
                value={roleCountryInputs[f.key]}
                onChange={(e) =>
                  setRoleCountryInputs((prev) => ({ ...prev, [f.key]: e.target.value }))
                }
                className="mt-0.5 w-full rounded border border-slate-700 bg-onyx-panel px-1.5 py-1 text-[10px] text-slate-100 placeholder:text-slate-600"
              />
            </label>
          ))}
        </div>
      )}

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

      {/* Country Pinning Chips (All Continents, Zero Truncation) */}
      <div>
        <div className="mb-1 flex flex-wrap items-center justify-between gap-2 text-[10px] text-slate-400">
          <span>Nominated Countries ({selectedCountries.length} selected across continents)</span>
          <div className="relative">
            <Search className="pointer-events-none absolute left-1.5 top-1.5 h-3 w-3 text-slate-500" />
            <input
              aria-label="Filter countries"
              type="text"
              placeholder="Search RU, CN, AU, BR, AR…"
              value={countrySearch}
              onChange={(e) => setCountrySearch(e.target.value)}
              className="rounded border border-slate-700 bg-onyx-bg py-0.5 pl-6 pr-2 text-[10px] text-slate-200 placeholder:text-slate-600 focus:border-cyan-500 focus:outline-none"
            />
          </div>
        </div>
        <div className="flex max-h-28 flex-wrap gap-1 overflow-y-auto rounded border border-onyx-border bg-onyx-bg/70 p-1.5">
          {availableCountries.map((c) => {
            const active = selectedCountries.includes(c.code);
            return (
              <button
                key={c.code}
                type="button"
                data-testid={`country-chip-${c.code}`}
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
          Auto-compute fiber propagation RTT (~200 km/ms + jitter via labd/tc netem)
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
