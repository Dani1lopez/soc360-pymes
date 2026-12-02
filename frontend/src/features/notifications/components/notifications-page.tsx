import { useState } from "react";
import { Check, CheckCheck } from "lucide-react";
import { PageHeader } from "@/components/page-header";
import { Pagination } from "@/components/pagination";
import { SectionCard } from "@/components/section-card";
import { Button } from "@/components/ui/button";
import { formatDateTime } from "@/lib/format";
import { NOTIFICATIONS_PAGE_SIZE } from "../api/notifications-api";
import {
  useMarkAllNotificationsRead,
  useMarkNotificationRead,
  useNotificationsList,
} from "../hooks/use-notifications";

const KIND_LABELS: Record<string, string> = {
  kev_exposure: "Exposición KEV",
  incident_declared: "Incidente declarado",
  incident_closed: "Incidente cerrado",
};

export function NotificationsPage() {
  const [unreadOnly, setUnreadOnly] = useState(false);
  const [offset, setOffset] = useState(0);

  const { data, isLoading, isError } = useNotificationsList(unreadOnly, offset);
  const markOne = useMarkNotificationRead();
  const markAll = useMarkAllNotificationsRead();

  const items = data?.items ?? [];
  const total = data?.total ?? 0;
  const unreadCount = data?.unread_count ?? 0;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Notificaciones"
        description="Avisos en cascada de proveedores conectados y exposición KEV."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <Button
              type="button"
              variant={unreadOnly ? "default" : "outline"}
              size="sm"
              onClick={() => {
                setUnreadOnly((v) => !v);
                setOffset(0);
              }}
            >
              {unreadOnly ? "Mostrando sin leer" : "Solo sin leer"}
            </Button>
            {unreadCount > 0 && (
              <Button
                type="button"
                variant="outline"
                size="sm"
                disabled={markAll.isPending}
                onClick={() => markAll.mutate()}
              >
                <CheckCheck className="mr-1.5 size-4" aria-hidden="true" />
                Marcar todas como leídas
              </Button>
            )}
          </div>
        }
      />

      <SectionCard
        title="Centro de avisos"
        description={
          unreadCount > 0
            ? `Tienes ${unreadCount} ${unreadCount === 1 ? "notificación sin leer" : "notificaciones sin leer"}.`
            : "Todas las notificaciones están al día."
        }
      >
        {isLoading ? (
          <p className="text-sm text-muted-foreground">Cargando notificaciones…</p>
        ) : isError ? (
          <p className="text-sm text-destructive" role="alert">
            No se pudieron cargar las notificaciones.
          </p>
        ) : items.length === 0 ? (
          <div className="space-y-1 py-6 text-center">
            <p className="font-medium text-foreground">Sin notificaciones</p>
            <p className="text-sm text-muted-foreground">
              {unreadOnly
                ? "No tienes notificaciones pendientes de lectura."
                : "Cuando un proveedor conectado declare un incidente o tenga exposición KEV, aparecerá aquí."}
            </p>
          </div>
        ) : (
          <div className="space-y-4">
            <ul className="divide-y divide-border" aria-label="Lista de notificaciones">
              {items.map((item) => {
                const isUnread = item.read_at === null;
                return (
                  <li
                    key={item.id}
                    className={`flex flex-col gap-2 py-4 sm:flex-row sm:items-start sm:justify-between ${
                      isUnread ? "bg-muted/30 px-3 rounded-md" : ""
                    }`}
                  >
                    <div className="min-w-0 space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="rounded bg-secondary px-2 py-0.5 font-mono text-xs text-secondary-foreground">
                          {KIND_LABELS[item.kind] ?? item.kind}
                        </span>
                        <span className="text-xs text-muted-foreground">
                          {formatDateTime(item.created_at)}
                        </span>
                        {isUnread && (
                          <span className="text-xs font-semibold text-primary">Nueva</span>
                        )}
                      </div>
                      <p className="font-medium text-foreground">{item.title}</p>
                      <p className="text-sm text-muted-foreground">{item.body}</p>
                    </div>
                    {isUnread && (
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        className="shrink-0"
                        disabled={markOne.isPending}
                        onClick={() => markOne.mutate(item.id)}
                      >
                        <Check className="mr-1.5 size-3.5" aria-hidden="true" />
                        Marcar leída
                      </Button>
                    )}
                  </li>
                );
              })}
            </ul>
            <Pagination
              total={total}
              limit={NOTIFICATIONS_PAGE_SIZE}
              offset={offset}
              onChange={setOffset}
            />
          </div>
        )}
      </SectionCard>
    </div>
  );
}
