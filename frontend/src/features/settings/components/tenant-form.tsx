import { useState, type FormEvent } from "react";
import { LockKeyhole, CheckCircle2 } from "lucide-react";
import type { TenantResponse, TenantUpdateInput } from "@/api/schema";
import { FormField } from "@/components/form-field";
import { SEVERITY_LABELS } from "@/components/severity-badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { errorMessage, fieldError } from "@/lib/errors";
import { formatDateTime } from "@/lib/format";
import {
  formFromTenant,
  PLAN_LABELS,
  PLANS,
  toTenantUpdateInput,
  validateTenantForm,
  type TenantFormErrors,
  type TenantFormState,
} from "../lib/tenant-form";
import { describeCron } from "../lib/cron";
import { SectionCard } from "@/components/section-card";

type Props = {
  tenant: TenantResponse;
  canEdit: boolean;
  isPending: boolean;
  error: unknown;
  saved: boolean;
  onSave: (input: TenantUpdateInput) => void;
};

export function TenantForm({ tenant, canEdit, isPending, error, saved, onSave }: Props) {
  const [draft, setDraft] = useState<TenantFormState | null>(null);
  const [errors, setErrors] = useState<TenantFormErrors>({});
  const state = draft ?? formFromTenant(tenant);
  function update<K extends keyof TenantFormState>(field: K, value: TenantFormState[K]) {
    setDraft({ ...state, [field]: value });
  }
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!canEdit || isPending) return;
    const validation = validateTenantForm(state);
    setErrors(validation);
    if (Object.keys(validation).length) return;
    onSave(toTenantUpdateInput(state, tenant));
  }
  const textFields = [
    ["name", "Nombre", "text"],
    ["max_assets", "Máximo de activos", "number"],
    ["timezone", "Zona horaria", "text"],
    ["scan_schedule", "Programación de escaneos", "text"],
    ["notification_email", "Correo de notificaciones", "email"],
    ["daily_max", "Límite diario", "number"],
    ["concurrent_max", "Límite concurrente", "number"],
  ] as const;
  function fieldProps(field: keyof TenantFormState, serverField = field as string) {
    const message = errors[field] ?? fieldError(error, serverField);
    const id = `tenant-${field}`;
    return {
      id,
      message,
      "aria-invalid": message !== undefined ? true : undefined,
      "aria-describedby": message !== undefined ? `${id}-error` : undefined,
    };
  }
  const plan = fieldProps("plan");
  const schedule = describeCron(state.scan_schedule);
  const scheduleHint =
    schedule === null
      ? "Formato cron: minuto, hora, día del mes, mes y día de la semana."
      : `${schedule} (${state.timezone.trim() || "zona horaria de la organización"})`;
  const severity = fieldProps("severity_threshold", "settings.severity_threshold");
  return (
    <SectionCard
      titleId="settings-organization"
      title="Configuración de la organización"
      description={`Actualizada: ${formatDateTime(tenant.updated_at)}`}
    >
      {!canEdit && (
        <p className="flex items-center gap-2 text-sm text-muted-foreground">
          <LockKeyhole aria-hidden="true" className="size-4" />
          Solo un superadministrador puede modificar la configuración de la organización
        </p>
      )}
      <form noValidate onSubmit={submit} className="grid gap-4 sm:grid-cols-2">
        {textFields.map(([field, label, type]) => {
          const serverField =
            field === "daily_max" || field === "concurrent_max"
              ? `settings.scan_limits.${field}`
              : ["timezone", "scan_schedule", "notification_email"].includes(field)
                ? `settings.${field}`
                : field;
          const props = fieldProps(field, serverField);
          return (
            <FormField
              key={field}
              id={props.id}
              label={label}
              error={props.message}
              hint={field === "scan_schedule" ? scheduleHint : undefined}
            >
              <Input
                id={props.id}
                type={type}
                min={type === "number" ? 1 : undefined}
                className={field === "scan_schedule" ? "font-mono" : undefined}
                readOnly={!canEdit}
                disabled={isPending}
                value={state[field]}
                onChange={(event) => update(field, event.target.value)}
                aria-invalid={props["aria-invalid"]}
                aria-describedby={props["aria-describedby"]}
              />
            </FormField>
          );
        })}
        <FormField id={plan.id} label="Plan" error={plan.message}>
          <Select
            id={plan.id}
            disabled={!canEdit || isPending}
            value={state.plan}
            onChange={(event) => update("plan", event.target.value)}
            aria-invalid={plan["aria-invalid"]}
            aria-describedby={plan["aria-describedby"]}
          >
            {!PLANS.some((item) => item === state.plan) && (
              <option value={state.plan}>{state.plan}</option>
            )}
            {PLANS.map((item) => (
              <option key={item} value={item}>
                {PLAN_LABELS[item]}
              </option>
            ))}
          </Select>
        </FormField>
        <FormField id={severity.id} label="Umbral de severidad" error={severity.message}>
          <Select
            id={severity.id}
            disabled={!canEdit || isPending}
            value={state.severity_threshold}
            onChange={(event) =>
              update(
                "severity_threshold",
                event.target.value as TenantFormState["severity_threshold"],
              )
            }
            aria-invalid={severity["aria-invalid"]}
            aria-describedby={severity["aria-describedby"]}
          >
            {(["critical", "high", "medium", "low"] as const).map((item) => (
              <option key={item} value={item}>
                {SEVERITY_LABELS[item]}
              </option>
            ))}
          </Select>
        </FormField>
        <div className="flex items-center gap-2.5 sm:col-span-2">
          <input
            id="tenant-is_active"
            type="checkbox"
            className="size-4 cursor-pointer rounded border-border accent-primary disabled:cursor-not-allowed"
            checked={state.is_active}
            disabled={!canEdit || isPending}
            onChange={(event) => update("is_active", event.target.checked)}
          />
          <label htmlFor="tenant-is_active" className="text-sm font-medium">
            Organización activa
          </label>
        </div>
        <div className="space-y-3 sm:col-span-2">
          {error !== null && error !== undefined && (
            <p role="alert" className="text-sm text-destructive">
              {errorMessage(error)}
            </p>
          )}
          {saved && (
            <p role="status" className="flex items-center gap-2 text-sm">
              <CheckCircle2 aria-hidden="true" className="size-4" />
              Configuración guardada.
            </p>
          )}
          {canEdit && (
            <Button type="submit" disabled={isPending}>
              {isPending ? "Guardando…" : "Guardar configuración"}
            </Button>
          )}
        </div>
      </form>
    </SectionCard>
  );
}
