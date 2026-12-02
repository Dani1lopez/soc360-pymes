import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { InvitationDirection, ShareGrantCreateRequest } from "@/api/schema";
import {
  RELATIONSHIPS_PAGE_SIZE,
  createShareGrant,
  createSharingInvitation,
  listSupplierRelationships,
  revokeSharingRelationship,
} from "../api/trust-profile-api";

export { RELATIONSHIPS_PAGE_SIZE };

export const trustProfileKeys = {
  all: ["trust-profile"] as const,
  relationships: (offset: number, limit: number) =>
    [...trustProfileKeys.all, "relationships", offset, limit] as const,
};

export function useSupplierRelationships(offset = 0, limit = RELATIONSHIPS_PAGE_SIZE) {
  return useQuery({
    queryKey: trustProfileKeys.relationships(offset, limit),
    queryFn: () => listSupplierRelationships({ offset, limit }),
  });
}

export function useCreateInvitation() {
  return useMutation({
    mutationFn: (direction: InvitationDirection) => createSharingInvitation({ direction }),
  });
}

export function useRevokeRelationship() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (relationshipId: string) => revokeSharingRelationship(relationshipId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: trustProfileKeys.all });
    },
  });
}

export function useCreateShareGrant() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      relationshipId,
      body,
    }: {
      relationshipId: string;
      body: ShareGrantCreateRequest;
    }) => createShareGrant(relationshipId, body),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: trustProfileKeys.all });
    },
  });
}
