import type { ReportType } from "@/api/schema";

export const REPORT_TYPES = [
  "vulnerability",
  "executive",
  "technical",
  "compliance",
] as const satisfies readonly ReportType[];

const TYPE_LABELS: Record<ReportType, string> = {
  vulnerability: "Vulnerabilidades",
  executive: "Ejecutivo",
  technical: "Técnico",
  compliance: "Cumplimiento",
};

function isReportType(value: string): value is ReportType {
  return Object.hasOwn(TYPE_LABELS, value);
}

/** Etiquetas tolerantes a valores fuera del enum: nunca rompen la tabla. */
export function reportTypeLabel(type: string): string {
  return isReportType(type) ? TYPE_LABELS[type] : type;
}
