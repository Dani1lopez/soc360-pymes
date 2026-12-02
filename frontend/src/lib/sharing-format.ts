import type { ShareScope } from "@/api/schema";

export const SHARE_SCOPE_LABELS: Record<ShareScope, string> = {
  email_posture: "Postura de correo (SPF, DKIM, DMARC)",
  vulnerability_summary: "Resumen de vulnerabilidades",
  kev_exposure: "Exposición a vulnerabilidades explotadas (KEV)",
  scan_activity: "Actividad de escaneos",
  ownership: "Titularidad de activos",
  impersonation_alerts: "Alertas de suplantación",
  remediation_metrics: "Métricas de corrección",
};

export const ALL_SHARE_SCOPES: readonly ShareScope[] = [
  "email_posture",
  "vulnerability_summary",
  "kev_exposure",
  "scan_activity",
  "ownership",
  "impersonation_alerts",
  "remediation_metrics",
];

export function labelForScope(scope: string): string {
  if (scope in SHARE_SCOPE_LABELS) {
    return SHARE_SCOPE_LABELS[scope as ShareScope];
  }
  return scope;
}

export function formatAbsoluteDate(iso: string | null | undefined): string {
  if (!iso) return "Sin fecha";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return new Intl.DateTimeFormat("es-ES", {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(date);
}

export function formatRelativeDate(iso: string | null | undefined): string {
  if (!iso) return "";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  const diffMs = date.getTime() - Date.now();
  const diffDays = Math.round(diffMs / (1000 * 60 * 60 * 24));
  const rtf = new Intl.RelativeTimeFormat("es", { numeric: "auto" });
  if (Math.abs(diffDays) >= 1) {
    return rtf.format(diffDays, "day");
  }
  const diffHours = Math.round(diffMs / (1000 * 60 * 60));
  if (Math.abs(diffHours) >= 1) {
    return rtf.format(diffHours, "hour");
  }
  const diffMinutes = Math.round(diffMs / (1000 * 60));
  return rtf.format(diffMinutes, "minute");
}
