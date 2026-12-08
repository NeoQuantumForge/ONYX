import type { ReactNode } from "react";
import type { ProvenanceMode } from "../../types/api";
import { ProvenanceBadge } from "../ProvenanceBadge";

interface PanelProps {
  title?: string;
  subtitle?: string;
  mode?: ProvenanceMode;
  conditionsEmulated?: boolean;
  source?: string;
  actions?: ReactNode;
  children: ReactNode;
  className?: string;
  bodyClassName?: string;
}

export function Panel({
  title,
  subtitle,
  mode,
  conditionsEmulated = false,
  source,
  actions,
  children,
  className = "",
  bodyClassName = "",
}: PanelProps) {
  return (
    <section
      title={source ? `Data source: ${source}` : undefined}
      className={`rounded-lg border border-onyx-border bg-onyx-panel ${className}`}
    >
      {(title || actions || mode) && (
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-onyx-border/70 px-4 py-3">
          <div className="min-w-0">
            {title && <h3 className="text-sm font-semibold text-slate-100">{title}</h3>}
            {subtitle && <p className="mt-0.5 text-xs text-slate-400">{subtitle}</p>}
          </div>
          <div className="flex items-center gap-2">
            {mode && <ProvenanceBadge mode={mode} conditionsEmulated={conditionsEmulated} />}
            {actions}
          </div>
        </div>
      )}
      <div className={`p-4 ${bodyClassName}`}>{children}</div>
    </section>
  );
}
