import { createFileRoute } from "@tanstack/react-router";
import { ADMIN_ROLES, hasAnyRole, useCurrentUser } from "@/features/auth";
import { SuppliersPage } from "@/features/suppliers";

export const Route = createFileRoute("/app/_authenticated/_reader/proveedores/")({
  component: function SuppliersIndexRoute() {
    const { data: user } = useCurrentUser();
    const canManage = user ? hasAnyRole(user, ADMIN_ROLES) : false;
    return <SuppliersPage canManage={canManage} />;
  },
});
