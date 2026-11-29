import type { ReactNode } from "react";

type MetricCardProps = {
  label: string;
  value: string | number;
  hint?: string;
  icon?: ReactNode;
};

export function MetricCard({ label, value, hint, icon }: MetricCardProps) {
  return (
    <div className="rounded-lg border border-border bg-card p-5 text-card-foreground transition-colors hover:border-foreground/20">
      <dl>
        <dt className="flex items-center justify-between gap-3 font-mono text-[11px] font-medium tracking-[0.06em] text-muted-foreground uppercase">
          {label}
          {icon && (
            <span aria-hidden="true" className="text-muted-foreground/80">
              {icon}
            </span>
          )}
        </dt>
        <dd className="mt-2.5 font-mono text-3xl font-semibold tracking-tight tabular-nums">
          {value}
        </dd>
      </dl>
      {hint !== undefined && <p className="mt-2 text-xs text-muted-foreground">{hint}</p>}
    </div>
  );
}
