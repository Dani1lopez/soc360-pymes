import type { DashboardSummary, Severity, SeverityCounts } from "@/api/schema";
import { SEVERITY_LABELS } from "@/components/severity-badge";
import { formatRatio } from "@/lib/format";
import { SEVERITY_ORDER, hasAnyData } from "./dashboard-metrics";

export type PostureLevel = "critical" | "attention" | "stable" | "empty";

export type Posture = { level: PostureLevel; title: string; detail: string };

/** Below this 24 h coverage the posture asks for attention. */
const COVERAGE_TARGET = 0.8;

function plural(count: number, one: string, many: string): string {
  return `${count} ${count === 1 ? one : many}`;
}

/** One headline for the whole tenant: the most urgent signal wins. */
export function postureOf(summary: DashboardSummary): Posture {
  if (!hasAnyData(summary)) {
    return {
      level: "empty",
      title: "Sin datos todavía",
      detail: "Añade un activo y lanza un escaneo para conocer tu postura.",
    };
  }
  const { critical, high } = summary.open_by_severity;
  if (critical > 0) {
    return {
      level: "critical",
      title: "Riesgo crítico",
      detail: `${plural(critical, "hallazgo crítico abierto requiere", "hallazgos críticos abiertos requieren")} acción inmediata.`,
    };
  }
  if (high > 0) {
    return {
      level: "attention",
      title: "Requiere atención",
      detail: `${plural(high, "hallazgo de severidad alta abierto", "hallazgos de severidad alta abiertos")}.`,
    };
  }
  const coverage = summary.coverage_24h.ratio;
  if (coverage !== null && coverage < COVERAGE_TARGET) {
    return {
      level: "attention",
      title: "Requiere atención",
      detail: `Solo el ${formatRatio(coverage)} de los activos se ha escaneado en las últimas 24 h.`,
    };
  }
  return {
    level: "stable",
    title: "Postura estable",
    detail: "Sin hallazgos críticos ni altos abiertos y con la cobertura al día.",
  };
}

export type SeverityShare = { severity: Severity; label: string; count: number; percent: number };

/** Share of each non-empty severity among open findings, most severe first. */
export function severityShares(counts: SeverityCounts): SeverityShare[] {
  const total = SEVERITY_ORDER.reduce((sum, severity) => sum + counts[severity], 0);
  if (total === 0) return [];
  return SEVERITY_ORDER.filter((severity) => counts[severity] > 0).map((severity) => ({
    severity,
    label: SEVERITY_LABELS[severity],
    count: counts[severity],
    percent: Math.round((counts[severity] / total) * 100),
  }));
}
