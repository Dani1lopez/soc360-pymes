import { apiFetch } from "@/api/client";
import type {
  IncidentCloseRequest,
  IncidentCreateRequest,
  IncidentListResponse,
  IncidentResponse,
} from "@/api/schema";

const BASE = "/api/v1/incidents";

export const INCIDENTS_PAGE_SIZE = 20;

export function listIncidents({
  offset = 0,
  limit = INCIDENTS_PAGE_SIZE,
}: {
  offset?: number;
  limit?: number;
} = {}): Promise<IncidentListResponse> {
  const query = new URLSearchParams({
    offset: String(offset),
    limit: String(limit),
  });
  return apiFetch<IncidentListResponse>(`${BASE}?${query.toString()}`);
}

export function declareIncident(body: IncidentCreateRequest): Promise<IncidentResponse> {
  return apiFetch<IncidentResponse>(BASE, {
    method: "POST",
    body,
  });
}

export function closeIncident(id: string, body: IncidentCloseRequest): Promise<IncidentResponse> {
  return apiFetch<IncidentResponse>(`${BASE}/${encodeURIComponent(id)}/close`, {
    method: "POST",
    body,
  });
}
