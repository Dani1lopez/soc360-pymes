import { createFileRoute } from "@tanstack/react-router";
import { SupplierDetailPage } from "@/features/suppliers";

export const Route = createFileRoute("/app/_authenticated/_reader/proveedores/$id")({
  component: function SupplierDetailRoute() {
    const { id } = Route.useParams();
    return <SupplierDetailPage relationshipId={id} />;
  },
});
