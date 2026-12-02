import { createFileRoute } from "@tanstack/react-router";
import { CollectiveDefensePage } from "@/features/collective-defense";

export const Route = createFileRoute("/app/_authenticated/collective-defense")({
  component: CollectiveDefensePage,
});
