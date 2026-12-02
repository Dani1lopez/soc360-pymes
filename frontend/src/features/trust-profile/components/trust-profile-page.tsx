import { useEffect, useState } from "react";
import type { InvitationCreateResponse, RelationshipResponse } from "@/api/schema";
import { Button } from "@/components/ui/button";
import {
  RELATIONSHIPS_PAGE_SIZE,
  useCreateInvitation,
  useRevokeRelationship,
  useSupplierRelationships,
} from "../hooks/use-trust-profile";
import { formatAbsoluteDate, formatRelativeDate } from "../lib/scopes";

export type TrustProfilePageProps = {
  /** Whether the current user can create invitations and revoke relationships. */
  canManage?: boolean;
};

type RevokeDialogProps = {
  relationship: RelationshipResponse;
  isPending: boolean;
  onCancel: () => void;
  onConfirm: () => void;
};

function RevokeConfirmationDialog({
  relationship,
  isPending,
  onCancel,
  onConfirm,
}: RevokeDialogProps) {
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !isPending) {
        onCancel();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [isPending, onCancel]);

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
      <div
        role="alertdialog"
        aria-modal="true"
        aria-labelledby="revoke-dialog-title"
        aria-describedby="revoke-dialog-desc"
        className="w-full max-w-md space-y-4 rounded-lg border border-border bg-card p-6 shadow-lg"
      >
        <h2 id="revoke-dialog-title" className="text-lg font-semibold">
          Revocar acceso compartido
        </h2>
        <p id="revoke-dialog-desc" className="text-sm text-muted-foreground">
          Al revocar la relación con el cliente{" "}
          <span className="font-mono font-medium text-foreground">
            {relationship.customer_tenant_id}
          </span>
          , dejará de ver tus evidencias compartidas de forma inmediata. Podrás volver a invitarlo
          más adelante si lo necesitas.
        </p>
        <div className="flex justify-end gap-2">
          <Button type="button" variant="outline" autoFocus disabled={isPending} onClick={onCancel}>
            Cancelar
          </Button>
          <Button type="button" variant="destructive" disabled={isPending} onClick={onConfirm}>
            {isPending ? "Revocando..." : "Confirmar revocación"}
          </Button>
        </div>
      </div>
    </div>
  );
}

type InvitationBannerProps = {
  invitation: InvitationCreateResponse;
  onDismiss: () => void;
};

function OneTimeInvitationBanner({ invitation, onDismiss }: InvitationBannerProps) {
  const [copied, setCopied] = useState(false);

  async function handleCopy() {
    try {
      await navigator.clipboard.writeText(invitation.token);
      setCopied(true);
    } catch {
      setCopied(false);
    }
  }

  return (
    <section
      aria-label="Token de invitación de un solo uso"
      className="space-y-3 rounded-lg border border-border bg-card p-4"
    >
      <div className="flex items-start justify-between gap-4">
        <div>
          <h2 className="text-sm font-semibold">Invitación lista para compartir</h2>
          <p className="text-xs text-muted-foreground">
            Este token se muestra una sola vez. Cópialo y envíaselo a tu cliente antes de que
            caduque ({formatAbsoluteDate(invitation.expires_at)}).
          </p>
        </div>
        <Button type="button" variant="ghost" size="sm" onClick={onDismiss}>
          Cerrar
        </Button>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <code className="flex-1 truncate rounded bg-muted px-3 py-2 font-mono text-xs">
          {invitation.token}
        </code>
        <Button type="button" variant="outline" size="sm" onClick={() => void handleCopy()}>
          {copied ? "Copiado" : "Copiar token"}
        </Button>
      </div>
    </section>
  );
}

export function TrustProfilePage({ canManage = true }: TrustProfilePageProps) {
  const [offset, setOffset] = useState(0);
  const [createdInvitation, setCreatedInvitation] = useState<InvitationCreateResponse | null>(null);
  const [pendingRevoke, setPendingRevoke] = useState<RelationshipResponse | null>(null);

  const relationshipsQuery = useSupplierRelationships(offset, RELATIONSHIPS_PAGE_SIZE);
  const createInvitationMutation = useCreateInvitation();
  const revokeMutation = useRevokeRelationship();

  async function handleCreateInvitation() {
    const inv = await createInvitationMutation.mutateAsync("as_supplier");
    setCreatedInvitation(inv);
  }

  async function handleConfirmRevoke() {
    if (!pendingRevoke) return;
    await revokeMutation.mutateAsync(pendingRevoke.id);
    setPendingRevoke(null);
  }

  const items = relationshipsQuery.data?.items ?? [];
  const total = relationshipsQuery.data?.total ?? 0;

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-start justify-between gap-4">
        <div className="space-y-1">
          <h1 className="text-2xl font-semibold tracking-tight">Perfil de confianza</h1>
          <p className="text-sm text-muted-foreground">
            Controla qué clientes tienen acceso a tus evidencias verificables y revoca el acceso en
            cualquier momento.
          </p>
        </div>
        {canManage && (
          <Button
            type="button"
            disabled={createInvitationMutation.isPending}
            onClick={() => void handleCreateInvitation()}
          >
            {createInvitationMutation.isPending
              ? "Generando invitación..."
              : "Compartir con un cliente"}
          </Button>
        )}
      </header>

      {createdInvitation && (
        <OneTimeInvitationBanner
          invitation={createdInvitation}
          onDismiss={() => setCreatedInvitation(null)}
        />
      )}

      {createInvitationMutation.isError && (
        <div
          role="alert"
          className="rounded-md border border-destructive/40 bg-destructive/10 p-4 text-sm text-destructive"
        >
          No se pudo generar la invitación. Inténtalo de nuevo.
        </div>
      )}

      {relationshipsQuery.isLoading && (
        <p className="text-sm text-muted-foreground" role="status">
          Cargando relaciones compartidas...
        </p>
      )}

      {relationshipsQuery.isError && (
        <div
          role="alert"
          className="space-y-2 rounded-md border border-destructive/40 bg-destructive/10 p-4 text-sm text-destructive"
        >
          <p>No se pudo cargar tu lista de clientes con acceso compartido.</p>
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => void relationshipsQuery.refetch()}
          >
            Reintentar
          </Button>
        </div>
      )}

      {!relationshipsQuery.isLoading && !relationshipsQuery.isError && items.length === 0 && (
        <section className="space-y-3 rounded-lg border border-dashed border-border bg-card p-8 text-center">
          <h2 className="text-base font-semibold">Todavía no compartes tu perfil con clientes</h2>
          <p className="mx-auto max-w-md text-sm text-muted-foreground">
            Genera una invitación de un solo uso para que tu primer cliente pueda consultar tus
            evidencias verificables con tu consentimiento.
          </p>
          {canManage && (
            <div>
              <Button
                type="button"
                disabled={createInvitationMutation.isPending}
                onClick={() => void handleCreateInvitation()}
              >
                Compartir con un cliente
              </Button>
            </div>
          )}
        </section>
      )}

      {!relationshipsQuery.isLoading && !relationshipsQuery.isError && items.length > 0 && (
        <section className="overflow-x-auto rounded-lg border border-border bg-card">
          <table className="w-full text-left text-sm">
            <caption className="sr-only">Clientes con acceso a tu perfil de confianza</caption>
            <thead className="border-b border-border bg-muted/40 text-xs text-muted-foreground uppercase">
              <tr>
                <th scope="col" className="px-4 py-3 font-medium">
                  Cliente
                </th>
                <th scope="col" className="px-4 py-3 font-medium">
                  Estado
                </th>
                <th scope="col" className="px-4 py-3 font-medium">
                  Activada
                </th>
                {canManage && (
                  <th scope="col" className="px-4 py-3 text-right font-medium">
                    Acciones
                  </th>
                )}
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {items.map((rel) => {
                const isActive = rel.status === "active";
                return (
                  <tr key={rel.id}>
                    <th
                      scope="row"
                      className="max-w-xs truncate px-4 py-3 font-mono text-xs font-normal"
                    >
                      <span title={rel.customer_tenant_id}>{rel.customer_tenant_id}</span>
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
                    {canManage && (
                      <td className="px-4 py-3 text-right">
                        {isActive ? (
                          <Button
                            type="button"
                            variant="destructive"
                            size="sm"
                            onClick={() => setPendingRevoke(rel)}
                          >
                            Revocar
                          </Button>
                        ) : (
                          <span className="text-xs text-muted-foreground">Sin acciones</span>
                        )}
                      </td>
                    )}
                  </tr>
                );
              })}
            </tbody>
          </table>

          {total > RELATIONSHIPS_PAGE_SIZE && (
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
                  onClick={() => setOffset(Math.max(0, offset - RELATIONSHIPS_PAGE_SIZE))}
                >
                  Anterior
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={offset + RELATIONSHIPS_PAGE_SIZE >= total}
                  onClick={() => setOffset(offset + RELATIONSHIPS_PAGE_SIZE)}
                >
                  Siguiente
                </Button>
              </div>
            </div>
          )}
        </section>
      )}

      {pendingRevoke && (
        <RevokeConfirmationDialog
          relationship={pendingRevoke}
          isPending={revokeMutation.isPending}
          onCancel={() => setPendingRevoke(null)}
          onConfirm={() => void handleConfirmRevoke()}
        />
      )}
    </div>
  );
}
