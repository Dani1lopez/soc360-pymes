import { apiFetch } from "@/api/client";
import type {
  VulnerabilityCreateInput,
  VulnerabilityList,
  VulnerabilityListFilters,
  VulnerabilityResponse,
  VulnerabilityUpdateInput,
} from "@/api/schema";

const BASE = "/api/v1/vulnerabilities";

/** Tamaño de página de la tabla (el backend admite de 1 a 200). */
export const VULNERABILITIES_PAGE_SIZE = 20;

/**
 * Página de hallazgos filtrada en el servidor por escaneo, estado, severidad y
 * texto (`q` busca en título y CVE).
 */
export function listVulnerabilities({
  offset,
  limit = VULNERABILITIES_PAGE_SIZE,
  scanId,
  status,
  severity,
  q,
}: VulnerabilityListFilters & {
  offset: number;
  limit?: number;
  scanId?: string | null;
  q?: string;
}): Promise<VulnerabilityList> {
  const query = new URLSearchParams({ offset: String(offset), limit: String(limit) });
  if (scanId) query.set("scan_id", scanId);
  if (status) query.set("status", status);
  if (severity) query.set("severity", severity);
  const search = q?.trim();
  if (search) query.set("q", search);
  return apiFetch<VulnerabilityList>(`${BASE}/?${query.toString()}`);
}

export function fetchVulnerability(id: string): Promise<VulnerabilityResponse> {
  return apiFetch<VulnerabilityResponse>(`${BASE}/${id}`);
}

export function createVulnerability(
  input: VulnerabilityCreateInput,
): Promise<VulnerabilityResponse> {
  return apiFetch<VulnerabilityResponse>(`${BASE}/`, { method: "POST", body: input });
}

export function updateVulnerability(
  id: string,
  input: VulnerabilityUpdateInput,
): Promise<VulnerabilityResponse> {
  return apiFetch<VulnerabilityResponse>(`${BASE}/${id}`, { method: "PATCH", body: input });
}

export function deleteVulnerability(id: string): Promise<void> {
  return apiFetch<void>(`${BASE}/${id}`, { method: "DELETE" });
}
