import { useState } from "react";
import { Link } from "@tanstack/react-router";
import { Plus } from "lucide-react";
import type { Severity, VulnerabilityResponse } from "@/api/schema";
import { AsyncSection } from "@/components/async-section";
import { ConfirmButton } from "@/components/confirm-button";
import { PageHeader } from "@/components/page-header";
import { Notice } from "@/components/notice";
import { Pagination } from "@/components/pagination";
import { RowTrigger } from "@/components/row-trigger";
import { SEVERITY_LABELS, SeverityBadge } from "@/components/severity-badge";
import { Button } from "@/components/ui/button";
import { Select } from "@/components/ui/select";
import {
  Table,
  TableActions,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { ADMIN_ROLES, hasAnyRole, useCurrentUser, useEffectiveTenantId } from "@/features/auth";
import { assetValuesById, useAssetOptions } from "@/features/assets";
import { scanAssetIds, scanNamesById, useScanOptions } from "@/features/scans";
import { errorMessage } from "@/lib/errors";
import { formatDateTime } from "@/lib/format";
import { VULNERABILITIES_PAGE_SIZE, type VulnerabilitySort } from "../api/vulnerabilities-api";
import { SEVERITIES, assetLabelForScan, formatCvss } from "../lib/vulnerability-labels";

const STALE_INTEL_MS = 7 * 24 * 60 * 60 * 1000;

function formatEpss(score: number | null | undefined): string {
  if (score === null || score === undefined) return "—";
  return `${(score * 100).toFixed(1).replace(".", ",")} %`;
}

function isIntelStale(updatedAt: string | null | undefined): boolean {
  if (!updatedAt) return false;
  const ts = Date.parse(updatedAt);
  if (Number.isNaN(ts)) return false;
  return Date.now() - ts > STALE_INTEL_MS;
}
import { useVulnerabilities } from "../hooks/use-vulnerabilities";
import { useDeleteVulnerability } from "../hooks/use-vulnerability-mutations";
import { VulnerabilityForm } from "./vulnerability-form";
import { VulnerabilityStatusBadge } from "./vulnerability-status-badge";
import { VulnerabilityTriageSheet } from "./vulnerability-triage-sheet";

export function VulnerabilitiesPage() {
  const [offset, setOffset] = useState(0);
  const [scanFilter, setScanFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState<"all" | "open">("all");
  const [severityFilter, setSeverityFilter] = useState<Severity | "all">("all");
  const [sortOrder, setSortOrder] = useState<VulnerabilitySort>("recent");
  const [creating, setCreating] = useState(false);
  // El panel se abre encima del listado: filtros y página siguen montados.
  const [selected, setSelected] = useState<VulnerabilityResponse | null>(null);
  const { data: user } = useCurrentUser();
  const scans = useScanOptions();
  const assets = useAssetOptions();
  const query = useVulnerabilities(offset, scanFilter || null, {
    status: statusFilter === "all" ? undefined : statusFilter,
    severity: severityFilter === "all" ? undefined : severityFilter,
    sort: sortOrder === "priority" ? "priority" : undefined,
  });
  const remove = useDeleteVulnerability();

  // El backend decide con las mismas allowlists; aquí solo se oculta lo que
  // devolvería 403. `ENRICH_ROLES` gobierna el relanzado, en el detalle.
  const canWrite = hasAnyRole(user, ADMIN_ROLES);
  const tenantId = useEffectiveTenantId();
  const canCreate = canWrite && tenantId !== null;

  const scanAssets = scanAssetIds(scans.data?.items);
  const scanNames = scanNamesById(scans.data?.items);
  const assetValues = assetValuesById(assets.data?.items);
  const items = query.data?.items ?? [];
  const total = query.data?.total ?? 0;

  function handleDelete(id: string) {
    remove.mutate(id, {
      onSuccess: () => {
        if (items.length === 1 && offset > 0) {
          setOffset(Math.max(0, offset - VULNERABILITIES_PAGE_SIZE));
        }
      },
    });
  }

  return (
    <section className="space-y-6">
      <PageHeader
        title="Vulnerabilidades"
        description="Hallazgos abiertos y cerrados de tus activos."
        actions={
          canCreate && (
            <Button onClick={() => setCreating(true)}>
              <Plus aria-hidden="true" className="size-4" />
              Registrar hallazgo
            </Button>
          )
        }
      />

      <div className="flex flex-wrap items-end gap-3">
        <div className="space-y-2">
          <label htmlFor="vulnerability-filter-scan" className="text-sm font-medium">
            Filtrar por escaneo
          </label>
          <Select
            id="vulnerability-filter-scan"
            className="w-64"
            value={scanFilter}
            onChange={(event) => {
              setScanFilter(event.target.value);
              setOffset(0);
            }}
          >
            <option value="">Todos los escaneos</option>
            {(scans.data?.items ?? []).map((scan) => (
              <option key={scan.id} value={scan.id}>
                {scan.name}
              </option>
            ))}
          </Select>
        </div>
        <div className="space-y-2">
          <label htmlFor="vulnerability-filter-subset" className="text-sm font-medium">
            Mostrar
          </label>
          <Select
            id="vulnerability-filter-subset"
            value={statusFilter}
            onChange={(event) => {
              setStatusFilter(event.target.value === "open" ? "open" : "all");
              setOffset(0);
            }}
          >
            <option value="all">Todo</option>
            <option value="open">Solo abiertas</option>
          </Select>
        </div>
        <div className="space-y-2">
          <label htmlFor="vulnerability-filter-severity" className="text-sm font-medium">
            Filtrar por severidad
          </label>
          <Select
            id="vulnerability-filter-severity"
            value={severityFilter}
            onChange={(event) => {
              setSeverityFilter(SEVERITIES.find((value) => value === event.target.value) ?? "all");
              setOffset(0);
            }}
          >
            <option value="all">Todas</option>
            {SEVERITIES.map((severity) => (
              <option key={severity} value={severity}>
                {SEVERITY_LABELS[severity]}
              </option>
            ))}
          </Select>
        </div>
        <div className="space-y-2">
          <label htmlFor="vulnerability-sort" className="text-sm font-medium">
            Ordenar por
          </label>
          <Select
            id="vulnerability-sort"
            value={sortOrder}
            onChange={(event) => {
              setSortOrder(event.target.value === "priority" ? "priority" : "recent");
              setOffset(0);
            }}
          >
            <option value="recent">Más recientes</option>
            <option value="priority">Prioridad (KEV / EPSS)</option>
          </Select>
        </div>
      </div>

      {query.data !== undefined &&
        (query.data.threat_intel_updated_at === null ||
          query.data.threat_intel_updated_at === undefined) && (
          <Notice>Sin datos de explotación todavía (CISA KEV / FIRST EPSS).</Notice>
        )}

      {query.data?.threat_intel_updated_at && isIntelStale(query.data.threat_intel_updated_at) && (
        <Notice>
          Datos de explotación del {formatDateTime(query.data.threat_intel_updated_at)}.
        </Notice>
      )}

      {canWrite && !canCreate && (
        <Notice>
          {user?.is_superadmin || user?.role === "superadmin"
            ? "Selecciona una organización en la cabecera para crear registros."
            : "Para registrar hallazgos necesitas una cuenta asociada a una organización."}
        </Notice>
      )}

      {remove.error !== null && (
        <p role="alert" className="text-sm text-destructive">
          {errorMessage(remove.error)}
        </p>
      )}

      {creating && (
        <VulnerabilityForm
          tenantId={tenantId}
          initialScanId={scanFilter}
          onCancel={() => setCreating(false)}
          onSaved={() => setCreating(false)}
        />
      )}

      <AsyncSection
        isPending={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        isEmpty={items.length === 0}
        emptyTitle="No hay hallazgos"
        emptyMessage="Cuando un escaneo encuentre algo, aparecerá aquí."
        onRetry={() => void query.refetch()}
      >
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Hallazgo</TableHead>
              <TableHead>Activo</TableHead>
              <TableHead>Severidad</TableHead>
              <TableHead>Estado</TableHead>
              <TableHead>CVSS</TableHead>
              <TableHead>EPSS</TableHead>
              <TableHead>CVE</TableHead>
              <TableHead>Creada</TableHead>
              {canWrite && <TableHead>Acciones</TableHead>}
            </TableRow>
          </TableHeader>
          <TableBody>
            {items.map((vulnerability) => (
              <TableRow key={vulnerability.id}>
                <TableCell className="font-medium">
                  <div className="flex flex-wrap items-center gap-2">
                    <RowTrigger onClick={() => setSelected(vulnerability)}>
                      {vulnerability.title}
                    </RowTrigger>
                    {vulnerability.in_kev === true && (
                      <span className="inline-flex items-center rounded-full bg-destructive/15 px-2 py-0.5 text-xs font-medium text-destructive">
                        Explotada activamente
                      </span>
                    )}
                  </div>
                </TableCell>
                <TableCell data className="text-muted-foreground">
                  {assetLabelForScan(vulnerability.scan_id, scanAssets, assetValues)}
                </TableCell>
                <TableCell>
                  <SeverityBadge severity={vulnerability.severity} />
                </TableCell>
                <TableCell>
                  <VulnerabilityStatusBadge status={vulnerability.status} />
                </TableCell>
                <TableCell data>{formatCvss(vulnerability.cvss_score)}</TableCell>
                <TableCell data className="text-muted-foreground">
                  {formatEpss(vulnerability.epss_score)}
                </TableCell>
                <TableCell data className="text-muted-foreground">
                  {vulnerability.cve_id ?? "—"}
                </TableCell>
                <TableCell data className="text-muted-foreground">
                  {formatDateTime(vulnerability.created_at)}
                </TableCell>
                {canWrite && (
                  <TableCell>
                    <TableActions>
                      <Button variant="outline" size="sm" asChild>
                        <Link to="/app/vulnerabilities/$id" params={{ id: vulnerability.id }}>
                          Ver detalle
                        </Link>
                      </Button>
                      <ConfirmButton
                        label="Eliminar"
                        confirmLabel="Eliminar hallazgo"
                        question="¿Eliminar el hallazgo?"
                        disabled={remove.isPending}
                        onConfirm={() => handleDelete(vulnerability.id)}
                      />
                    </TableActions>
                  </TableCell>
                )}
              </TableRow>
            ))}
          </TableBody>
        </Table>
        <Pagination
          total={total}
          limit={VULNERABILITIES_PAGE_SIZE}
          offset={offset}
          onChange={setOffset}
        />
        <p className="text-xs text-muted-foreground">
          Datos de explotación: CISA KEV (CC0) y FIRST EPSS.
        </p>
      </AsyncSection>

      {selected !== null && (
        <VulnerabilityTriageSheet
          vulnerability={selected}
          assetLabel={assetLabelForScan(selected.scan_id, scanAssets, assetValues)}
          scanName={scanNames[selected.scan_id] ?? ""}
          canWrite={canWrite}
          onClose={() => setSelected(null)}
        />
      )}
    </section>
  );
}
