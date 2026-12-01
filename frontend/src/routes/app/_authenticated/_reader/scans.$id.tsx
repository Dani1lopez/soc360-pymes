import { createFileRoute } from "@tanstack/react-router";
import { ScanDetailRoute } from "@/features/scans";

export const Route = createFileRoute("/app/_authenticated/_reader/scans/$id")({
  component: ScanDetailRoute,
});
