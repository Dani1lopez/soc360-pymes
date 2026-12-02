import { useEffect, useRef, useState } from "react";
import type { InvitationCreateResponse, RelationshipResponse, ShareScope } from "@/api/schema";
import { Button } from "@/components/ui/button";
import {
  RELATIONSHIPS_PAGE_SIZE,
  useCreateInvitation,
  useCreateShareGrant,
  useRevokeRelationship,
  useSupplierRelationships,
} from "../hooks/use-trust-profile";
import {
  ALL_SHARE_SCOPES,
  SHARE_SCOPE_LABELS,
  formatAbsoluteDate,
  formatRelativeDate,
} from "../lib/scopes";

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
  const dialogRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !isPending) {
        onCancel();
        return;
      }
      if (event.key === "Tab" && dialogRef.current) {
        const focusables = dialogRef.current.querySelectorAll<HTMLElement>(
          'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])',
        );
        if (focusables.length === 0) return;
        const first = focusables[0];
        const last = focusables[focusables.length - 1];
        if (!first || !last) return;
        if (event.shiftKey && document.activeElement === first) {
          event.preventDefault();
          last.focus();
        } else if (!event.shiftKey && document.activeElement === last) {
          event.preventDefault();
          first.focus();
        }
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [isPending, onCancel]);

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
      <div
        ref={dialogRef}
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
  const [grantTarget, setGrantTarget] = useState<RelationshipResponse | null>(null);
  const [selectedScopes, setSelectedScopes] = useState<ShareScope[]>(["email_posture"]);
  const [actionError, setActionError] = useState<string | null>(null);
  const [grantSuccess, setGrantSuccess] = useState<string | null>(null);

  const relationshipsQuery = useSupplierRelationships(offset, RELATIONSHIPS_PAGE_SIZE);
  const createInvitationMutation = useCreateInvitation();
  const revokeMutation = useRevokeRelationship();
  const createGrantMutation = useCreateShareGrant();

  async function handleCreateInvitation() {
    setActionError(null);
    try {
      const inv = await createInvitationMutation.mutateAsync("as_supplier");
      setCreatedInvitation(inv);
    } catch {
      setActionError("No se pudo generar la invitación. Inténtalo de nuevo.");
    }
  }

  async function handleConfirmRevoke() {
    if (!pendingRevoke) return;
    setActionError(null);
    try {
      await revokeMutation.mutateAsync(pendingRevoke.id);
      setPendingRevoke(null);
    } catch {
      setActionError("No se pudo revocar el acceso compartido. Inténtalo de nuevo.");
      setPendingRevoke(null);
    }
  }

  function toggleScope(scope: ShareScope) {
    setSelectedScopes((prev) =>
      prev.includes(scope) ? prev.filter((item) => item !== scope) : [...prev, scope],
    );
  }

  async function handleSubmitGrant() {
    if (!grantTarget || selectedScopes.length === 0) return;
    setActionError(null);
    setGrantSuccess(null);
    try {
      await createGrantMutation.mutateAsync({
        relationshipId: grantTarget.id,
        body: { scopes: selectedScopes },
      });
      setGrantSuccess("Ámbitos de compartición otorgados correctamente.");
      setGrantTarget(null);
    } catch {
      setActionError("No se pudieron otorgar los ámbitos seleccionados. Inténtalo de nuevo.");
    }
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

      {(createInvitationMutation.isError || actionError) && (
        <div
          role="alert"
          className="rounded-md border border-destructive/40 bg-destructive/10 p-4 text-sm text-destructive"
        >
          {actionError ?? "No se pudo generar la invitación. Inténtalo de nuevo."}
        </div>
      )}

      {grantSuccess && (
        <div
          role="status"
          className="rounded-md border border-border bg-muted/40 p-4 text-sm text-foreground"
        >
          {grantSuccess}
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
                          <div className="inline-flex items-center gap-2">
                            <Button
                              type="button"
                              variant="outline"
                              size="sm"
                              onClick={() => {
                                setGrantTarget(rel);
                                setSelectedScopes(["email_posture"]);
                                setGrantSuccess(null);
                              }}
                            >
                              Otorgar ámbitos
                            </Button>
                            <Button
                              type="button"
                              variant="destructive"
                              size="sm"
                              onClick={() => setPendingRevoke(rel)}
                            >
                              Revocar
                            </Button>
                          </div>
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

      {grantTarget && (
        <section
          aria-label="Otorgar ámbitos de compartición"
          className="space-y-4 rounded-lg border border-border bg-card p-5"
        >
          <div className="flex items-start justify-between gap-4">
            <div>
              <h2 className="text-sm font-semibold">Otorgar ámbitos al cliente</h2>
              <p className="font-mono text-xs text-muted-foreground">
                {grantTarget.customer_tenant_id}
              </p>
            </div>
            <Button type="button" variant="ghost" size="sm" onClick={() => setGrantTarget(null)}>
              Cerrar
            </Button>
          </div>
          <fieldset className="space-y-2">
            <legend className="text-xs font-medium text-muted-foreground">
              Selecciona qué evidencias puede consultar este cliente
            </legend>
            <div className="grid gap-2 sm:grid-cols-2">
              {ALL_SHARE_SCOPES.map((scope) => (
                <label
                  key={scope}
                  className="flex items-center gap-2 rounded-md border border-border px-3 py-2 text-xs"
                >
                  <input
                    type="checkbox"
                    checked={selectedScopes.includes(scope)}
                    onChange={() => toggleScope(scope)}
                  />
                  <span>{SHARE_SCOPE_LABELS[scope]}</span>
                </label>
              ))}
            </div>
          </fieldset>
          <div className="flex justify-end gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={createGrantMutation.isPending}
              onClick={() => setGrantTarget(null)}
            >
              Cancelar
            </Button>
            <Button
              type="button"
              size="sm"
              disabled={createGrantMutation.isPending || selectedScopes.length === 0}
              onClick={() => void handleSubmitGrant()}
            >
              {createGrantMutation.isPending ? "Guardando..." : "Guardar ámbitos"}
            </Button>
          </div>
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
