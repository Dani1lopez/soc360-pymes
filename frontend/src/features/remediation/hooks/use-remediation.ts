import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type {
  RemediationAgreementProposeRequest,
  RemediationDisputeCreateRequest,
} from "@/api/schema";
import {
  acceptAgreement,
  disputeExclusion,
  getRemediationMetrics,
  listAgreements,
  proposeAgreement,
  rejectAgreement,
} from "../api/remediation-api";

export const remediationKeys = {
  agreements: (relationshipId: string) => ["remediation", "agreements", relationshipId] as const,
  metrics: (relationshipId: string) => ["remediation", "metrics", relationshipId] as const,
};

export function useRemediationAgreements(relationshipId: string) {
  return useQuery({
    queryKey: remediationKeys.agreements(relationshipId),
    queryFn: () => listAgreements(relationshipId),
  });
}

export function useRemediationMetrics(relationshipId: string) {
  return useQuery({
    queryKey: remediationKeys.metrics(relationshipId),
    queryFn: () => getRemediationMetrics(relationshipId),
    retry: false,
  });
}

export function useProposeAgreement(relationshipId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: RemediationAgreementProposeRequest) =>
      proposeAgreement(relationshipId, body),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: remediationKeys.agreements(relationshipId) });
    },
  });
}

export function useAcceptAgreement(relationshipId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (agreementId: string) => acceptAgreement(agreementId),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: remediationKeys.agreements(relationshipId) });
      void qc.invalidateQueries({ queryKey: remediationKeys.metrics(relationshipId) });
    },
  });
}

export function useRejectAgreement(relationshipId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (agreementId: string) => rejectAgreement(agreementId),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: remediationKeys.agreements(relationshipId) });
    },
  });
}

export function useDisputeExclusion(relationshipId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({
      exclusionId,
      body,
    }: {
      exclusionId: string;
      body: RemediationDisputeCreateRequest;
    }) => disputeExclusion(relationshipId, exclusionId, body),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: remediationKeys.metrics(relationshipId) });
    },
  });
}
