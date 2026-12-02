import { useState, type FormEvent } from "react";
import {
  useCreateVerifiedIban,
  useIndicators,
  useInvoiceCheck,
  useLookalikes,
  useRetireVerifiedIban,
  useUpdateLookalikeStatus,
  useVerifiedIbans,
} from "./hooks";

type TabId = "invoice" | "lookalikes" | "ibans" | "indicators";

export function CollectiveDefensePage() {
  const [tab, setTab] = useState<TabId>("invoice");
  const [ibanInput, setIbanInput] = useState("");
  const [senderDomain, setSenderDomain] = useState("");
  const [supplierId, setSupplierId] = useState("");
  const [newIban, setNewIban] = useState("");
  const [newIbanLabel, setNewIbanLabel] = useState("");

  const lookalikesQuery = useLookalikes();
  const ibansQuery = useVerifiedIbans();
  const indicatorsQuery = useIndicators();
  const invoiceCheck = useInvoiceCheck();
  const createIban = useCreateVerifiedIban();
  const retireIban = useRetireVerifiedIban();
  const updateLookalike = useUpdateLookalikeStatus();

  function handleInvoiceSubmit(e: FormEvent) {
    e.preventDefault();
    invoiceCheck.mutate({
      supplier_tenant_id: supplierId.trim() ? supplierId.trim() : null,
      iban: ibanInput.trim() ? ibanInput.trim() : null,
      sender_domain: senderDomain.trim() ? senderDomain.trim() : null,
    });
  }

  function handleAddIban(e: FormEvent) {
    e.preventDefault();
    if (!newIban.trim()) return;
    createIban.mutate(
      {
        iban: newIban.trim(),
        label: newIbanLabel.trim() ? newIbanLabel.trim() : null,
      },
      {
        onSuccess: () => {
          setNewIban("");
          setNewIbanLabel("");
        },
      },
    );
  }

  return (
    <div className="mx-auto max-w-5xl space-y-6 p-6">
      <header className="space-y-1">
        <h1 className="text-2xl font-semibold tracking-tight">Defensa colectiva</h1>
        <p className="text-sm text-muted-foreground">
          Comprueba facturas antes de pagar, revisa dominios parecidos sospechosos y gestiona tus
          IBAN verificados para tus clientes.
        </p>
      </header>

      <nav
        className="flex flex-wrap gap-2 border-b pb-2"
        aria-label="Secciones de defensa colectiva"
      >
        {(
          [
            ["invoice", "Comprobar factura"],
            ["lookalikes", "Dominios parecidos"],
            ["ibans", "Mis IBAN verificados"],
            ["indicators", "Indicadores sospechosos"],
          ] as const
        ).map(([id, label]) => (
          <button
            key={id}
            type="button"
            onClick={() => setTab(id)}
            className={`rounded-md px-3 py-1.5 text-sm font-medium transition-colors ${
              tab === id
                ? "bg-primary text-primary-foreground"
                : "bg-muted text-muted-foreground hover:text-foreground"
            }`}
          >
            {label}
          </button>
        ))}
      </nav>

      {tab === "invoice" && (
        <section className="space-y-4 rounded-lg border p-5">
          <h2 className="text-lg font-medium">Comprobar factura</h2>
          <p className="text-sm text-muted-foreground">
            El IBAN se comprueba en memoria y nunca se guarda en claro ni en los registros.
          </p>
          <form onSubmit={handleInvoiceSubmit} className="grid gap-4 sm:grid-cols-2">
            <label className="space-y-1 text-sm">
              <span className="font-medium">IBAN de la factura (opcional)</span>
              <input
                type="text"
                value={ibanInput}
                onChange={(e) => setIbanInput(e.target.value)}
                placeholder="ES91 2100 0418 4502 0005 1332"
                className="w-full rounded-md border bg-background px-3 py-2 text-sm"
              />
            </label>
            <label className="space-y-1 text-sm">
              <span className="font-medium">Dominio del remitente (opcional)</span>
              <input
                type="text"
                value={senderDomain}
                onChange={(e) => setSenderDomain(e.target.value)}
                placeholder="proveedor.es"
                className="w-full rounded-md border bg-background px-3 py-2 text-sm"
              />
            </label>
            <label className="space-y-1 text-sm sm:col-span-2">
              <span className="font-medium">ID del proveedor en SOC360 (opcional)</span>
              <input
                type="text"
                value={supplierId}
                onChange={(e) => setSupplierId(e.target.value)}
                placeholder="UUID del proveedor con relación activa"
                className="w-full rounded-md border bg-background px-3 py-2 text-sm"
              />
            </label>
            <div className="sm:col-span-2">
              <button
                type="submit"
                disabled={invoiceCheck.isPending}
                className="rounded-md bg-primary px-4 py-2 text-sm font-medium text-primary-foreground disabled:opacity-50"
              >
                {invoiceCheck.isPending ? "Comprobando..." : "Comprobar factura"}
              </button>
            </div>
          </form>

          {invoiceCheck.data && (
            <div className="space-y-3 pt-2">
              <h3 className="text-sm font-semibold">Señales detectadas</h3>
              {invoiceCheck.data.signals.length === 0 ? (
                <p className="text-sm text-muted-foreground">
                  No se detectaron alertas para los datos introducidos.
                </p>
              ) : (
                <ul className="space-y-2">
                  {invoiceCheck.data.signals.map((sig) => (
                    <li
                      key={sig.code}
                      className={`rounded-md border p-3 text-sm ${
                        sig.severity === "warning"
                          ? "border-amber-500/50 bg-amber-500/10"
                          : sig.severity === "ok"
                            ? "border-emerald-500/50 bg-emerald-500/10"
                            : "border-border bg-muted/40"
                      }`}
                    >
                      <p className="font-medium">{sig.title}</p>
                      <p className="mt-1 text-xs text-muted-foreground">{sig.why}</p>
                      <p className="mt-1 text-xs font-medium">{sig.what_to_do}</p>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
        </section>
      )}

      {tab === "lookalikes" && (
        <section className="space-y-4 rounded-lg border p-5">
          <h2 className="text-lg font-medium">Alertas de dominios parecidos</h2>
          {lookalikesQuery.isLoading ? (
            <p className="text-sm text-muted-foreground">Cargando dominios...</p>
          ) : (lookalikesQuery.data?.items.length ?? 0) === 0 ? (
            <p className="text-sm text-muted-foreground">
              No hay dominios parecidos sospechosos detectados.
            </p>
          ) : (
            <ul className="divide-y">
              {lookalikesQuery.data?.items.map((item) => (
                <li
                  key={item.id}
                  className="flex flex-wrap items-center justify-between gap-2 py-3"
                >
                  <div>
                    <p className="font-mono text-sm font-medium">{item.candidate}</p>
                    <p className="text-xs text-muted-foreground">
                      Imita a {item.base_domain} · técnica: {item.technique} · estado: {item.status}
                    </p>
                  </div>
                  <div className="flex gap-2">
                    <button
                      type="button"
                      onClick={() =>
                        updateLookalike.mutate({ id: item.id, status: "own_defensive" })
                      }
                      className="rounded border px-2 py-1 text-xs"
                    >
                      Marcar como propio
                    </button>
                    <button
                      type="button"
                      onClick={() => updateLookalike.mutate({ id: item.id, status: "dismissed" })}
                      className="rounded border px-2 py-1 text-xs"
                    >
                      Descartar
                    </button>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}

      {tab === "ibans" && (
        <section className="space-y-4 rounded-lg border p-5">
          <h2 className="text-lg font-medium">IBAN verificados de tu empresa</h2>
          <p className="text-sm text-muted-foreground">
            Solo guardamos la huella HMAC y los 4 últimos dígitos para que tus clientes puedan
            verificar tus facturas.
          </p>
          <form onSubmit={handleAddIban} className="flex flex-wrap gap-3">
            <input
              type="text"
              value={newIban}
              onChange={(e) => setNewIban(e.target.value)}
              placeholder="Nuevo IBAN (ej. ES91...)"
              className="flex-1 rounded-md border bg-background px-3 py-2 text-sm"
            />
            <input
              type="text"
              value={newIbanLabel}
              onChange={(e) => setNewIbanLabel(e.target.value)}
              placeholder="Etiqueta (ej. Cuenta principal)"
              className="w-56 rounded-md border bg-background px-3 py-2 text-sm"
            />
            <button
              type="submit"
              disabled={createIban.isPending}
              className="rounded-md bg-primary px-4 py-2 text-sm font-medium text-primary-foreground"
            >
              Añadir IBAN
            </button>
          </form>

          {(ibansQuery.data?.items.length ?? 0) === 0 ? (
            <p className="text-sm text-muted-foreground">No tienes IBAN verificados activos.</p>
          ) : (
            <ul className="divide-y">
              {ibansQuery.data?.items.map((iban) => (
                <li key={iban.id} className="flex items-center justify-between py-3 text-sm">
                  <div>
                    <p className="font-mono font-medium">
                      {iban.country_code}•• •••• •••• •••• {iban.last4}
                    </p>
                    {iban.label && <p className="text-xs text-muted-foreground">{iban.label}</p>}
                  </div>
                  <button
                    type="button"
                    onClick={() => retireIban.mutate(iban.id)}
                    className="rounded border px-2 py-1 text-xs"
                  >
                    Retirar
                  </button>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}

      {tab === "indicators" && (
        <section className="space-y-4 rounded-lg border p-5">
          <h2 className="text-lg font-medium">Indicadores sospechosos en tu red</h2>
          {(indicatorsQuery.data?.items.length ?? 0) === 0 ? (
            <p className="text-sm text-muted-foreground">
              No hay indicadores sospechosos activos en tu red directa.
            </p>
          ) : (
            <ul className="divide-y">
              {indicatorsQuery.data?.items.map((ind) => (
                <li key={ind.id} className="py-3 text-sm">
                  <p className="font-mono font-medium">
                    [{ind.kind}] {ind.value}
                  </p>
                  <p className="text-xs text-muted-foreground">
                    Estado: {ind.status} · peso: {ind.weight} · motivo: {ind.reason}
                  </p>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}
    </div>
  );
}
