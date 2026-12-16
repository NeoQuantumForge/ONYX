import { useState } from "react";
import {
  Anchor,
  Eye,
  Lock,
  Radio,
  Satellite,
  Shield,
  ShieldAlert,
  Waves,
  XCircle,
} from "lucide-react";
import { ProvenanceBadge } from "../../components/ProvenanceBadge";
import { useGeoStore } from "../../stores/geoStore";
import { useSystemStore } from "../../stores/systemStore";
import { useUiStore } from "../../stores/uiStore";
import type {
  AgencyOperationId,
  AgencyProfileId,
  SatelliteAttackMode,
} from "../../types/api";

const PROFILE_OPTIONS: Array<{
  id: AgencyProfileId;
  label: string;
  countries: string;
}> = [
  { id: "five_eyes", label: "Five Eyes", countries: "US,GB,CA,AU,NZ" },
  { id: "nine_eyes", label: "Nine Eyes", countries: "+FR,NL,DK,NO" },
  { id: "fourteen_eyes", label: "Fourteen Eyes", countries: "+DE,SE,BE,IT,ES" },
  { id: "sovereign_dpi", label: "Sovereign DPI", countries: "CN,RU,IR,PK,AE" },
  { id: "custom", label: "Custom Coalition", countries: "Custom" },
];

const CUSTOM_COUNTRY_CHOICES = [
  "US",
  "GB",
  "DE",
  "RU",
  "CN",
  "AU",
  "BR",
  "AR",
  "SG",
  "FR",
  "CH",
  "JP",
  "PK",
];

interface OperationUiMeta {
  id: AgencyOperationId;
  shortTitle: string;
  attackText: string;
  defenseText: string;
  icon: "anchor" | "satellite" | "waves" | "eye" | "lock";
}

const OPERATIONS_META: OperationUiMeta[] = [
  {
    id: "subsea_tap",
    shortTitle: "Subsea Fiber Tap",
    attackText: "Tap Cable",
    defenseText: "LEO/Disjoint",
    icon: "anchor",
  },
  {
    id: "satellite_jam_spoof",
    shortTitle: "Sat Jam / Spoof",
    attackText: "Jam/Spoof Sat",
    defenseText: "Shell/Fiber Failover",
    icon: "satellite",
  },
  {
    id: "flow_watermark",
    shortTitle: "Flow Watermark",
    attackText: "Inject Cadence",
    defenseText: "S26 + CIRCPAD",
    icon: "waves",
  },
  {
    id: "onion_guard_discovery",
    shortTitle: ".onion Guard Hunt",
    attackText: "Intro Intersect",
    defenseText: "Pin Vanguards",
    icon: "eye",
  },
  {
    id: "rogue_exit_tamper",
    shortTitle: "Rogue Exit SSL/DNS",
    attackText: "Tamper Exit",
    defenseText: "E2E .onion",
    icon: "lock",
  },
];

function renderOpIcon(icon: OperationUiMeta["icon"]) {
  const cls = "h-3 w-3 shrink-0";
  switch (icon) {
    case "anchor":
      return <Anchor className={cls} />;
    case "satellite":
      return <Satellite className={cls} />;
    case "waves":
      return <Waves className={cls} />;
    case "eye":
      return <Eye className={cls} />;
    case "lock":
      return <Lock className={cls} />;
  }
}

export interface AgencyTradecraftControlsProps {
  variant?: "dock" | "mini";
}

export function AgencyTradecraftControls({
  variant = "dock",
}: AgencyTradecraftControlsProps) {
  const auth = useSystemStore((s) => s.auth);
  const setAuthModalOpen = useUiStore((s) => s.setAuthModalOpen);
  const agency = useGeoStore((s) => s.agencyTradecraft);
  const cables = useGeoStore((s) => s.cables);
  const satellites = useGeoStore((s) => s.satellites);
  const mutating = useGeoStore((s) => s.mutating);
  const setAgencyProfile = useGeoStore((s) => s.setAgencyProfile);
  const triggerAgencyOperation = useGeoStore((s) => s.triggerAgencyOperation);

  const [selectedCableId, setSelectedCableId] = useState("marea");
  const [selectedSatId, setSelectedSatId] = useState("leo-atlantic-1");
  const [spoofMode, setSpoofMode] = useState<SatelliteAttackMode>("jamming");

  const ensureAuth = () => {
    if (!auth?.authenticated && auth?.auth_mode !== "local") {
      setAuthModalOpen(true);
      return false;
    }
    return true;
  };

  const handleProfileClick = (profileId: AgencyProfileId) => {
    if (!ensureAuth()) return;
    void setAgencyProfile(
      profileId,
      profileId === "custom" ? agency.custom_countries : null
    );
  };

  const handleToggleCustomCountry = (code: string) => {
    if (!ensureAuth()) return;
    const prev = agency.custom_countries ?? ["US", "DE", "SG", "AU"];
    const next = prev.includes(code)
      ? prev.length > 1
        ? prev.filter((c) => c !== code)
        : prev
      : [...prev, code];
    void setAgencyProfile("custom", next);
  };

  const handleOp = (
    operationId: AgencyOperationId,
    action: "attack" | "mitigate" | "clear"
  ) => {
    if (!ensureAuth()) return;
    void triggerAgencyOperation({
      operationId,
      action,
      cableId: operationId === "subsea_tap" ? selectedCableId : null,
      satelliteId: operationId === "satellite_jam_spoof" ? selectedSatId : null,
      spoofMode: operationId === "satellite_jam_spoof" ? spoofMode : null,
    });
  };

  if (variant === "mini") {
    return (
      <div
        data-testid="mini-agency-controls"
        className="flex flex-wrap items-center gap-1 font-mono text-[9px]"
      >
        <span className="font-semibold uppercase text-purple-300">
          {agency.profile_short_label}:
        </span>
        {OPERATIONS_META.map((meta) => {
          const op = agency.operations[meta.id];
          const isAttack = op?.status === "attack_active";
          const isMit = op?.status === "mitigated";
          return (
            <button
              key={meta.id}
              type="button"
              disabled={mutating}
              data-testid={`mini-agency-${meta.id}`}
              onClick={() =>
                handleOp(meta.id, isAttack ? "mitigate" : isMit ? "clear" : "attack")
              }
              className={`rounded border px-1.5 py-0.5 transition disabled:opacity-50 ${
                isAttack
                  ? "border-rose-400 bg-rose-950/85 text-rose-100"
                  : isMit
                    ? "border-emerald-400 bg-emerald-950/80 text-emerald-100"
                    : "border-slate-700 bg-onyx-bg text-slate-300 hover:border-purple-400"
              }`}
            >
              {meta.shortTitle}
              {isAttack ? " → Defend" : isMit ? " ✓" : ""}
            </button>
          );
        })}
      </div>
    );
  }

  return (
    <div
      data-testid="agency-tradecraft-controls"
      className="space-y-2 rounded border border-purple-800/50 bg-onyx-bg/80 p-2 font-mono text-[10px]"
    >
      {/* Header + Coalition Profile Selector */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="inline-flex items-center gap-1 text-[10px] font-bold uppercase tracking-wider text-purple-300">
            <ShieldAlert className="h-3.5 w-3.5 text-rose-400" />
            Intelligence Agency &amp; Physical/Orbital Tradecraft
          </span>
          <span className="rounded border border-slate-700 bg-onyx-panel px-1.5 py-0.5 text-[9px] text-slate-300">
            Corr. Risk:{" "}
            <strong
              className={
                agency.overall_correlation_risk_pct >= 50
                  ? "text-rose-300"
                  : "text-emerald-300"
              }
            >
              {agency.overall_correlation_risk_pct.toFixed(1)}%
            </strong>
          </span>
          <span className="rounded border border-slate-700 bg-onyx-panel px-1.5 py-0.5 text-[9px] text-slate-400">
            Watched Nodes: {agency.watched_node_ids.length}
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-1">
          {PROFILE_OPTIONS.map((p) => {
            const active = agency.active_profile === p.id;
            return (
              <button
                key={p.id}
                type="button"
                disabled={mutating}
                data-testid={`agency-profile-${p.id}`}
                title={`${p.label} (${p.countries})`}
                onClick={() => handleProfileClick(p.id)}
                className={`rounded border px-2 py-0.5 text-[9px] font-semibold transition disabled:opacity-50 ${
                  active
                    ? "border-purple-400 bg-purple-950/85 text-purple-100"
                    : "border-slate-700 bg-onyx-panel text-slate-300 hover:border-purple-500/70"
                }`}
              >
                {p.label}
              </button>
            );
          })}
        </div>
      </div>

      {/* Custom Coalition Selector Row */}
      {agency.active_profile === "custom" && (
        <div
          data-testid="agency-custom-coalition-picker"
          className="flex flex-wrap items-center gap-1 rounded border border-slate-800 bg-onyx-panel/70 px-2 py-1"
        >
          <span className="text-[9px] text-slate-400">Coalition Countries:</span>
          {CUSTOM_COUNTRY_CHOICES.map((cc) => {
            const active = (agency.custom_countries ?? []).includes(cc);
            return (
              <button
                key={cc}
                type="button"
                disabled={mutating}
                onClick={() => handleToggleCustomCountry(cc)}
                className={`rounded border px-1.5 py-0.5 text-[9px] ${
                  active
                    ? "border-cyan-400 bg-cyan-950/80 text-cyan-100"
                    : "border-slate-800 bg-onyx-bg text-slate-400"
                }`}
              >
                {cc}
              </button>
            );
          })}
        </div>
      )}

      {/* Optional Target Selectors for Subsea Tap & Satellite Jamming */}
      <div className="flex flex-wrap items-center gap-2 text-[9px] text-slate-400">
        <label className="inline-flex items-center gap-1">
          <span>Tap Cable:</span>
          <select
            aria-label="Subsea cable tap target"
            value={selectedCableId}
            onChange={(e) => setSelectedCableId(e.target.value)}
            className="rounded border border-slate-700 bg-onyx-panel px-1.5 py-0.5 text-[9px] text-slate-200"
          >
            {(cables.length > 0
              ? cables
              : [{ id: "marea", name: "MAREA" }]
            ).map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </select>
        </label>
        <label className="inline-flex items-center gap-1">
          <span>Target Sat:</span>
          <select
            aria-label="Satellite attack target"
            value={selectedSatId}
            onChange={(e) => setSelectedSatId(e.target.value)}
            className="rounded border border-slate-700 bg-onyx-panel px-1.5 py-0.5 text-[9px] text-slate-200"
          >
            {(satellites.length > 0
              ? satellites
              : [{ id: "leo-atlantic-1", name: "ONYX-LEO Atlantic-1", shell: "LEO" }]
            ).map((s) => (
              <option key={s.id} value={s.id}>
                {s.name}
              </option>
            ))}
          </select>
        </label>
        <label className="inline-flex items-center gap-1">
          <span>Orbital Mode:</span>
          <select
            aria-label="Orbital attack mode"
            value={spoofMode}
            onChange={(e) => setSpoofMode(e.target.value as SatelliteAttackMode)}
            className="rounded border border-slate-700 bg-onyx-panel px-1.5 py-0.5 text-[9px] text-slate-200"
          >
            <option value="jamming">RF Jamming</option>
            <option value="spoofing">Signal Spoofing</option>
            <option value="orbital_hijack">Orbital Hijack</option>
          </select>
        </label>
      </div>

      {/* 5 Agency Attack vs. Tor Defense Operation Cards */}
      <div className="grid grid-cols-1 gap-1.5 sm:grid-cols-2 xl:grid-cols-5">
        {OPERATIONS_META.map((meta) => {
          const op = agency.operations[meta.id];
          const isAttack = op?.status === "attack_active";
          const isMit = op?.status === "mitigated";
          return (
            <div
              key={meta.id}
              data-testid={`agency-op-card-${meta.id}`}
              className={`flex flex-col justify-between gap-1.5 rounded border p-1.5 ${
                isAttack
                  ? "border-rose-500/80 bg-rose-950/40"
                  : isMit
                    ? "border-emerald-500/80 bg-emerald-950/35"
                    : "border-slate-800 bg-onyx-panel/90"
              }`}
            >
              <div className="flex items-center justify-between gap-1">
                <span className="inline-flex items-center gap-1 font-semibold text-slate-100">
                  {renderOpIcon(meta.icon)}
                  <span className="truncate">{meta.shortTitle}</span>
                </span>
                <span
                  className={`rounded px-1 py-0.5 text-[8px] font-bold uppercase ${
                    isAttack
                      ? "bg-rose-900 text-rose-100"
                      : isMit
                        ? "bg-emerald-900 text-emerald-100"
                        : "bg-slate-800 text-slate-400"
                  }`}
                >
                  {isAttack ? "ATTACK" : isMit ? "DEFENDED" : "IDLE"}
                </span>
              </div>

              <div className="flex flex-wrap items-center gap-1">
                <button
                  type="button"
                  disabled={mutating}
                  data-testid={`agency-attack-${meta.id}`}
                  onClick={() => handleOp(meta.id, "attack")}
                  className={`flex-1 rounded border px-1.5 py-0.5 text-[9px] font-semibold transition disabled:opacity-50 ${
                    isAttack
                      ? "border-rose-400 bg-rose-900/90 text-rose-100"
                      : "border-rose-900/60 bg-onyx-bg text-rose-200 hover:border-rose-500"
                  }`}
                >
                  <Radio className="mr-0.5 inline h-2.5 w-2.5" />
                  {meta.attackText}
                </button>
                <button
                  type="button"
                  disabled={mutating}
                  data-testid={`agency-mitigate-${meta.id}`}
                  onClick={() => handleOp(meta.id, "mitigate")}
                  className={`flex-1 rounded border px-1.5 py-0.5 text-[9px] font-semibold transition disabled:opacity-50 ${
                    isMit
                      ? "border-emerald-400 bg-emerald-900/90 text-emerald-100"
                      : "border-emerald-900/60 bg-onyx-bg text-emerald-200 hover:border-emerald-500"
                  }`}
                >
                  <Shield className="mr-0.5 inline h-2.5 w-2.5" />
                  {meta.defenseText}
                </button>
                {(isAttack || isMit) && (
                  <button
                    type="button"
                    disabled={mutating}
                    data-testid={`agency-clear-${meta.id}`}
                    title="Clear operation"
                    onClick={() => handleOp(meta.id, "clear")}
                    className="rounded border border-slate-700 bg-onyx-bg p-0.5 text-slate-400 hover:text-rose-200"
                  >
                    <XCircle className="h-3 w-3" />
                  </button>
                )}
              </div>

              {(isAttack || isMit) && op?.summary && (
                <div className="flex items-center justify-between gap-1 border-t border-slate-800/80 pt-1 text-[8.5px] text-slate-300">
                  <span className="line-clamp-2">{op.summary}</span>
                  <ProvenanceBadge mode={op.mode} />
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
