import { useMutation, useQueryClient } from "@tanstack/react-query";
import { loginDemo } from "../api/auth-api";
import { currentUserQueryOptions } from "./use-current-user";

export function useDemoLogin() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async () => {
      await loginDemo();
      await queryClient.prefetchQuery(currentUserQueryOptions());
    },
  });
}
