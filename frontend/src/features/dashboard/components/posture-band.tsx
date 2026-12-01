import { ArrowRight } from "lucide-react";
import { Link } from "@tanstack/react-router";
import type { DashboardSummary, Severity } from "@/api/schema";
import { cn } from "@/lib/utils";
import { criticalOpen, totalOpen } from "../lib/dashboard-metrics";
import { postureOf, severityShares, type PostureLevel } from "../lib/posture";

const LEVEL_STYLES: Record<PostureLevel, { rail: string; chip: string; dot: string }> = {
  critical: {
    rail: "before:bg-sev-critical",
    chip: "border-sev-critical/40 bg-sev-critical-tint text-sev-critical-foreground",
    dot: "bg-sev-critical",
  },
  attention: {
    rail: "before:bg-sev-high",
    chip: "border-sev-high/40 bg-sev-high-tint text-sev-high-foreground",
    dot: "bg-sev-high",
  },
  stable: {
    rail: "before:bg-sev-ok",
    chip: "border-sev-ok/40 bg-sev-ok-tint text-sev-ok-foreground",
    dot: "bg-sev-ok",
  },
  empty: {
    rail: "before:bg-border",
    chip: "border-border bg-muted text-muted-foreground",
    dot: "bg-muted-foreground",
  },
};

const SEGMENT_FILLS: Record<Severity, string> = {
  critical: "bg-sev-critical",
  high: "bg-sev-high",
  medium: "bg-sev-medium",
  low: "bg-sev-low",
  info: "bg-sev-info",
};

export function PostureBand({ summary }: { summary: DashboardSummary }) {
  const posture = postureOf(summary);
  const styles = LEVEL_STYLES[posture.level];
  const shares = severityShares(summary.open_by_severity);
  const open = totalOpen(summary.open_by_severity);
  return (
    <section
      aria-labelledby="posture-title"
      className={cn(
        "relative flex h-full flex-col gap-6 overflow-hidden rounded-lg border border-border bg-card p-6 text-card-foreground before:absolute before:inset-y-0 before:left-0 before:w-1",
        styles.rail,
      )}
    >
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="space-y-2">
          <p className="font-mono text-[11px] font-medium tracking-[0.12em] text-muted-foreground uppercase">
            Postura de seguridad
          </p>
          <h2
            id="posture-title"
            className="flex items-center gap-2.5 text-2xl font-semibold tracking-tight"
          >
            <span aria-hidden="true" className={cn("size-2.5 rounded-full", styles.dot)} />
            {posture.title}
          </h2>
          <p className="max-w-prose text-sm text-muted-foreground">{posture.detail}</p>
        </div>
        <span
          className={cn(
            "rounded-md border px-2 py-1 font-mono text-[11px] font-medium tracking-wider uppercase",
            styles.chip,
          )}
        >
          {posture.level === "critical"
            ? "Acción inmediata"
            : posture.level === "attention"
              ? "Revisar"
              : posture.level === "stable"
                ? "Al día"
                : "Pendiente"}
        </span>
      </div>

      <div className="flex flex-wrap items-end justify-between gap-6">
        <dl>
          <dt className="font-mono text-[11px] font-medium tracking-[0.06em] text-muted-foreground uppercase">
            Hallazgos abiertos
          </dt>
          <dd className="mt-1 font-mono text-5xl font-semibold tracking-tight tabular-nums">
            {open}
          </dd>
          <dd className="mt-1 text-xs text-muted-foreground">
            {`${criticalOpen(summary.open_by_severity)} críticos`}
          </dd>
        </dl>
        <Link
          to="/app/vulnerabilities"
          className="group inline-flex items-center gap-1.5 rounded-md text-sm font-medium text-primary hover:underline focus-visible:ring-2 focus-visible:ring-ring/60 focus-visible:outline-none"
        >
          Revisar vulnerabilidades
          <ArrowRight
            aria-hidden="true"
            className="size-4 transition-transform group-hover:translate-x-0.5"
          />
        </Link>
      </div>

      {shares.length > 0 && (
        <div className="mt-auto space-y-2">
          <div
            role="img"
            aria-label={`Distribución de hallazgos abiertos: ${shares
              .map((share) => `${share.label} ${share.count}`)
              .join(", ")}.`}
            className="flex h-2 gap-0.5 overflow-hidden rounded-full bg-muted"
          >
            {shares.map((share) => (
              <span
                key={share.severity}
                className={SEGMENT_FILLS[share.severity]}
                style={{ width: `${share.percent}%` }}
              />
            ))}
          </div>
          <ul
            aria-hidden="true"
            className="flex flex-wrap gap-x-4 gap-y-1 font-mono text-[11px] text-muted-foreground tabular-nums"
          >
            {shares.map((share) => (
              <li key={share.severity} className="flex items-center gap-1.5">
                <span className={cn("size-2 rounded-sm", SEGMENT_FILLS[share.severity])} />
                {`${share.label} ${share.percent} %`}
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
