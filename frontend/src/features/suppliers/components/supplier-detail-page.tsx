import { useState } from "react";
import { Link } from "@tanstack/react-router";
import { Button } from "@/components/ui/button";
import { RemediationTab } from "@/features/remediation";
import { useSupplierProfile } from "../hooks/use-suppliers";
import { formatAbsoluteDate, formatRelativeDate, labelForScope } from "../lib/format";

export type SupplierDetailPageProps = {
  relationshipId: string;
};

export function SupplierDetailPage({ relationshipId }: SupplierDetailPageProps) {
  const [activeTab, setActiveTab] = useState<"evidences" | "remediation">("evidences");
  const profileQuery = useSupplierProfile(relationshipId);

  return (
    <div className="space-y-6">
      <header className="space-y-2">
        <Link
          to="/app/proveedores"
          className="text-xs font-medium text-muted-foreground hover:text-foreground hover:underline"
        >
          ← Volver a proveedores
        </Link>
        <h1 className="text-2xl font-semibold tracking-tight">Evidencias del proveedor</h1>
        {profileQuery.data && (
          <p className="font-mono text-xs text-muted-foreground">
            Proveedor: {profileQuery.data.supplier_tenant_id}
          </p>
        )}
      </header>

      <div
        role="tablist"
        aria-label="Detalle del proveedor"
        className="flex gap-2 border-b border-border pb-2"
      >
        <Button
          type="button"
          role="tab"
          aria-selected={activeTab === "evidences"}
          variant={activeTab === "evidences" ? "default" : "ghost"}
          size="sm"
          onClick={() => setActiveTab("evidences")}
        >
          Evidencias
        </Button>
        <Button
          type="button"
          role="tab"
          aria-selected={activeTab === "remediation"}
          variant={activeTab === "remediation" ? "default" : "ghost"}
          size="sm"
          onClick={() => setActiveTab("remediation")}
        >
          Acuerdos y MTTR
        </Button>
      </div>

      {activeTab === "remediation" ? (
        <RemediationTab relationshipId={relationshipId} />
      ) : (
        <>
          {profileQuery.isLoading && (
            <p className="text-sm text-muted-foreground" role="status">
              Cargando evidencias compartidas...
            </p>
          )}

          {profileQuery.isError && (
            <div
              role="alert"
              className="space-y-2 rounded-md border border-destructive/40 bg-destructive/10 p-4 text-sm text-destructive"
            >
              <p>No se pudo cargar el perfil compartido de este proveedor.</p>
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => void profileQuery.refetch()}
              >
                Reintentar
              </Button>
            </div>
          )}

          {!profileQuery.isLoading &&
            !profileQuery.isError &&
            profileQuery.data &&
            profileQuery.data.items.length === 0 && (
              <section className="space-y-2 rounded-lg border border-dashed border-border bg-card p-8 text-center">
                <h2 className="text-base font-semibold">Aún no ha compartido evidencias</h2>
                <p className="mx-auto max-w-md text-sm text-muted-foreground">
                  Cuando el proveedor otorgue acceso a uno o más ámbitos, sus evidencias
                  verificables aparecerán aquí con su fecha de observación.
                </p>
              </section>
            )}

          {!profileQuery.isLoading &&
            !profileQuery.isError &&
            profileQuery.data &&
            profileQuery.data.items.length > 0 && (
              <section className="overflow-x-auto rounded-lg border border-border bg-card">
                <table className="w-full text-left text-sm">
                  <caption className="sr-only">Evidencias compartidas por el proveedor</caption>
                  <thead className="border-b border-border bg-muted/40 text-xs text-muted-foreground uppercase">
                    <tr>
                      <th scope="col" className="px-4 py-3 font-medium">
                        Ámbito
                      </th>
                      <th scope="col" className="px-4 py-3 font-medium">
                        Estado
                      </th>
                      <th scope="col" className="px-4 py-3 font-medium">
                        Observada
                      </th>
                      <th scope="col" className="px-4 py-3 font-medium">
                        Vigencia
                      </th>
                      <th scope="col" className="px-4 py-3 text-right font-medium">
                        Verificación
                      </th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {profileQuery.data.items.map((item) => (
                      <tr key={item.id}>
                        <th scope="row" className="px-4 py-3 font-medium">
                          {labelForScope(item.scope)}
                        </th>
                        <td className="px-4 py-3">
                          <span className="inline-flex items-center rounded-md border border-border px-2 py-0.5 text-xs font-medium">
                            {item.is_expired ? "Caducada" : item.status_label || "Vigente"}
                          </span>
                        </td>
                        <td className="px-4 py-3 text-xs text-muted-foreground">
                          <span>{formatAbsoluteDate(item.observed_at)}</span>
                          <span className="ml-2">({formatRelativeDate(item.observed_at)})</span>
                        </td>
                        <td className="px-4 py-3 text-xs text-muted-foreground">
                          {item.valid_until
                            ? formatAbsoluteDate(item.valid_until)
                            : "Sin caducidad"}
                        </td>
                        <td className="px-4 py-3 text-right">
                          {item.record_hash ? (
                            <Link
                              to="/verificar"
                              search={{ hash: item.record_hash }}
                              className="text-xs font-medium text-primary hover:underline"
                            >
                              Verificar
                            </Link>
                          ) : (
                            <span className="text-xs text-muted-foreground">Sin hash</span>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </section>
            )}
        </>
      )}
    </div>
  );
}
