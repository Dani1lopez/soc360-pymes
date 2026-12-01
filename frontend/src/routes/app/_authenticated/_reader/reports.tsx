import { createFileRoute } from "@tanstack/react-router";
import { ReportsPage } from "@/features/reports";

export const Route = createFileRoute("/app/_authenticated/_reader/reports")({
  component: ReportsPage,
});
