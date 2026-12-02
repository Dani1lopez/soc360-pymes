import { apiFetch } from "@/api/client";
import type {
  DelegationInvitationAccept,
  DelegationInvitationCreate,
  DelegationInvitationCreatedOut,
  ProviderClientListOut,
  ProviderDelegationListOut,
  ProviderDelegationOut,
} from "@/api/schema";

export function listConsoleClients(limit = 50, offset = 0): Promise<ProviderClientListOut> {
  return apiFetch<ProviderClientListOut>(
    `/api/v1/delegations/console/clients?limit=${limit}&offset=${offset}`,
  );
}

export function listGrantedDelegations(limit = 50, offset = 0): Promise<ProviderDelegationListOut> {
  return apiFetch<ProviderDelegationListOut>(
    `/api/v1/delegations/granted?limit=${limit}&offset=${offset}`,
  );
}

export function createDelegationInvitation(
  body: DelegationInvitationCreate,
): Promise<DelegationInvitationCreatedOut> {
  return apiFetch<DelegationInvitationCreatedOut>("/api/v1/delegations/invitations", {
    method: "POST",
    body,
  });
}

export function acceptDelegationInvitation(
  body: DelegationInvitationAccept,
): Promise<ProviderDelegationOut> {
  return apiFetch<ProviderDelegationOut>("/api/v1/delegations/invitations/accept", {
    method: "POST",
    body,
  });
}

export function revokeDelegation(delegationId: string): Promise<ProviderDelegationOut> {
  return apiFetch<ProviderDelegationOut>(`/api/v1/delegations/${delegationId}/revoke`, {
    method: "POST",
  });
}
