import { createFileRoute } from "@tanstack/react-router";
import { EmailPosturePage } from "@/features/email-posture";

export const Route = createFileRoute("/app/_authenticated/_reader/email")({
  component: EmailPosturePage,
});
