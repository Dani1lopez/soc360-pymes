import type { IncidentCategory } from "@/api/schema";

export const INCIDENT_CATEGORY_LABELS: Record<IncidentCategory, string> = {
  data_breach: "Brecha de datos",
  ransomware: "Ransomware",
  unauthorized_access: "Acceso no autorizado",
  service_disruption: "Interrupción de servicio",
  supply_chain: "Cadena de suministro",
  other: "Otro",
};

export function formatRemainingCountdown(remainingSeconds: number): string {
  if (remainingSeconds <= 0) {
    return "Plazo vencido";
  }
  const totalMinutes = Math.floor(remainingSeconds / 60);
  const days = Math.floor(totalMinutes / (60 * 24));
  const hours = Math.floor((totalMinutes % (60 * 24)) / 60);
  const minutes = totalMinutes % 60;
  if (days > 0) {
    return `${days} d ${hours} h restantes`;
  }
  if (hours > 0) {
    return `${hours} h ${minutes} min restantes`;
  }
  return `${Math.max(1, minutes)} min restantes`;
}
