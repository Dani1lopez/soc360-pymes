import { StatusPage } from "@/components/status-page";

export function ForbiddenPage() {
  return (
    <StatusPage
      code="Error 403"
      title="Acceso denegado"
      message="No tienes permisos para acceder a esta página."
      linkLabel="Volver al inicio"
    />
  );
}
