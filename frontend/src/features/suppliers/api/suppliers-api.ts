import { apiFetch } from "@/api/client";
import type {
  InvitationAcceptRequest,
  InvitationCreateResponse,
  RelationshipListResponse,
  RelationshipResponse,
  SupplierProfileResponse,
} from "@/api/schema";

export const SUPPLIERS_PAGE_SIZE = 25;

export function listCustomerRelationships({
  offset = 0,
  limit = SUPPLIERS_PAGE_SIZE,
}: {
  offset?: number;
  limit?: number;
} = {}): Promise<RelationshipListResponse> {
  const query = new URLSearchParams({
    role: "customer",
    offset: String(offset),
    limit: String(limit),
  });
  return apiFetch<RelationshipListResponse>(`/api/v1/sharing/relationships?${query.toString()}`);
}

export function getSupplierProfile(relationshipId: string): Promise<SupplierProfileResponse> {
  return apiFetch<SupplierProfileResponse>(`/api/v1/suppliers/${relationshipId}/profile`);
}

export function inviteSupplier(): Promise<InvitationCreateResponse> {
  return apiFetch<InvitationCreateResponse>("/api/v1/sharing/invitations", {
    method: "POST",
    body: { direction: "as_customer" },
  });
}

export function acceptSupplierInvitation(
  body: InvitationAcceptRequest,
): Promise<RelationshipResponse> {
  return apiFetch<RelationshipResponse>("/api/v1/sharing/invitations/accept", {
    method: "POST",
    body,
  });
}
