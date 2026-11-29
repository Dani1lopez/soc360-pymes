import { cn } from "@/lib/utils";
import { useDataFreshness } from "../hooks/use-data-freshness";
import { freshnessLabel } from "../lib/freshness";

export function DataFreshness() {
  const freshness = useDataFreshness();
  return (
    <p
      role="status"
      aria-live="polite"
      className="flex shrink-0 items-center gap-2 font-mono whitespace-nowrap text-xs text-muted-foreground tabular-nums"
    >
      <span
        aria-hidden="true"
        className={cn(
          "size-1.5 rounded-full",
          freshness.fetching ? "animate-pulse bg-primary" : "bg-sev-ok",
        )}
      />
      {freshnessLabel(freshness)}
    </p>
  );
}
