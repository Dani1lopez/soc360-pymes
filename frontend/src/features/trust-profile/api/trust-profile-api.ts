import { apiFetch } from "@/api/client";
import type {
  InvitationCreateRequest,
  InvitationCreateResponse,
  RelationshipListResponse,
  RelationshipResponse,
  ShareGrantCreateRequest,
  ShareGrantResponse,
} from "@/api/schema";

const BASE = "/api/v1/sharing";

export const RELATIONSHIPS_PAGE_SIZE = 20;

export function listSupplierRelationships({
  offset = 0,
  limit = RELATIONSHIPS_PAGE_SIZE,
}: {
  offset?: number;
  limit?: number;
} = {}): Promise<RelationshipListResponse> {
  const query = new URLSearchParams({
    role: "supplier",
    offset: String(offset),
    limit: String(limit),
  });
  return apiFetch<RelationshipListResponse>(`${BASE}/relationships?${query.toString()}`);
}

export function createSharingInvitation(
  body: InvitationCreateRequest,
): Promise<InvitationCreateResponse> {
  return apiFetch<InvitationCreateResponse>(`${BASE}/invitations`, {
    method: "POST",
    body,
  });
}

export function revokeSharingRelationship(relationshipId: string): Promise<RelationshipResponse> {
  return apiFetch<RelationshipResponse>(`${BASE}/relationships/${relationshipId}/revoke`, {
    method: "POST",
  });
}

export function createShareGrant(
  relationshipId: string,
  body: ShareGrantCreateRequest,
): Promise<ShareGrantResponse> {
  return apiFetch<ShareGrantResponse>(`${BASE}/relationships/${relationshipId}/grants`, {
    method: "POST",
    body,
  });
}
