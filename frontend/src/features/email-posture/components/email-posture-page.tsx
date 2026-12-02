import { useState } from "react";
import { Check, Copy, ExternalLink, Mail, RefreshCw, ShieldAlert } from "lucide-react";
import type {
  EmailOverallPosture,
  EmailPostureDomainSummary,
  EmailPostureGuidanceItem,
  EmailPostureResults,
} from "@/api/schema";
import { ApiError } from "@/api/errors";
import { AsyncSection } from "@/components/async-section";
import { Notice } from "@/components/notice";
import { PageHeader } from "@/components/page-header";
import { Pagination } from "@/components/pagination";
import { SectionCard } from "@/components/section-card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { ENRICH_ROLES, hasAnyRole, useCurrentUser } from "@/features/auth";
import { errorMessage } from "@/lib/errors";
import { formatDateTime } from "@/lib/format";
import { EMAIL_DOMAINS_PAGE_SIZE, EMAIL_HISTORY_PAGE_SIZE } from "../api/email-posture-api";
import {
  useCheckDomainEmailPosture,
  useDomainEmailHistory,
  useEmailDomains,
} from "../hooks/use-email-posture";

const OVERALL_LABEL: Record<EmailOverallPosture, string> = {
  protected: "Protegido frente a suplantación",
  partial: "Protección parcial",
  spoofable: "Expuesto a suplantación",
  unknown: "No verificable (error DNS)",
};

const OVERALL_BADGE_CLASS: Record<EmailOverallPosture, string> = {
  protected: "border-emerald-500/40 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300",
  partial: "border-amber-500/40 bg-amber-500/10 text-amber-700 dark:text-amber-300",
  spoofable: "border-destructive/40 bg-destructive/10 text-destructive",
  unknown: "border-border bg-muted text-muted-foreground",
};

const SEVERITY_LABEL: Record<EmailPostureGuidanceItem["severity"], string> = {
  high: "Prioridad alta",
  medium: "Prioridad media",
  info: "Informativo",
};

function isFullResults(value: unknown): value is EmailPostureResults {
  return (
    typeof value === "object" &&
    value !== null &&
    "spf" in value &&
    "dmarc" in value &&
    "dkim" in value &&
    "mta_sts" in value
  );
}

function ProtocolSummaryGrid({ results }: { results: EmailPostureResults }) {
  return (
    <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
      <div className="rounded-md border border-border p-3">
        <p className="text-xs font-medium text-muted-foreground">SPF</p>
        <p className="mt-1 text-sm font-semibold">{results.spf.status}</p>
        {results.spf.record && (
          <code className="mt-1 block break-all text-xs text-muted-foreground">
            {results.spf.record}
          </code>
        )}
      </div>
      <div className="rounded-md border border-border p-3">
        <p className="text-xs font-medium text-muted-foreground">DMARC</p>
        <p className="mt-1 text-sm font-semibold">
          {results.dmarc.status}
          {results.dmarc.policy ? ` (p=${results.dmarc.policy})` : ""}
        </p>
        {results.dmarc.record && (
          <code className="mt-1 block break-all text-xs text-muted-foreground">
            {results.dmarc.record}
          </code>
        )}
      </div>
      <div className="rounded-md border border-border p-3">
        <p className="text-xs font-medium text-muted-foreground">DKIM</p>
        <p className="mt-1 text-sm font-semibold">{results.dkim.status}</p>
        <p className="mt-1 text-xs text-muted-foreground">
          {results.dkim.found_selectors && results.dkim.found_selectors.length > 0
            ? `Selectores encontrados: ${results.dkim.found_selectors.join(", ")}`
            : `Probados: ${(results.dkim.tested_selectors ?? []).join(", ")}`}
        </p>
      </div>
      <div className="rounded-md border border-border p-3">
        <p className="text-xs font-medium text-muted-foreground">MTA-STS</p>
        <p className="mt-1 text-sm font-semibold">{results.mta_sts.status}</p>
        {results.mta_sts.record && (
          <code className="mt-1 block break-all text-xs text-muted-foreground">
            {results.mta_sts.record}
          </code>
        )}
      </div>
    </div>
  );
}

function GuidanceList({ items }: { items: EmailPostureGuidanceItem[] }) {
  const [copiedCode, setCopiedCode] = useState<string | null>(null);

  async function handleCopy(code: string, record: string) {
    try {
      await navigator.clipboard.writeText(record);
      setCopiedCode(code);
      window.setTimeout(() => setCopiedCode((curr) => (curr === code ? null : curr)), 2000);
    } catch {
      setCopiedCode(null);
    }
  }

  if (items.length === 0) {
    return (
      <p className="text-sm text-muted-foreground">
        No hay acciones pendientes detectadas en la última comprobación.
      </p>
    );
  }

  return (
    <div className="space-y-3">
      {items.map((item) => (
        <article key={item.code} className="space-y-2 rounded-md border border-border p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-sm font-semibold text-foreground">{item.title}</h3>
            <span className="inline-flex items-center rounded-md border border-border px-2 py-0.5 text-xs font-medium">
              {SEVERITY_LABEL[item.severity]}
            </span>
          </div>
          <p className="text-sm text-muted-foreground">{item.what_it_means}</p>
          <ol className="list-decimal space-y-1 pl-5 text-sm text-foreground">
            {item.steps.map((step, index) => (
              <li key={index}>{step}</li>
            ))}
          </ol>
          {item.suggested_record && (
            <div className="space-y-1.5 rounded-md bg-muted/50 p-3">
              {item.suggested_record_host && (
                <p className="text-xs text-muted-foreground">
                  Nombre del registro TXT: <code>{item.suggested_record_host}</code>
                </p>
              )}
              <div className="flex flex-wrap items-center justify-between gap-2">
                <code className="break-all text-xs text-foreground">{item.suggested_record}</code>
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  onClick={() => void handleCopy(item.code, item.suggested_record!)}
                >
                  {copiedCode === item.code ? (
                    <>
                      <Check className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
                      Copiado
                    </>
                  ) : (
                    <>
                      <Copy className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
                      Copiar registro
                    </>
                  )}
                </Button>
              </div>
            </div>
          )}
          <a
            href={item.reference_url}
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-1 text-xs text-primary hover:underline"
          >
            Guía de INCIBE
            <ExternalLink className="h-3 w-3" aria-hidden="true" />
          </a>
        </article>
      ))}
    </div>
  );
}

export function EmailPosturePage() {
  const { data: user } = useCurrentUser();
  const writable = user ? hasAnyRole(user, ENRICH_ROLES) : false;

  const [domainsOffset, setDomainsOffset] = useState(0);
  const [selectedAssetId, setSelectedAssetId] = useState<string | null>(null);
  const [historyOffset, setHistoryOffset] = useState(0);
  const [selectorsInput, setSelectorsInput] = useState("");
  const [actionError, setActionError] = useState<string | null>(null);

  const domainsQuery = useEmailDomains(domainsOffset, EMAIL_DOMAINS_PAGE_SIZE);
  const checkMutation = useCheckDomainEmailPosture();

  const domains = domainsQuery.data?.items ?? [];

  const selectedDomain: EmailPostureDomainSummary | null =
    domains.find((d) => d.asset_id === selectedAssetId) ?? domains[0] ?? null;

  const historyQuery = useDomainEmailHistory(
    selectedDomain?.asset_id ?? null,
    historyOffset,
    EMAIL_HISTORY_PAGE_SIZE,
  );

  function handleCheckNow(domain: EmailPostureDomainSummary) {
    setActionError(null);
    const parsedSelectors = selectorsInput
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);

    checkMutation.mutate(
      {
        assetId: domain.asset_id,
        body: { dkim_selectors: parsedSelectors },
      },
      {
        onError: (err) => {
          if (err instanceof ApiError && err.status === 429) {
            setActionError(err.message);
            return;
          }
          setActionError(errorMessage(err));
        },
      },
    );
  }

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Postura de correo"
        title="Protección frente a suplantación (SPF, DKIM y DMARC)"
        description="Comprueba los registros DNS de tus dominios verificados y sigue los pasos en español llano para frenar envíos en nombre de tu empresa."
      />

      {actionError && (
        <div
          role="alert"
          className="rounded-md border border-destructive/40 bg-destructive/10 px-3.5 py-2.5 text-sm text-destructive"
        >
          {actionError}
        </div>
      )}

      <SectionCard
        title="Dominios de correo"
        icon={<Mail className="h-4 w-4 text-primary" aria-hidden="true" />}
        description="Solo se pueden comprobar los dominios cuya propiedad esté verificada."
      >
        <AsyncSection
          isPending={domainsQuery.isPending}
          isFetching={domainsQuery.isFetching}
          error={domainsQuery.error}
          onRetry={() => void domainsQuery.refetch()}
          isEmpty={domains.length === 0}
          emptyTitle="No hay dominios registrados"
          emptyMessage="Añade un dominio en Activos y verifica su propiedad."
        >
          <div className="divide-y divide-border rounded-md border border-border">
            {domains.map((item) => {
              const isSelected = item.asset_id === selectedDomain?.asset_id;
              return (
                <div
                  key={item.asset_id}
                  className={`flex flex-wrap items-center justify-between gap-3 p-3.5 ${
                    isSelected ? "bg-muted/40" : ""
                  }`}
                >
                  <button
                    type="button"
                    onClick={() => {
                      setSelectedAssetId(item.asset_id);
                      setHistoryOffset(0);
                    }}
                    className="min-w-0 text-left"
                  >
                    <p className="font-medium text-foreground">{item.domain}</p>
                    <p className="text-xs text-muted-foreground">
                      {item.verified ? "Propiedad verificada" : "Pendiente de verificación"}
                      {item.latest_checked_at
                        ? ` · Evidencia del ${formatDateTime(item.latest_checked_at)}`
                        : " · Sin comprobaciones aún"}
                    </p>
                  </button>
                  <div className="flex flex-wrap items-center gap-2">
                    {item.latest_overall && (
                      <span
                        className={`inline-flex items-center rounded-md border px-2 py-0.5 text-xs font-medium ${OVERALL_BADGE_CLASS[item.latest_overall]}`}
                      >
                        {OVERALL_LABEL[item.latest_overall]}
                      </span>
                    )}
                    {writable && (
                      <Button
                        type="button"
                        size="sm"
                        disabled={!item.verified || checkMutation.isPending}
                        onClick={() => handleCheckNow(item)}
                        title={
                          item.verified
                            ? undefined
                            : "Verifica la propiedad del dominio en Activos antes de comprobar su correo."
                        }
                      >
                        <RefreshCw className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
                        Comprobar ahora
                      </Button>
                    )}
                  </div>
                </div>
              );
            })}
          </div>

          {domainsQuery.data && domainsQuery.data.total > EMAIL_DOMAINS_PAGE_SIZE && (
            <Pagination
              total={domainsQuery.data.total}
              limit={EMAIL_DOMAINS_PAGE_SIZE}
              offset={domainsOffset}
              onChange={setDomainsOffset}
            />
          )}
        </AsyncSection>
      </SectionCard>

      {selectedDomain && (
        <>
          <SectionCard
            title={`Detalle de ${selectedDomain.domain}`}
            description={
              selectedDomain.latest_checked_at
                ? `Evidencia del ${formatDateTime(selectedDomain.latest_checked_at)}`
                : "Todavía no hay una comprobación registrada para este dominio."
            }
            actions={
              writable && selectedDomain.verified ? (
                <div className="flex flex-wrap items-center gap-2">
                  <Input
                    aria-label="Selectores DKIM"
                    placeholder="Selectores DKIM (ej. mailjet, brevo)"
                    value={selectorsInput}
                    onChange={(e) => setSelectorsInput(e.target.value)}
                    className="h-8 w-64 text-xs"
                  />
                  <Button
                    type="button"
                    size="sm"
                    disabled={checkMutation.isPending}
                    onClick={() => handleCheckNow(selectedDomain)}
                  >
                    Comprobar ahora
                  </Button>
                </div>
              ) : null
            }
          >
            {!selectedDomain.verified && (
              <Notice>
                Verifica la propiedad del dominio en Activos antes de comprobar su correo.
              </Notice>
            )}

            {selectedDomain.latest_overall === "unknown" && (
              <Notice>
                No se pudo completar la consulta DNS para este dominio (estado desconocido). El
                servidor DNS tardó demasiado o devolvió un error temporal; vuelve a intentarlo en
                unos minutos.
              </Notice>
            )}

            {isFullResults(selectedDomain.latest_results) && (
              <ProtocolSummaryGrid results={selectedDomain.latest_results} />
            )}

            <div className="space-y-2 pt-2">
              <h3 className="flex items-center gap-1.5 text-sm font-semibold">
                <ShieldAlert className="h-4 w-4 text-primary" aria-hidden="true" />
                Pasos recomendados
              </h3>
              <GuidanceList items={selectedDomain.latest_guidance ?? []} />
            </div>
          </SectionCard>

          <SectionCard title="Historial de comprobaciones">
            <AsyncSection
              isPending={historyQuery.isPending}
              isFetching={historyQuery.isFetching}
              error={historyQuery.error}
              onRetry={() => void historyQuery.refetch()}
              isEmpty={(historyQuery.data?.items.length ?? 0) === 0}
              emptyTitle="Sin historial"
              emptyMessage="No hay historial de comprobaciones para este dominio."
            >
              <div className="divide-y divide-border rounded-md border border-border">
                {(historyQuery.data?.items ?? []).map((entry) => (
                  <div
                    key={entry.id}
                    className="flex flex-wrap items-center justify-between gap-2 px-3.5 py-2.5 text-sm"
                  >
                    <span>Evidencia del {formatDateTime(entry.checked_at)}</span>
                    <span
                      className={`inline-flex items-center rounded-md border px-2 py-0.5 text-xs font-medium ${OVERALL_BADGE_CLASS[entry.overall]}`}
                    >
                      {OVERALL_LABEL[entry.overall]}
                    </span>
                  </div>
                ))}
              </div>
              {historyQuery.data && historyQuery.data.total > EMAIL_HISTORY_PAGE_SIZE && (
                <Pagination
                  total={historyQuery.data.total}
                  limit={EMAIL_HISTORY_PAGE_SIZE}
                  offset={historyOffset}
                  onChange={setHistoryOffset}
                />
              )}
            </AsyncSection>
          </SectionCard>
        </>
      )}
    </div>
  );
}
