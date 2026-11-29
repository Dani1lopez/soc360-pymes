import type { ScanResponse, ScanStatus, ScanType } from "@/api/schema";

export const SCAN_TYPES = [
  "discovery",
  "vulnerability",
  "web",
  "full",
] as const satisfies readonly ScanType[];

const TYPE_LABELS: Record<ScanType, string> = {
  discovery: "Descubrimiento",
  vulnerability: "Vulnerabilidades",
  web: "Aplicación web",
  full: "Completo",
};

const STATUS_LABELS: Record<ScanStatus, string> = {
  pending: "Pendiente",
  running: "En ejecución",
  completed: "Completado",
  failed: "Fallido",
  cancelled: "Cancelado",
};

/** Tono por estado con los tokens semánticos del tema. */
const STATUS_TONES: Record<ScanStatus, string> = {
  pending: "bg-muted text-muted-foreground",
  running: "bg-primary/10 text-primary",
  completed: "bg-sev-ok-tint text-sev-ok-foreground",
  failed: "bg-sev-critical-tint text-sev-critical-foreground",
  cancelled: "bg-secondary text-secondary-foreground",
};

function isScanType(value: string): value is ScanType {
  return Object.hasOwn(TYPE_LABELS, value);
}

function isScanStatus(value: string): value is ScanStatus {
  return Object.hasOwn(STATUS_LABELS, value);
}

/** Etiquetas tolerantes a valores fuera del enum: nunca rompen la tabla. */
export function scanTypeLabel(type: string): string {
  return isScanType(type) ? TYPE_LABELS[type] : type;
}

export function scanStatusLabel(status: string): string {
  return isScanStatus(status) ? STATUS_LABELS[status] : "Desconocido";
}

export function scanStatusTone(status: string): string {
  return isScanStatus(status) ? STATUS_TONES[status] : "bg-muted text-muted-foreground";
}

const GENERIC_FAILURE = "El escaneo falló por un motivo no identificado.";
const UNREADABLE_RESULT = "El escáner devolvió un resultado que no se pudo interpretar.";
const SCANNER_UNAVAILABLE = "El escáner no está disponible en el servidor. Contacta con soporte.";

/**
 * Bounded failure codes the backend stores in `scans.failure_reason`
 * (executor, target checks, Nmap runner and parser, worker recovery).
 */
const FAILURE_MESSAGES: Record<string, string> = {
  asset_missing: "El activo del escaneo ya no existe.",
  internal_error:
    "Error interno del escáner. Vuelve a intentarlo; si se repite, contacta con soporte.",
  target_invalid: "El valor del activo no es una dirección ni un nombre de host válido.",
  target_not_allowed: "El objetivo está fuera de los rangos que se permite escanear.",
  target_unsupported_type: "Este tipo de activo no se puede escanear.",
  target_too_large: "El rango del objetivo es demasiado grande para un solo escaneo.",
  target_resolution_timeout: "No se pudo resolver el nombre del activo a tiempo.",
  target_unresolvable: "No se pudo resolver el nombre del activo.",
  invalid_port: UNREADABLE_RESULT,
  forbidden_xml_construct: UNREADABLE_RESULT,
  malformed_xml: UNREADABLE_RESULT,
  unexpected_root: UNREADABLE_RESULT,
  missing_scaninfo: UNREADABLE_RESULT,
  incomplete_report: UNREADABLE_RESULT,
  scan_type_mismatch: UNREADABLE_RESULT,
  output_too_large: "El resultado del escaneo superó el tamaño máximo admitido.",
  nmap_not_found: SCANNER_UNAVAILABLE,
  nmap_supervisor_missing: SCANNER_UNAVAILABLE,
  nmap_not_permitted: SCANNER_UNAVAILABLE,
  nonzero_exit: "El escáner terminó con un error.",
  timeout: "El escaneo superó el tiempo máximo permitido.",
  worker_lost: "El proceso del escaneo se interrumpió antes de terminar.",
  // Not a code: the ownership gate persists this sentence verbatim
  // (app/modules/assets/ownership/gate.py, NOT_VERIFIED_REASON).
  "asset ownership is not verified":
    "La propiedad del activo no está verificada. Declárala en Activos y vuelve a lanzar el escaneo.",
};

/** Mensaje legible para el código de fallo; nunca enseña el código como texto principal. */
export function scanFailureMessage(code: string | null | undefined): string {
  if (code == null || !Object.hasOwn(FAILURE_MESSAGES, code)) return GENERIC_FAILURE;
  return FAILURE_MESSAGES[code] ?? GENERIC_FAILURE;
}

/** Resumen legible de la configuración, sin enseñar el JSON crudo en la tabla. */
export function scanConfigSummary(config: unknown): string {
  if (config === null || typeof config !== "object") return "—";
  const entries = Object.entries(config as Record<string, unknown>);
  if (entries.length === 0) return "—";
  return entries
    .map(([key, value]) => `${key}: ${Array.isArray(value) ? value.join(", ") : String(value)}`)
    .join(" · ");
}

/** Lista de textos separados por comas, sin vacíos ni duplicados. */
export function splitList(value: string): string[] {
  const items = value
    .split(",")
    .map((item) => item.trim())
    .filter((item) => item !== "");
  return [...new Set(items)];
}

export function joinList(values: unknown): string {
  return Array.isArray(values) ? values.join(", ") : "";
}

/** ¿Se puede ejecutar o cancelar ya? Mismo criterio que el backend. */
export function canRunScan(scan: Pick<ScanResponse, "status">): boolean {
  return scan.status === "pending";
}

export function canCancelScan(scan: Pick<ScanResponse, "status">): boolean {
  return scan.status === "pending" || scan.status === "running";
}
