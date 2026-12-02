import { apiFetch } from "@/api/client";
import type {
  FraudIndicatorCreateRequest,
  FraudIndicatorDisputeRequest,
  FraudIndicatorListResponse,
  FraudIndicatorResponse,
  InvoiceCheckRequest,
  InvoiceCheckResponse,
  LookalikeListResponse,
  LookalikeStatusUpdateRequest,
  VerifiedIBANCreateRequest,
  VerifiedIBANListResponse,
  VerifiedIBANResponse,
} from "@/api/schema";

export function fetchLookalikes(status?: string): Promise<LookalikeListResponse> {
  const params = new URLSearchParams();
  if (status) params.set("status", status);
  const qs = params.toString();
  return apiFetch<LookalikeListResponse>(
    `/api/v1/collective-defense/lookalikes${qs ? `?${qs}` : ""}`,
  );
}

export function updateLookalikeStatus(findingId: string, body: LookalikeStatusUpdateRequest) {
  return apiFetch(`/api/v1/collective-defense/lookalikes/${findingId}`, {
    method: "PATCH",
    body: JSON.stringify(body),
  });
}

export function fetchVerifiedIbans(includeRetired = false): Promise<VerifiedIBANListResponse> {
  return apiFetch<VerifiedIBANListResponse>(
    `/api/v1/collective-defense/ibans?include_retired=${String(includeRetired)}`,
  );
}

export function createVerifiedIban(body: VerifiedIBANCreateRequest): Promise<VerifiedIBANResponse> {
  return apiFetch<VerifiedIBANResponse>("/api/v1/collective-defense/ibans", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function retireVerifiedIban(ibanId: string): Promise<VerifiedIBANResponse> {
  return apiFetch<VerifiedIBANResponse>(`/api/v1/collective-defense/ibans/${ibanId}`, {
    method: "DELETE",
  });
}

export function checkInvoice(body: InvoiceCheckRequest): Promise<InvoiceCheckResponse> {
  return apiFetch<InvoiceCheckResponse>("/api/v1/collective-defense/invoice-check", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function fetchIndicators(): Promise<FraudIndicatorListResponse> {
  return apiFetch<FraudIndicatorListResponse>("/api/v1/collective-defense/indicators");
}

export function createIndicator(
  body: FraudIndicatorCreateRequest,
): Promise<FraudIndicatorResponse> {
  return apiFetch<FraudIndicatorResponse>("/api/v1/collective-defense/indicators", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function disputeIndicator(
  indicatorId: string,
  body: FraudIndicatorDisputeRequest,
): Promise<FraudIndicatorResponse> {
  return apiFetch<FraudIndicatorResponse>(
    `/api/v1/collective-defense/indicators/${indicatorId}/dispute`,
    {
      method: "POST",
      body: JSON.stringify(body),
    },
  );
}
