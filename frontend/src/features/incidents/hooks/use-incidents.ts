import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { IncidentCloseRequest, IncidentCreateRequest } from "@/api/schema";
import {
  INCIDENTS_PAGE_SIZE,
  closeIncident,
  declareIncident,
  listIncidents,
} from "../api/incidents-api";

export const incidentsKeys = {
  all: ["incidents"] as const,
  list: (offset: number) => ["incidents", "list", offset] as const,
};

export function useIncidentsList(offset: number) {
  return useQuery({
    queryKey: incidentsKeys.list(offset),
    queryFn: () => listIncidents({ offset, limit: INCIDENTS_PAGE_SIZE }),
  });
}

export function useDeclareIncident() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: IncidentCreateRequest) => declareIncident(body),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: incidentsKeys.all });
    },
  });
}

export function useCloseIncident() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: string; body: IncidentCloseRequest }) =>
      closeIncident(id, body),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: incidentsKeys.all });
    },
  });
}
