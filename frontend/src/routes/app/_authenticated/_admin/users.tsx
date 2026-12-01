import { createFileRoute } from "@tanstack/react-router";
import { UsersPage } from "@/features/users";

export const Route = createFileRoute("/app/_authenticated/_admin/users")({
  component: UsersPage,
});
