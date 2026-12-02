import { createFileRoute } from "@tanstack/react-router";
import { ADMIN_ROLES, hasAnyRole, useCurrentUser } from "@/features/auth";
import { IncidentsPage } from "@/features/incidents";

export const Route = createFileRoute("/app/_authenticated/_reader/incidentes")({
  component: function IncidentsRoute() {
    const { data: user } = useCurrentUser();
    const canManage = user ? hasAnyRole(user, ADMIN_ROLES) : false;
    return <IncidentsPage canManage={canManage} />;
  },
});
