import { apiFetch } from "@/api/client";
import type {
  EmailPostureCheckRequest,
  EmailPostureCheckResponse,
  EmailPostureDomainList,
  EmailPostureHistoryResponse,
} from "@/api/schema";

const BASE = "/api/v1/email-posture";

export const EMAIL_DOMAINS_PAGE_SIZE = 20;
export const EMAIL_HISTORY_PAGE_SIZE = 10;

export function listEmailDomains({
  offset = 0,
  limit = EMAIL_DOMAINS_PAGE_SIZE,
}: {
  offset?: number;
  limit?: number;
} = {}): Promise<EmailPostureDomainList> {
  const query = new URLSearchParams({ offset: String(offset), limit: String(limit) });
  return apiFetch<EmailPostureDomainList>(`${BASE}/domains?${query.toString()}`);
}

export function checkDomainEmailPosture(
  assetId: string,
  body: EmailPostureCheckRequest = { dkim_selectors: [] },
): Promise<EmailPostureCheckResponse> {
  return apiFetch<EmailPostureCheckResponse>(`${BASE}/domains/${assetId}/check`, {
    method: "POST",
    body,
  });
}

export function listDomainEmailHistory({
  assetId,
  offset = 0,
  limit = EMAIL_HISTORY_PAGE_SIZE,
}: {
  assetId: string;
  offset?: number;
  limit?: number;
}): Promise<EmailPostureHistoryResponse> {
  const query = new URLSearchParams({ offset: String(offset), limit: String(limit) });
  return apiFetch<EmailPostureHistoryResponse>(
    `${BASE}/domains/${assetId}/history?${query.toString()}`,
  );
}
