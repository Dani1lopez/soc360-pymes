import { createFileRoute } from "@tanstack/react-router";
import { NotificationsPage } from "@/features/notifications";

export const Route = createFileRoute("/app/_authenticated/_reader/notificaciones")({
  component: NotificationsPage,
});
