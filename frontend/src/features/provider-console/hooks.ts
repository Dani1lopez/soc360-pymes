import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ACTING_TENANT_CHANGED_EVENT,
  type ActingTenant,
  getActingTenant,
  setActingTenant,
} from "@/api/session";
import type { DelegationInvitationCreate } from "@/api/schema";
import {
  acceptDelegationInvitation,
  createDelegationInvitation,
  listConsoleClients,
  listGrantedDelegations,
  revokeDelegation,
} from "./api";

export const CONSOLE_CLIENTS_KEY = ["provider-console", "clients"] as const;
export const GRANTED_DELEGATIONS_KEY = ["provider-console", "granted"] as const;

export function useActingTenant() {
  const queryClient = useQueryClient();
  const [acting, setActing] = useState<ActingTenant | null>(() => getActingTenant());

  useEffect(() => {
    const sync = () => setActing(getActingTenant());
    window.addEventListener(ACTING_TENANT_CHANGED_EVENT, sync);
    return () => window.removeEventListener(ACTING_TENANT_CHANGED_EVENT, sync);
  }, []);

  const selectActingTenant = (next: ActingTenant | null) => {
    setActingTenant(next);
    setActing(next);
    void queryClient.invalidateQueries();
  };

  return { actingTenant: acting, selectActingTenant };
}

export function useConsoleClients(enabled = true) {
  return useQuery({
    queryKey: CONSOLE_CLIENTS_KEY,
    queryFn: () => listConsoleClients(),
    enabled,
  });
}

export function useGrantedDelegations(enabled = true) {
  return useQuery({
    queryKey: GRANTED_DELEGATIONS_KEY,
    queryFn: () => listGrantedDelegations(),
    enabled,
  });
}

export function useCreateDelegationInvitation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: DelegationInvitationCreate) => createDelegationInvitation(body),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: GRANTED_DELEGATIONS_KEY });
    },
  });
}

export function useAcceptDelegationInvitation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (token: string) => acceptDelegationInvitation({ token }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: CONSOLE_CLIENTS_KEY });
    },
  });
}

export function useRevokeDelegation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (delegationId: string) => revokeDelegation(delegationId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: GRANTED_DELEGATIONS_KEY });
      void queryClient.invalidateQueries({ queryKey: CONSOLE_CLIENTS_KEY });
    },
  });
}
