import { useState } from "react";
import type { AgreementRuleSchema } from "@/api/schema";
import { Button } from "@/components/ui/button";
import { useCurrentUser } from "@/features/auth";
import {
  useAcceptAgreement,
  useDisputeExclusion,
  useProposeAgreement,
  useRejectAgreement,
  useRemediationAgreements,
  useRemediationMetrics,
} from "../hooks/use-remediation";

export type RemediationTabProps = {
  relationshipId: string;
};

const MATCH_LABELS: Record<string, string> = {
  kev: "KEV (explotada conocida)",
  "severity:critical": "Severidad crítica",
  "severity:high": "Severidad alta",
  "severity:medium": "Severidad media",
  "severity:low": "Severidad baja",
};

function formatMttrDays(days: number | null | undefined): string {
  if (days === null || days === undefined) {
    return "Sin datos";
  }
  return `${days.toFixed(1)} días`;
}

function formatLocalDate(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) {
    return iso;
  }
  return d.toLocaleString("es-ES");
}

export function RemediationTab({ relationshipId }: RemediationTabProps) {
  const { data: currentUser } = useCurrentUser();
  const agreementsQuery = useRemediationAgreements(relationshipId);
  const metricsQuery = useRemediationMetrics(relationshipId);
  const proposeMutation = useProposeAgreement(relationshipId);
  const acceptMutation = useAcceptAgreement(relationshipId);
  const rejectMutation = useRejectAgreement(relationshipId);
  const disputeMutation = useDisputeExclusion(relationshipId);

  const [kevDays, setKevDays] = useState("14");
  const [criticalDays, setCriticalDays] = useState("30");
  const [disputingId, setDisputingId] = useState<string | null>(null);
  const [disputeComment, setDisputeComment] = useState("");

  const handlePropose = (e: React.FormEvent) => {
    e.preventDefault();
    const rules: AgreementRuleSchema[] = [
      { match: "kev", days: Math.max(1, Number(kevDays) || 14) },
      { match: "severity:critical", days: Math.max(1, Number(criticalDays) || 30) },
    ];
    proposeMutation.mutate({
      rules,
      effective_from: new Date().toISOString(),
    });
  };

  const handleDisputeSubmit = (exclusionId: string) => {
    if (disputeComment.trim().length < 3) {
      return;
    }
    disputeMutation.mutate(
      { exclusionId, body: { comment: disputeComment.trim() } },
      {
        onSuccess: () => {
          setDisputingId(null);
          setDisputeComment("");
        },
      },
    );
  };

  const metrics = metricsQuery.data;
  const mttrByCategory = metrics?.mttr_by_category ?? {};
  const excludedItems = metrics?.excluded_items ?? [];
  const agreements = agreementsQuery.data?.items ?? [];

  return (
    <div className="space-y-6">
      <section aria-labelledby="remediation-metrics-heading" className="space-y-3">
        <h2 id="remediation-metrics-heading" className="text-lg font-semibold">
          Cumplimiento y tiempo medio de corrección (MTTR)
        </h2>

        {metricsQuery.isLoading && (
          <p className="text-sm text-muted-foreground" role="status">
            Cargando métricas de corrección...
          </p>
        )}

        {metricsQuery.isError && (
          <p className="rounded-md border border-border bg-card p-4 text-sm text-muted-foreground">
            El proveedor aún no comparte métricas de corrección o no hay datos disponibles.
          </p>
        )}

        {metrics && !metrics.has_sufficient_data && (
          <div className="rounded-md border border-dashed border-border bg-card p-4 text-sm text-muted-foreground">
            Estado: <span className="font-medium text-foreground">{metrics.status_label}</span>. No
            se contabilizan incumplimientos sin escaneos completados en el periodo.
          </div>
        )}

        {metrics && metrics.has_sufficient_data && (
          <div className="space-y-4">
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
              <div className="rounded-lg border border-border bg-card p-3">
                <p className="text-xs text-muted-foreground">Corregidas en plazo</p>
                <p className="mt-1 text-xl font-semibold">{metrics.fixed_in_sla}</p>
              </div>
              <div className="rounded-lg border border-border bg-card p-3">
                <p className="text-xs text-muted-foreground">Fuera de plazo</p>
                <p className="mt-1 text-xl font-semibold">{metrics.fixed_out_of_sla}</p>
              </div>
              <div className="rounded-lg border border-border bg-card p-3">
                <p className="text-xs text-muted-foreground">Abiertas en plazo</p>
                <p className="mt-1 text-xl font-semibold">{metrics.open_in_sla}</p>
              </div>
              <div className="rounded-lg border border-border bg-card p-3">
                <p className="text-xs text-muted-foreground">Abiertas vencidas</p>
                <p className="mt-1 text-xl font-semibold">{metrics.open_overdue}</p>
              </div>
              <div className="rounded-lg border border-border bg-card p-3">
                <p className="text-xs text-muted-foreground">MTTR global</p>
                <p className="mt-1 text-xl font-semibold">
                  {formatMttrDays(metrics.overall_mttr_days)}
                </p>
              </div>
            </div>

            {Object.keys(mttrByCategory).length > 0 && (
              <div className="rounded-lg border border-border bg-card p-4">
                <h3 className="text-sm font-medium">MTTR por categoría</h3>
                <ul className="mt-2 grid grid-cols-2 gap-2 text-sm sm:grid-cols-4">
                  {Object.entries(mttrByCategory).map(([cat, days]) => (
                    <li
                      key={cat}
                      className="flex items-center justify-between rounded bg-muted/40 px-3 py-1.5"
                    >
                      <span className="text-muted-foreground">{cat}</span>
                      <span className="font-medium">{formatMttrDays(days)}</span>
                    </li>
                  ))}
                </ul>
              </div>
            )}

            {excludedItems.length > 0 && (
              <div className="space-y-2 rounded-lg border border-border bg-card p-4">
                <h3 className="text-sm font-medium">
                  Exclusiones justificadas ({excludedItems.length})
                </h3>
                <ul className="divide-y divide-border text-sm">
                  {excludedItems.map((item) => (
                    <li key={item.exclusion_id} className="space-y-2 py-2.5">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div>
                          <span className="font-medium">
                            excluida por el proveedor: {item.reason}
                          </span>
                          <span className="ml-2 text-xs text-muted-foreground">
                            ({item.category} · {item.status})
                          </span>
                        </div>
                        {!item.disputed && (
                          <Button
                            type="button"
                            size="sm"
                            variant="outline"
                            onClick={() => setDisputingId(item.exclusion_id)}
                          >
                            En desacuerdo
                          </Button>
                        )}
                      </div>

                      {item.disputed && (
                        <p className="text-xs text-amber-700 dark:text-amber-400">
                          Marcada en desacuerdo: {item.dispute_comment}
                        </p>
                      )}

                      {disputingId === item.exclusion_id && (
                        <div className="flex flex-col gap-2 pt-1 sm:flex-row">
                          <label className="sr-only" htmlFor={`dispute-${item.exclusion_id}`}>
                            Comentario de desacuerdo
                          </label>
                          <input
                            id={`dispute-${item.exclusion_id}`}
                            type="text"
                            value={disputeComment}
                            onChange={(e) => setDisputeComment(e.target.value)}
                            placeholder="Explica el motivo del desacuerdo..."
                            className="flex-1 rounded-md border border-input bg-background px-3 py-1.5 text-sm"
                          />
                          <Button
                            type="button"
                            size="sm"
                            disabled={disputeMutation.isPending}
                            onClick={() => handleDisputeSubmit(item.exclusion_id)}
                          >
                            Enviar desacuerdo
                          </Button>
                        </div>
                      )}
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        )}
      </section>

      <section aria-labelledby="remediation-agreements-heading" className="space-y-3">
        <h2 id="remediation-agreements-heading" className="text-lg font-semibold">
          Acuerdos de corrección
        </h2>

        {agreements.length > 0 && (
          <ul className="space-y-2">
            {agreements.map((ag) => (
              <li
                key={ag.id}
                className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border bg-card p-3 text-sm"
              >
                <div className="space-y-1">
                  <div className="flex items-center gap-2">
                    <span className="rounded border border-border px-2 py-0.5 text-xs font-medium">
                      {ag.status}
                    </span>
                    <span className="text-xs text-muted-foreground">
                      Vigente desde: {formatLocalDate(ag.effective_from)}
                    </span>
                  </div>
                  <div className="flex flex-wrap gap-2 text-xs text-muted-foreground">
                    {ag.rules.map((r) => (
                      <span key={r.match}>
                        {MATCH_LABELS[r.match] ?? r.match}: {r.days} días
                      </span>
                    ))}
                  </div>
                </div>
                {ag.status === "proposed" &&
                  (currentUser?.tenant_id && ag.proposed_by_tenant_id === currentUser.tenant_id ? (
                    <span className="text-xs text-muted-foreground">
                      Pendiente de la contraparte
                    </span>
                  ) : (
                    <div className="flex items-center gap-2">
                      <Button
                        type="button"
                        size="sm"
                        disabled={acceptMutation.isPending || rejectMutation.isPending}
                        onClick={() => acceptMutation.mutate(ag.id)}
                      >
                        Aceptar acuerdo
                      </Button>
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        disabled={acceptMutation.isPending || rejectMutation.isPending}
                        onClick={() => rejectMutation.mutate(ag.id)}
                      >
                        Rechazar
                      </Button>
                    </div>
                  ))}
              </li>
            ))}
          </ul>
        )}

        <form
          onSubmit={handlePropose}
          className="flex flex-wrap items-end gap-3 rounded-lg border border-border bg-card p-4"
        >
          <div>
            <label
              htmlFor="sla-kev-days"
              className="block text-xs font-medium text-muted-foreground"
            >
              Plazo KEV (días)
            </label>
            <input
              id="sla-kev-days"
              type="number"
              min={1}
              max={3650}
              value={kevDays}
              onChange={(e) => setKevDays(e.target.value)}
              className="mt-1 w-28 rounded-md border border-input bg-background px-2.5 py-1.5 text-sm"
            />
          </div>
          <div>
            <label
              htmlFor="sla-critical-days"
              className="block text-xs font-medium text-muted-foreground"
            >
              Plazo crítica (días)
            </label>
            <input
              id="sla-critical-days"
              type="number"
              min={1}
              max={3650}
              value={criticalDays}
              onChange={(e) => setCriticalDays(e.target.value)}
              className="mt-1 w-28 rounded-md border border-input bg-background px-2.5 py-1.5 text-sm"
            />
          </div>
          <Button type="submit" size="sm" disabled={proposeMutation.isPending}>
            Proponer acuerdo
          </Button>
        </form>

        {(proposeMutation.isError ||
          acceptMutation.isError ||
          rejectMutation.isError ||
          disputeMutation.isError) && (
          <p
            role="alert"
            className="rounded-md border border-destructive/40 bg-destructive/10 px-3 py-2 text-xs text-destructive"
          >
            {proposeMutation.error?.message ??
              acceptMutation.error?.message ??
              rejectMutation.error?.message ??
              disputeMutation.error?.message ??
              "No se pudo completar la operación."}
          </p>
        )}
      </section>
    </div>
  );
}
