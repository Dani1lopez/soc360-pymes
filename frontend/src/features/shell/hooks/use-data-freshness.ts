import { useSyncExternalStore } from "react";
import { useIsFetching, useQueryClient } from "@tanstack/react-query";
import { latestUpdate } from "../lib/freshness";

// Most recent moment any cached query received data, plus whether a fetch is in flight.
export function useDataFreshness() {
  const cache = useQueryClient().getQueryCache();
  const updatedAt = useSyncExternalStore(
    (notify) => cache.subscribe(notify),
    () => latestUpdate(cache.getAll()),
  );
  const fetching = useIsFetching() > 0;
  return { fetching, updatedAt };
}
