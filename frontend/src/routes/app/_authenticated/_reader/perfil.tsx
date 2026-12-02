import { createFileRoute } from "@tanstack/react-router";
import { ADMIN_ROLES, hasAnyRole, useCurrentUser } from "@/features/auth";
import { TrustProfilePage } from "@/features/trust-profile";

export const Route = createFileRoute("/app/_authenticated/_reader/perfil")({
  component: function TrustProfileRoute() {
    const { data: user } = useCurrentUser();
    const canManage = user ? hasAnyRole(user, ADMIN_ROLES) : false;
    return <TrustProfilePage canManage={canManage} />;
  },
});
