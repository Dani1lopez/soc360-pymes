import { useState } from "react";
import { Building2, KeyRound, ShieldCheck } from "lucide-react";
import type { DelegationPermission } from "@/api/schema";
import { Button } from "@/components/ui/button";
import { SectionCard } from "@/components/section-card";
import { useCurrentUser, hasAnyRole, ADMIN_ROLES } from "@/features/auth";
import {
  useAcceptDelegationInvitation,
  useActingTenant,
  useConsoleClients,
  useCreateDelegationInvitation,
  useGrantedDelegations,
  useRevokeDelegation,
} from "../hooks";

const ALL_PERMISSIONS: { id: DelegationPermission; label: string }[] = [
  { id: "read", label: "Lectura" },
  { id: "manage_assets", label: "Gestionar activos" },
  { id: "run_scans", label: "Lanzar escaneos" },
  { id: "triage", label: "Triaje de vulnerabilidades" },
];

function postureLabel(status: string | null | undefined): string {
  switch (status) {
    case "protected":
      return "Protegido";
    case "partial":
      return "Parcial";
    case "spoofable":
      return "Suplantable";
    default:
      return "Sin comprobar";
  }
}

export function ProviderConsolePage() {
  const { data: user } = useCurrentUser();
  const isAdmin = Boolean(user && hasAnyRole(user, ADMIN_ROLES));
  const { actingTenant, selectActingTenant } = useActingTenant();

  const clientsQuery = useConsoleClients();
  const grantedQuery = useGrantedDelegations(isAdmin);
  const acceptMutation = useAcceptDelegationInvitation();
  const createMutation = useCreateDelegationInvitation();
  const revokeMutation = useRevokeDelegation();

  const [acceptToken, setAcceptToken] = useState("");
  const [selectedPermissions, setSelectedPermissions] = useState<DelegationPermission[]>(["read"]);
  const [delegationDays, setDelegationDays] = useState(90);
  const [createdToken, setCreatedToken] = useState<string | null>(null);

  const clients = clientsQuery.data?.items ?? [];
  const granted = grantedQuery.data?.items ?? [];

  const togglePermission = (perm: DelegationPermission) => {
    setSelectedPermissions((prev) =>
      prev.includes(perm) ? prev.filter((p) => p !== perm) : [...prev, perm],
    );
  };

  const handleAccept = (e: React.FormEvent) => {
    e.preventDefault();
    if (!acceptToken.trim()) return;
    acceptMutation.mutate(acceptToken.trim(), {
      onSuccess: () => setAcceptToken(""),
    });
  };

  const handleCreateInvitation = (e: React.FormEvent) => {
    e.preventDefault();
    if (selectedPermissions.length === 0) return;
    createMutation.mutate(
      { permissions: selectedPermissions, delegation_days: delegationDays, invitation_days: 7 },
      {
        onSuccess: (res) => setCreatedToken(res.token),
      },
    );
  };

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Consola de proveedor IT</h1>
          <p className="text-sm text-muted-foreground">
            Gestiona la seguridad de clientes con delegación explícita o autoriza a tu proveedor IT.
          </p>
        </div>
        {actingTenant && (
          <Button variant="outline" onClick={() => selectActingTenant(null)}>
            Salir de {actingTenant.name}
          </Button>
        )}
      </header>

      <SectionCard
        title="Clientes delegados"
        description="Empresas que han autorizado explícitamente a tu organización."
        icon={<Building2 className="size-4" />}
      >
        {clientsQuery.isLoading ? (
          <p className="text-sm text-muted-foreground">Cargando clientes...</p>
        ) : clients.length === 0 ? (
          <p className="text-sm text-muted-foreground">
            Todavía no tienes clientes con delegación activa.
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead>
                <tr className="border-b border-border text-xs uppercase text-muted-foreground">
                  <th className="py-2 pr-4">Cliente</th>
                  <th className="py-2 pr-4">Activos</th>
                  <th className="py-2 pr-4">KEV abiertas</th>
                  <th className="py-2 pr-4">Correo</th>
                  <th className="py-2 pr-4">Última evidencia</th>
                  <th className="py-2 pr-4">Permisos</th>
                  <th className="py-2 text-right">Acción</th>
                </tr>
              </thead>
              <tbody>
                {clients.map((item) => {
                  const isActing = actingTenant?.id === item.client_tenant_id;
                  return (
                    <tr key={item.delegation_id} className="border-b border-border/60">
                      <td className="py-3 pr-4 font-medium">{item.client_name}</td>
                      <td className="py-3 pr-4">{item.asset_count}</td>
                      <td className="py-3 pr-4">{item.open_kev_count}</td>
                      <td className="py-3 pr-4">{postureLabel(item.email_posture_status)}</td>
                      <td className="py-3 pr-4">
                        {item.last_evidence_at
                          ? new Date(item.last_evidence_at).toLocaleDateString("es-ES")
                          : "Sin evidencias"}
                      </td>
                      <td className="py-3 pr-4">
                        <div className="flex flex-wrap gap-1">
                          {item.permissions.map((p) => (
                            <span
                              key={p}
                              className="rounded bg-muted px-1.5 py-0.5 text-xs text-muted-foreground"
                            >
                              {p}
                            </span>
                          ))}
                        </div>
                      </td>
                      <td className="py-3 text-right">
                        {isActing ? (
                          <Button
                            size="sm"
                            variant="outline"
                            onClick={() => selectActingTenant(null)}
                          >
                            Salir
                          </Button>
                        ) : (
                          <Button
                            size="sm"
                            onClick={() =>
                              selectActingTenant({
                                id: item.client_tenant_id,
                                name: item.client_name,
                              })
                            }
                          >
                            Actuar en cliente
                          </Button>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </SectionCard>

      {isAdmin && (
        <div className="grid gap-6 md:grid-cols-2">
          <SectionCard
            title="Aceptar invitación de cliente"
            description="Introduce el token que te ha facilitado el administrador del cliente."
            icon={<KeyRound className="size-4" />}
          >
            <form onSubmit={handleAccept} className="space-y-3">
              <label className="block text-sm font-medium" htmlFor="accept-delegation-token">
                Token de invitación
              </label>
              <input
                id="accept-delegation-token"
                type="text"
                value={acceptToken}
                onChange={(e) => setAcceptToken(e.target.value)}
                placeholder="Pega aquí el token..."
                className="w-full rounded-md border border-border bg-background px-3 py-2 text-sm"
              />
              <Button type="submit" disabled={acceptMutation.isPending || !acceptToken.trim()}>
                {acceptMutation.isPending ? "Aceptando..." : "Aceptar delegación"}
              </Button>
            </form>
          </SectionCard>

          <SectionCard
            title="Autorizar a un proveedor IT"
            description="Crea una invitación con permisos acotados para que un proveedor gestione tu organización."
            icon={<ShieldCheck className="size-4" />}
          >
            <form onSubmit={handleCreateInvitation} className="space-y-3">
              <div className="flex flex-wrap gap-3">
                {ALL_PERMISSIONS.map((perm) => (
                  <label key={perm.id} className="flex items-center gap-1.5 text-sm">
                    <input
                      type="checkbox"
                      checked={selectedPermissions.includes(perm.id)}
                      onChange={() => togglePermission(perm.id)}
                    />
                    {perm.label}
                  </label>
                ))}
              </div>
              <div className="flex items-center gap-2">
                <label htmlFor="delegation-days" className="text-sm">
                  Duración (días):
                </label>
                <input
                  id="delegation-days"
                  type="number"
                  min={1}
                  max={365}
                  value={delegationDays}
                  onChange={(e) => setDelegationDays(Number(e.target.value))}
                  className="w-24 rounded-md border border-border bg-background px-2 py-1 text-sm"
                />
              </div>
              <Button
                type="submit"
                disabled={createMutation.isPending || selectedPermissions.length === 0}
              >
                {createMutation.isPending ? "Generando..." : "Generar invitación"}
              </Button>
              {createdToken && (
                <div className="rounded-md border border-border bg-muted/40 p-2 text-xs">
                  <span className="font-medium">Token generado: </span>
                  <code className="break-all">{createdToken}</code>
                </div>
              )}
            </form>

            {granted.length > 0 && (
              <div className="mt-4 space-y-2 border-t border-border pt-3">
                <h3 className="text-xs font-medium uppercase text-muted-foreground">
                  Delegaciones concedidas
                </h3>
                {granted.map((d) => (
                  <div
                    key={d.id}
                    className="flex items-center justify-between rounded border border-border/60 px-3 py-2 text-xs"
                  >
                    <div>
                      <span className="font-medium">{d.provider_name ?? d.provider_tenant_id}</span>
                      <span className="ml-2 text-muted-foreground">
                        ({d.permissions.join(", ")}) · {d.status}
                      </span>
                    </div>
                    {d.status === "active" && (
                      <Button
                        size="sm"
                        variant="outline"
                        disabled={revokeMutation.isPending}
                        onClick={() => revokeMutation.mutate(d.id)}
                      >
                        Revocar
                      </Button>
                    )}
                  </div>
                ))}
              </div>
            )}
          </SectionCard>
        </div>
      )}
    </div>
  );
}
