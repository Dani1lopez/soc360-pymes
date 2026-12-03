import { useQuery } from "@tanstack/react-query";
import { fetchDemoStatus } from "../api/auth-api";

export function useDemoStatus() {
  return useQuery({
    queryKey: ["auth", "demo-status"],
    queryFn: fetchDemoStatus,
    staleTime: 60_000,
    retry: false,
  });
}
