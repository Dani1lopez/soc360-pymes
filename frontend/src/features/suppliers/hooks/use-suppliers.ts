import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  SUPPLIERS_PAGE_SIZE,
  acceptSupplierInvitation,
  getSupplierProfile,
  inviteSupplier,
  listCustomerRelationships,
} from "../api/suppliers-api";

export { SUPPLIERS_PAGE_SIZE };

export const suppliersKeys = {
  all: ["suppliers"] as const,
  list: (offset: number, limit: number) => [...suppliersKeys.all, "list", offset, limit] as const,
  detail: (relationshipId: string) => [...suppliersKeys.all, "detail", relationshipId] as const,
};

export function useSuppliersList(offset = 0, limit = SUPPLIERS_PAGE_SIZE) {
  return useQuery({
    queryKey: suppliersKeys.list(offset, limit),
    queryFn: () => listCustomerRelationships({ offset, limit }),
  });
}

export function useSupplierProfile(relationshipId: string) {
  return useQuery({
    queryKey: suppliersKeys.detail(relationshipId),
    queryFn: () => getSupplierProfile(relationshipId),
    enabled: Boolean(relationshipId),
  });
}

export function useInviteSupplier() {
  return useMutation({
    mutationFn: () => inviteSupplier(),
  });
}

export function useAcceptSupplierInvitation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (token: string) => acceptSupplierInvitation({ token }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: suppliersKeys.all });
    },
  });
}
