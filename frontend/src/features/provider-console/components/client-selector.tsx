import { ShieldAlert, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useCurrentUser } from "@/features/auth";
import { useActingTenant, useConsoleClients } from "../hooks";

export function ClientSelector() {
  const { data: user } = useCurrentUser();
  const { actingTenant, selectActingTenant } = useActingTenant();
  const enabled = Boolean(user && !user.is_superadmin);
  const { data } = useConsoleClients(enabled);
  const clients = data?.items ?? [];

  if (!enabled || (clients.length === 0 && !actingTenant)) {
    return null;
  }

  return (
    <div className="flex items-center gap-2">
      <label htmlFor="acting-client-select" className="sr-only">
        Cliente activo
      </label>
      <select
        id="acting-client-select"
        aria-label="Seleccionar cliente"
        value={actingTenant?.id ?? ""}
        onChange={(e) => {
          const nextId = e.target.value;
          if (!nextId) {
            selectActingTenant(null);
            return;
          }
          const found = clients.find((c) => c.client_tenant_id === nextId);
          if (found) {
            selectActingTenant({ id: found.client_tenant_id, name: found.client_name });
          }
        }}
        className="h-8 rounded-md border border-border bg-card px-2 text-xs text-foreground"
      >
        <option value="">Mi organización</option>
        {clients.map((c) => (
          <option key={c.client_tenant_id} value={c.client_tenant_id}>
            {c.client_name}
          </option>
        ))}
      </select>

      {actingTenant && (
        <div
          role="status"
          className="inline-flex items-center gap-1.5 rounded-md border border-amber-500/40 bg-amber-500/10 px-2.5 py-1 text-xs font-medium text-amber-700 dark:text-amber-300"
        >
          <ShieldAlert aria-hidden="true" className="size-3.5 shrink-0" />
          <span>Actuando en {actingTenant.name}</span>
          <Button
            type="button"
            variant="ghost"
            size="sm"
            aria-label="Salir del contexto de cliente"
            className="h-4 px-1 text-xs"
            onClick={() => selectActingTenant(null)}
          >
            <X aria-hidden="true" className="size-3" />
          </Button>
        </div>
      )}
    </div>
  );
}
