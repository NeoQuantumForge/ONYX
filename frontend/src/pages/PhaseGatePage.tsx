import type { CapabilityReport } from "../types/api";
import type { NavSectionMeta } from "../components/navigation";
import { ProvenanceBadge } from "../components/ProvenanceBadge";

interface PhaseGatePageProps {
  section: NavSectionMeta;
  capabilities: CapabilityReport | null;
}

export function PhaseGatePage({ section, capabilities }: PhaseGatePageProps) {
  const feature =
    section.requiredCapability && capabilities
      ? capabilities.features[section.requiredCapability]
      : undefined;

  return (
    <div className="mx-auto max-w-3xl space-y-4">
      <div className="rounded-lg border border-onyx-border bg-onyx-panel p-6">
        <div className="flex items-center justify-between gap-3">
          <span className="rounded border border-cyan-800/70 bg-cyan-950/60 px-2.5 py-1 font-mono text-xs text-cyan-300">
            SCHEDULED FOR PHASE {section.phase}
          </span>
          <span className="font-mono text-xs text-slate-400">Not implemented in Phase 1</span>
        </div>

        <h2 className="mt-4 text-xl font-semibold text-slate-100">{section.label}</h2>
        <p className="mt-2 text-sm leading-relaxed text-slate-300">{section.summary}</p>

        <div className="mt-5 rounded border border-slate-800 bg-onyx-bg/80 p-4 text-xs text-slate-400">
          <p className="font-medium text-slate-200">Engineering Guardrail — Zero Fabricated Data</p>
          <p className="mt-1">
            Per ONYX Section 3 (&ldquo;Never create decorative features that pretend to perform technical
            operations&rdquo;), this workspace remains gated until its backend subsystem passes automated
            acceptance tests in Phase {section.phase}.
          </p>
        </div>

        {feature && (
          <div className="mt-4 rounded border border-onyx-border bg-onyx-surface/60 p-4">
            <div className="flex items-center justify-between">
              <span className="font-mono text-xs font-semibold text-slate-200">
                Host Prerequisite: {feature.capability}
              </span>
              <div className="flex items-center gap-2">
                <ProvenanceBadge mode={feature.mode_scope} />
                <span
                  className={`rounded px-2 py-0.5 font-mono text-[11px] font-semibold ${
                    feature.available
                      ? "bg-emerald-950 text-emerald-300"
                      : "bg-amber-950 text-amber-300"
                  }`}
                >
                  {feature.available ? "HOST READY" : "PREREQUISITE MISSING"}
                </span>
              </div>
            </div>
            <p className="mt-2 text-xs text-slate-300">{feature.reason}</p>
            {feature.remedy && (
              <p className="mt-1 font-mono text-xs text-cyan-300">Remedy: {feature.remedy}</p>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
