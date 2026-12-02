import { createFileRoute } from "@tanstack/react-router";
import { VerifyPage } from "@/features/verify";

export const Route = createFileRoute("/verificar")({
  component: VerifyPage,
});
