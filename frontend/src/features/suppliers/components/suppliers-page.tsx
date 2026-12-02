import { useState, type FormEvent } from "react";
import { Link } from "@tanstack/react-router";
import type { InvitationCreateResponse } from "@/api/schema";
import { Button } from "@/components/ui/button";
import {
  SUPPLIERS_PAGE_SIZE,
  useAcceptSupplierInvitation,
  useInviteSupplier,
  useSuppliersList,
} from "../hooks/use-suppliers";
import { formatAbsoluteDate, formatRelativeDate } from "../lib/format";

export type SuppliersPageProps = {
  /** Whether the current user can invite new suppliers. */
  canManage?: boolean;
};

export function SuppliersPage({ canManage = true }: SuppliersPageProps) {
  const [offset, setOffset] = useState(0);
  const [invitation, setInvitation] = useState<InvitationCreateResponse | null>(null);
  const [copied, setCopied] = useState(false);
  const [inviteError, setInviteError] = useState<string | null>(null);
  const [acceptToken, setAcceptToken] = useState("");
  const [acceptFeedback, setAcceptFeedback] = useState<{
    kind: "success" | "error";
    message: string;
  } | null>(null);

  const suppliersQuery = useSuppliersList(offset, SUPPLIERS_PAGE_SIZE);
  const inviteMutation = useInviteSupplier();
  const acceptMutation = useAcceptSupplierInvitation();

  async function handleInvite() {
    setCopied(false);
    setInviteError(null);
    try {
      const inv = await inviteMutation.mutateAsync();
      setInvitation(inv);
    } catch {
      setInviteError("No se pudo generar la invitación. Inténtalo de nuevo.");
    }
  }

  async function handleAcceptInvitation(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const trimmed = acceptToken.trim();
    if (!trimmed) return;
    setAcceptFeedback(null);
    try {
      await acceptMutation.mutateAsync(trimmed);
      setAcceptToken("");
      setAcceptFeedback({
        kind: "success",
        message: "Invitación aceptada. El proveedor ya aparece conectado en tu panel.",
      });
    } catch {
      setAcceptFeedback({
        kind: "error",
        message:
          "No se pudo aceptar la invitación. Comprueba que el token sea válido y no haya caducado.",
      });
    }
  }

  async function handleCopy(token: string) {
    try {
      await navigator.clipboard.writeText(token);
      setCopied(true);
    } catch {
      setCopied(false);
    }
  }

  const items = suppliersQuery.data?.items ?? [];
  const total = suppliersQuery.data?.total ?? 0;

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-start justify-between gap-4">
        <div className="space-y-1">
          <h1 className="text-2xl font-semibold tracking-tight">Proveedores</h1>
          <p className="text-sm text-muted-foreground">
            Consulta el estado de las evidencias que tus proveedores comparten contigo de forma
            verificable.
          </p>
        </div>
        {canManage && (
          <Button
            type="button"
            disabled={inviteMutation.isPending}
            onClick={() => void handleInvite()}
          >
            {inviteMutation.isPending ? "Generando invitación..." : "Invitar a un proveedor"}
          </Button>
        )}
      </header>

      {invitation && (
        <section
          aria-label="Invitación para proveedor"
          className="space-y-3 rounded-lg border border-border bg-card p-4"
        >
          <div className="flex items-start justify-between gap-4">
            <div>
              <h2 className="text-sm font-semibold">Invitación generada</h2>
              <p className="text-xs text-muted-foreground">
                Este token se muestra una sola vez. Envíalo a tu proveedor antes de{" "}
                {formatAbsoluteDate(invitation.expires_at)}.
              </p>
            </div>
            <Button type="button" variant="ghost" size="sm" onClick={() => setInvitation(null)}>
              Cerrar
            </Button>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <code className="flex-1 truncate rounded bg-muted px-3 py-2 font-mono text-xs">
              {invitation.token}
            </code>
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => void handleCopy(invitation.token)}
            >
              {copied ? "Copiado" : "Copiar token"}
            </Button>
          </div>
        </section>
      )}

      {inviteError && (
        <div
          role="alert"
          className="rounded-md border border-destructive/40 bg-destructive/10 p-4 text-sm text-destructive"
        >
          {inviteError}
        </div>
      )}

      {canManage && (
        <section
          aria-label="Aceptar invitación de proveedor"
          className="space-y-3 rounded-lg border border-border bg-card p-4"
        >
          <div>
            <h2 className="text-sm font-semibold">¿Tienes un token de invitación?</h2>
            <p className="text-xs text-muted-foreground">
              Pega el token compartido por tu proveedor para conectar su perfil de confianza.
            </p>
          </div>
          <form
            onSubmit={(e) => void handleAcceptInvitation(e)}
            className="flex flex-wrap items-center gap-2"
          >
            <label htmlFor="accept-invitation-token" className="sr-only">
              Token de invitación
            </label>
            <input
              id="accept-invitation-token"
              type="text"
              value={acceptToken}
              onChange={(e) => setAcceptToken(e.target.value)}
              placeholder="Pega aquí el token de invitación"
              className="min-w-0 flex-1 rounded-md border border-input bg-background px-3 py-2 font-mono text-xs"
            />
            <Button
              type="submit"
              size="sm"
              variant="outline"
              disabled={acceptMutation.isPending || !acceptToken.trim()}
            >
              {acceptMutation.isPending ? "Aceptando..." : "Aceptar invitación"}
            </Button>
          </form>
          {acceptFeedback && (
            <div
              role={acceptFeedback.kind === "error" ? "alert" : "status"}
              className={
                acceptFeedback.kind === "error"
                  ? "rounded-md border border-destructive/40 bg-destructive/10 p-3 text-xs text-destructive"
                  : "rounded-md border border-border bg-muted/40 p-3 text-xs text-foreground"
              }
            >
              {acceptFeedback.message}
            </div>
          )}
        </section>
      )}

      {suppliersQuery.isLoading && (
        <p className="text-sm text-muted-foreground" role="status">
          Cargando panel de proveedores...
        </p>
      )}

      {suppliersQuery.isError && (
        <div
          role="alert"
          className="space-y-2 rounded-md border border-destructive/40 bg-destructive/10 p-4 text-sm text-destructive"
        >
          <p>No se pudo cargar el panel de proveedores.</p>
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => void suppliersQuery.refetch()}
          >
            Reintentar
          </Button>
        </div>
      )}

      {!suppliersQuery.isLoading && !suppliersQuery.isError && items.length === 0 && (
        <section className="space-y-3 rounded-lg border border-dashed border-border bg-card p-8 text-center">
          <h2 className="text-base font-semibold">Aún no tienes proveedores conectados</h2>
          <p className="mx-auto max-w-md text-sm text-muted-foreground">
            Invita a tu primer proveedor para recibir evidencias verificables sin cuestionarios
            manuales.
          </p>
          {canManage && (
            <div>
              <Button
                type="button"
                disabled={inviteMutation.isPending}
                onClick={() => void handleInvite()}
              >
                Invita a tu primer proveedor
              </Button>
            </div>
          )}
        </section>
      )}

      {!suppliersQuery.isLoading && !suppliersQuery.isError && items.length > 0 && (
        <section className="overflow-x-auto rounded-lg border border-border bg-card">
          <table className="w-full text-left text-sm">
            <caption className="sr-only">Lista de proveedores con relación activa</caption>
            <thead className="border-b border-border bg-muted/40 text-xs text-muted-foreground uppercase">
              <tr>
                <th scope="col" className="px-4 py-3 font-medium">
                  Proveedor
                </th>
                <th scope="col" className="px-4 py-3 font-medium">
                  Estado de la relación
                </th>
                <th scope="col" className="px-4 py-3 font-medium">
                  Conectado desde
                </th>
                <th scope="col" className="px-4 py-3 text-right font-medium">
                  Detalle
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {items.map((rel) => (
                <tr key={rel.id}>
                  <th
                    scope="row"
                    className="max-w-xs truncate px-4 py-3 font-mono text-xs font-normal"
                  >
                    <span title={rel.supplier_tenant_id}>{rel.supplier_tenant_id}</span>
                  </th>
                  <td className="px-4 py-3">
                    <span className="inline-flex items-center rounded-md border border-border px-2 py-0.5 text-xs font-medium">
                      {rel.status === "active"
                        ? "Activa"
                        : rel.status === "revoked"
                          ? "Revocada"
                          : "Pendiente"}
                    </span>
                  </td>
                  <td className="px-4 py-3 text-xs text-muted-foreground">
                    <span>{formatAbsoluteDate(rel.activated_at ?? rel.created_at)}</span>
                    {rel.activated_at && (
                      <span className="ml-2">({formatRelativeDate(rel.activated_at)})</span>
                    )}
                  </td>
                  <td className="px-4 py-3 text-right">
                    <Link
                      to="/app/proveedores/$id"
                      params={{ id: rel.id }}
                      className="text-xs font-medium text-primary hover:underline"
                    >
                      Ver evidencias
                    </Link>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>

          {total > SUPPLIERS_PAGE_SIZE && (
            <div className="flex items-center justify-between border-t border-border px-4 py-3 text-xs text-muted-foreground">
              <span>
                Mostrando {offset + 1}–{Math.min(offset + items.length, total)} de {total}
              </span>
              <div className="flex gap-2">
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={offset === 0}
                  onClick={() => setOffset(Math.max(0, offset - SUPPLIERS_PAGE_SIZE))}
                >
                  Anterior
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={offset + SUPPLIERS_PAGE_SIZE >= total}
                  onClick={() => setOffset(offset + SUPPLIERS_PAGE_SIZE)}
                >
                  Siguiente
                </Button>
              </div>
            </div>
          )}
        </section>
      )}
    </div>
  );
}
