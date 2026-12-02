import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  checkDomainEmailPosture,
  listDomainEmailHistory,
  listEmailDomains,
} from "../api/email-posture-api";
import type { EmailPostureCheckRequest } from "@/api/schema";

export const emailPostureKeys = {
  all: ["email-posture"] as const,
  domains: (offset: number, limit: number) =>
    [...emailPostureKeys.all, "domains", { offset, limit }] as const,
  history: (assetId: string, offset: number, limit: number) =>
    [...emailPostureKeys.all, "history", assetId, { offset, limit }] as const,
};

export function useEmailDomains(offset = 0, limit = 20) {
  return useQuery({
    queryKey: emailPostureKeys.domains(offset, limit),
    queryFn: () => listEmailDomains({ offset, limit }),
  });
}

export function useDomainEmailHistory(assetId: string | null, offset = 0, limit = 10) {
  return useQuery({
    queryKey: emailPostureKeys.history(assetId ?? "none", offset, limit),
    queryFn: () => listDomainEmailHistory({ assetId: assetId!, offset, limit }),
    enabled: assetId !== null,
  });
}

export function useCheckDomainEmailPosture() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ assetId, body }: { assetId: string; body?: EmailPostureCheckRequest }) =>
      checkDomainEmailPosture(assetId, body),
    onSuccess: (_data, variables) => {
      void queryClient.invalidateQueries({ queryKey: emailPostureKeys.all });
      void queryClient.invalidateQueries({
        queryKey: ["email-posture", "history", variables.assetId],
      });
    },
  });
}
