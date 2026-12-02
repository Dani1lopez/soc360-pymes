import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  checkInvoice,
  createIndicator,
  createVerifiedIban,
  disputeIndicator,
  fetchIndicators,
  fetchLookalikes,
  fetchVerifiedIbans,
  retireVerifiedIban,
  updateLookalikeStatus,
} from "./api";
import type {
  FraudIndicatorCreateRequest,
  FraudIndicatorDisputeRequest,
  InvoiceCheckRequest,
  LookalikeStatusUpdateRequest,
  VerifiedIBANCreateRequest,
} from "@/api/schema";

export const collectiveDefenseKeys = {
  lookalikes: ["collective-defense", "lookalikes"] as const,
  ibans: ["collective-defense", "ibans"] as const,
  indicators: ["collective-defense", "indicators"] as const,
};

export function useLookalikes() {
  return useQuery({
    queryKey: collectiveDefenseKeys.lookalikes,
    queryFn: () => fetchLookalikes(),
  });
}

export function useUpdateLookalikeStatus() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, status }: { id: string; status: LookalikeStatusUpdateRequest["status"] }) =>
      updateLookalikeStatus(id, { status }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: collectiveDefenseKeys.lookalikes });
    },
  });
}

export function useVerifiedIbans() {
  return useQuery({
    queryKey: collectiveDefenseKeys.ibans,
    queryFn: () => fetchVerifiedIbans(false),
  });
}

export function useCreateVerifiedIban() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: VerifiedIBANCreateRequest) => createVerifiedIban(body),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: collectiveDefenseKeys.ibans });
    },
  });
}

export function useRetireVerifiedIban() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (ibanId: string) => retireVerifiedIban(ibanId),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: collectiveDefenseKeys.ibans });
    },
  });
}

export function useInvoiceCheck() {
  return useMutation({
    mutationFn: (body: InvoiceCheckRequest) => checkInvoice(body),
  });
}

export function useIndicators() {
  return useQuery({
    queryKey: collectiveDefenseKeys.indicators,
    queryFn: () => fetchIndicators(),
  });
}

export function useCreateIndicator() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: FraudIndicatorCreateRequest) => createIndicator(body),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: collectiveDefenseKeys.indicators });
    },
  });
}

export function useDisputeIndicator() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: string; body: FraudIndicatorDisputeRequest }) =>
      disputeIndicator(id, body),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: collectiveDefenseKeys.indicators });
    },
  });
}
