import { apiFetch } from "@/api/client";
import type {
  RemediationAgreementListResponse,
  RemediationAgreementProposeRequest,
  RemediationAgreementResponse,
  RemediationDisputeCreateRequest,
  RemediationDisputeResponse,
  RemediationMetricsResponse,
} from "@/api/schema";

export function listAgreements(relationshipId: string): Promise<RemediationAgreementListResponse> {
  return apiFetch<RemediationAgreementListResponse>(
    `/api/v1/remediation/relationships/${relationshipId}/agreements`,
  );
}

export function proposeAgreement(
  relationshipId: string,
  body: RemediationAgreementProposeRequest,
): Promise<RemediationAgreementResponse> {
  return apiFetch<RemediationAgreementResponse>(
    `/api/v1/remediation/relationships/${relationshipId}/agreements`,
    { method: "POST", body },
  );
}

export function acceptAgreement(agreementId: string): Promise<RemediationAgreementResponse> {
  return apiFetch<RemediationAgreementResponse>(
    `/api/v1/remediation/agreements/${agreementId}/accept`,
    { method: "POST" },
  );
}

export function rejectAgreement(agreementId: string): Promise<RemediationAgreementResponse> {
  return apiFetch<RemediationAgreementResponse>(
    `/api/v1/remediation/agreements/${agreementId}/reject`,
    { method: "POST" },
  );
}

export function getRemediationMetrics(relationshipId: string): Promise<RemediationMetricsResponse> {
  return apiFetch<RemediationMetricsResponse>(
    `/api/v1/remediation/relationships/${relationshipId}/metrics`,
  );
}

export function disputeExclusion(
  relationshipId: string,
  exclusionId: string,
  body: RemediationDisputeCreateRequest,
): Promise<RemediationDisputeResponse> {
  return apiFetch<RemediationDisputeResponse>(
    `/api/v1/remediation/relationships/${relationshipId}/exclusions/${exclusionId}/dispute`,
    { method: "POST", body },
  );
}
