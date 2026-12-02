import { useState } from "react";
import { AlertTriangle, ExternalLink } from "lucide-react";
import type { IncidentCategory, IncidentResponse } from "@/api/schema";
import { PageHeader } from "@/components/page-header";
import { Pagination } from "@/components/pagination";
import { SectionCard } from "@/components/section-card";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { formatDateTime } from "@/lib/format";
import { INCIDENTS_PAGE_SIZE } from "../api/incidents-api";
import { useCloseIncident, useDeclareIncident, useIncidentsList } from "../hooks/use-incidents";
import { INCIDENT_CATEGORY_LABELS, formatRemainingCountdown } from "../lib/format";

const CATEGORIES: IncidentCategory[] = [
  "data_breach",
  "ransomware",
  "unauthorized_access",
  "service_disruption",
  "supply_chain",
  "other",
];

export function IncidentsPage({ canManage }: { canManage: boolean }) {
  const [offset, setOffset] = useState(0);
  const { data, isLoading, isError } = useIncidentsList(offset);
  const declareMutation = useDeclareIncident();
  const closeMutation = useCloseIncident();

  const [category, setCategory] = useState<IncidentCategory>("data_breach");
  const [affectsPersonalData, setAffectsPersonalData] = useState(false);
  const [chileApplies, setChileApplies] = useState(false);
  const [summary, setSummary] = useState("");
  const [confirmOpen, setConfirmOpen] = useState(false);

  const [closingTarget, setClosingTarget] = useState<IncidentResponse | null>(null);
  const [closeReason, setCloseReason] = useState("");

  const items = data?.items ?? [];
  const total = data?.total ?? 0;

  const summaryTrimmed = summary.trim();
  const canSubmitDeclare =
    summaryTrimmed.length >= 10 &&
    summaryTrimmed.length <= 500 &&
    !summaryTrimmed.includes("<") &&
    !summaryTrimmed.includes(">");

  function handleConfirmDeclare() {
    declareMutation.mutate(
      {
        category,
        affects_personal_data: affectsPersonalData,
        chile_applies: chileApplies,
        summary_for_customers: summaryTrimmed,
      },
      {
        onSuccess: () => {
          setConfirmOpen(false);
          setSummary("");
          setAffectsPersonalData(false);
          setChileApplies(false);
        },
      },
    );
  }

  function handleConfirmClose() {
    if (!closingTarget) return;
    closeMutation.mutate(
      { id: closingTarget.id, body: { reason: closeReason.trim() } },
      {
        onSuccess: () => {
          setClosingTarget(null);
          setCloseReason("");
        },
      },
    );
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="Incidentes"
        description="Declaración de incidentes para clientes conectados y seguimiento de plazos orientativos."
      />

      {canManage && (
        <SectionCard
          title="Declarar incidente"
          description="El resumen se enviará como aviso en texto plano a tus clientes con compartición vigente. Los plazos mostrados son orientativos y no constituyen asesoramiento legal."
        >
          <form
            className="space-y-4"
            onSubmit={(e) => {
              e.preventDefault();
              if (canSubmitDeclare) setConfirmOpen(true);
            }}
          >
            <div className="grid gap-4 sm:grid-cols-2">
              <label className="block space-y-1.5 text-sm">
                <span className="font-medium">Categoría</span>
                <select
                  aria-label="Categoría del incidente"
                  value={category}
                  onChange={(e) => setCategory(e.target.value as IncidentCategory)}
                  className="w-full rounded-md border border-input bg-background px-3 py-2 text-sm"
                >
                  {CATEGORIES.map((c) => (
                    <option key={c} value={c}>
                      {INCIDENT_CATEGORY_LABELS[c]}
                    </option>
                  ))}
                </select>
              </label>

              <div className="flex flex-col justify-end gap-2 text-sm">
                <label className="flex items-center gap-2">
                  <input
                    type="checkbox"
                    checked={affectsPersonalData}
                    onChange={(e) => setAffectsPersonalData(e.target.checked)}
                  />
                  <span>Afecta a datos personales (RGPD 72 h orientativo)</span>
                </label>
                <label className="flex items-center gap-2">
                  <input
                    type="checkbox"
                    checked={chileApplies}
                    onChange={(e) => setChileApplies(e.target.checked)}
                  />
                  <span>Mostrar plazos orientativos de Chile (Ley 21.663 / ANCI)</span>
                </label>
              </div>
            </div>

            <label className="block space-y-1.5 text-sm">
              <span className="font-medium">
                Resumen para clientes ({summaryTrimmed.length}/500)
              </span>
              <Textarea
                aria-label="Resumen para clientes"
                value={summary}
                onChange={(e) => setSummary(e.target.value)}
                rows={3}
                maxLength={500}
                placeholder="Describe brevemente qué ocurrió y qué medidas se están tomando (mínimo 10 caracteres, sin HTML)."
              />
            </label>

            {declareMutation.isError && (
              <p className="text-sm text-destructive" role="alert">
                No se pudo declarar el incidente. Revisa el texto o inténtalo más tarde.
              </p>
            )}

            <Button type="submit" disabled={!canSubmitDeclare || declareMutation.isPending}>
              <AlertTriangle className="mr-1.5 size-4" aria-hidden="true" />
              Declarar incidente y avisar a clientes
            </Button>
          </form>
        </SectionCard>
      )}

      <SectionCard
        title="Historial de incidentes"
        description="Los incidentes nunca se borran; si se declararon por error se cierran indicando el motivo."
      >
        {isLoading ? (
          <p className="text-sm text-muted-foreground">Cargando incidentes…</p>
        ) : isError ? (
          <p className="text-sm text-destructive" role="alert">
            No se pudieron cargar los incidentes.
          </p>
        ) : items.length === 0 ? (
          <div className="space-y-1 py-6 text-center">
            <p className="font-medium text-foreground">Sin incidentes declarados</p>
            <p className="text-sm text-muted-foreground">
              No hay incidentes registrados para esta empresa.
            </p>
          </div>
        ) : (
          <div className="space-y-6">
            {items.map((incident) => (
              <article key={incident.id} className="space-y-3 rounded-lg border border-border p-4">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="rounded bg-secondary px-2 py-0.5 font-mono text-xs">
                        {INCIDENT_CATEGORY_LABELS[incident.category as IncidentCategory] ??
                          incident.category}
                      </span>
                      <span
                        className={`rounded px-2 py-0.5 text-xs font-medium ${
                          incident.status === "open"
                            ? "bg-destructive/15 text-destructive"
                            : "bg-muted text-muted-foreground"
                        }`}
                      >
                        {incident.status === "open" ? "Abierto" : "Cerrado"}
                      </span>
                      <span className="text-xs text-muted-foreground">
                        Declarado el {formatDateTime(incident.declared_at)}
                      </span>
                    </div>
                    <p className="text-sm text-foreground">{incident.summary_for_customers}</p>
                    {incident.closed_reason && (
                      <p className="text-xs text-muted-foreground">
                        Motivo de cierre: {incident.closed_reason}
                      </p>
                    )}
                  </div>
                  {canManage && incident.status === "open" && (
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      onClick={() => setClosingTarget(incident)}
                    >
                      Cerrar incidente
                    </Button>
                  )}
                </div>

                {incident.status === "open" && incident.deadlines.length > 0 && (
                  <div className="space-y-2 border-t border-border pt-3">
                    <p className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                      Plazos orientativos (no sustituyen asesoramiento legal)
                    </p>
                    <ul className="grid gap-2 sm:grid-cols-2">
                      {incident.deadlines.map((d) => (
                        <li
                          key={d.key}
                          className="flex flex-col justify-between gap-1 rounded border border-border/70 bg-muted/20 p-2.5 text-xs"
                        >
                          <div className="font-medium text-foreground">{d.title}</div>
                          <div className="flex flex-wrap items-center justify-between gap-2 text-muted-foreground">
                            <span>{formatRemainingCountdown(d.remaining_seconds)}</span>
                            <a
                              href={d.source_url}
                              target="_blank"
                              rel="noreferrer"
                              className="inline-flex items-center gap-1 underline hover:text-foreground"
                            >
                              Fuente oficial
                              <ExternalLink className="size-3" aria-hidden="true" />
                            </a>
                          </div>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </article>
            ))}

            <Pagination
              total={total}
              limit={INCIDENTS_PAGE_SIZE}
              offset={offset}
              onChange={setOffset}
            />
          </div>
        )}
      </SectionCard>

      {confirmOpen && (
        <div
          role="alertdialog"
          aria-modal="true"
          aria-labelledby="declare-confirm-title"
          aria-describedby="declare-confirm-desc"
          className="fixed inset-0 z-50 flex items-center justify-center bg-background/80 p-4 backdrop-blur-sm"
          onKeyDown={(e) => {
            if (e.key === "Escape") setConfirmOpen(false);
          }}
        >
          <div className="w-full max-w-md space-y-4 rounded-lg border border-border bg-card p-6 shadow-lg">
            <h2 id="declare-confirm-title" className="text-lg font-semibold">
              Confirmar declaración de incidente
            </h2>
            <p id="declare-confirm-desc" className="text-sm text-muted-foreground">
              Se enviará una notificación inmediata a todos tus clientes con una compartición
              vigente. Esta acción queda registrada en auditoría.
            </p>
            <div className="flex justify-end gap-2">
              <Button
                type="button"
                variant="outline"
                autoFocus
                onClick={() => setConfirmOpen(false)}
              >
                Cancelar
              </Button>
              <Button
                type="button"
                variant="destructive"
                disabled={declareMutation.isPending}
                onClick={handleConfirmDeclare}
              >
                Confirmar y notificar
              </Button>
            </div>
          </div>
        </div>
      )}

      {closingTarget && (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="close-incident-title"
          className="fixed inset-0 z-50 flex items-center justify-center bg-background/80 p-4 backdrop-blur-sm"
          onKeyDown={(e) => {
            if (e.key === "Escape") setClosingTarget(null);
          }}
        >
          <div className="w-full max-w-md space-y-4 rounded-lg border border-border bg-card p-6 shadow-lg">
            <h2 id="close-incident-title" className="text-lg font-semibold">
              Cerrar incidente
            </h2>
            <label className="block space-y-1.5 text-sm">
              <span className="font-medium">Motivo de cierre (mínimo 5 caracteres)</span>
              <Textarea
                aria-label="Motivo de cierre"
                value={closeReason}
                onChange={(e) => setCloseReason(e.target.value)}
                rows={3}
                maxLength={500}
                placeholder="Ej. Incidente contenido o declarado por error."
              />
            </label>
            <div className="flex justify-end gap-2">
              <Button type="button" variant="outline" onClick={() => setClosingTarget(null)}>
                Cancelar
              </Button>
              <Button
                type="button"
                disabled={closeReason.trim().length < 5 || closeMutation.isPending}
                onClick={handleConfirmClose}
              >
                Confirmar cierre
              </Button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
