/** Copy and example data for the public landing. Severity labels match the app. */

export type SeverityLevel = "critical" | "high" | "medium" | "low" | "info";

export const SEVERITY_LABELS: Record<SeverityLevel, string> = {
  critical: "Crítica",
  high: "Alta",
  medium: "Media",
  low: "Baja",
  info: "Informativa",
};

export type Station = { id: StationId; title: string };
/** Ids drive the hero timeline (inspection-timeline.ts); titles name the product layers. */
export type StationId = "inventory" | "scan" | "findings" | "report";

export const STATIONS: readonly Station[] = [
  { id: "inventory", title: "Verificar" },
  { id: "scan", title: "Demostrar" },
  { id: "findings", title: "Compartir" },
  { id: "report", title: "Defender" },
];

/** What a company does, step by step, in "Cómo funciona". */
export const STEPS: readonly { title: string; text: string }[] = [
  {
    title: "Demuestras que es tuyo",
    text: "Verificas tus dominios y equipos antes de revisar nada.",
  },
  {
    title: "Revisamos",
    text: "Equipos y correo, con los fallos ordenados por riesgo real.",
  },
  {
    title: "Queda sellado",
    text: "Cada revisión se guarda como una prueba fechada que no se puede falsificar.",
  },
  {
    title: "Lo compartes si quieres",
    text: "Con clientes, aseguradoras o proveedores, y la red te avisa si alguien de tu cadena sufre un intento de fraude.",
  },
];

/** Example findings shown on the inspection sheet. Synthetic and labelled as such. */
export type ExampleFinding = {
  id: number;
  severity: SeverityLevel;
  title: string;
  /** Where it was found: a device, an invoice, a mail domain. */
  source: string;
  detail: string;
  foundAt: string;
};

export const EXAMPLE_FINDINGS: readonly ExampleFinding[] = [
  {
    id: 1,
    severity: "critical",
    title: "Una factura de tu gestoría trae un IBAN distinto del habitual",
    source: "factura",
    detail: "gestoria-norte",
    foundAt: "09:12",
  },
  {
    id: 2,
    severity: "high",
    title: "El servidor de archivos tiene un fallo que ya se está explotando",
    source: "srv-archivos",
    detail: "puerto 445",
    foundAt: "09:14",
  },
  {
    id: 3,
    severity: "medium",
    title: "Cualquiera puede mandar correos en nombre de tu empresa",
    source: "correo",
    detail: "sin DMARC",
    foundAt: "09:15",
  },
];

export const MODULES: readonly { name: string; text: string }[] = [
  {
    name: "Verificar",
    text: "Compruebas que tus dominios y equipos son tuyos, ves qué fallos se están explotando de verdad y si tu correo puede suplantarse.",
  },
  {
    name: "Demostrar",
    text: "Pruebas fechadas, firmadas y encadenadas que cualquiera puede verificar, y ayuda para rellenar cuestionarios de seguridad.",
  },
  {
    name: "Compartir",
    text: "Enseñas tu estado a clientes y proveedores solo si das permiso, con avisos en cadena y acuerdos de corrección con plazos.",
  },
  {
    name: "Defender (SOC de cadena)",
    text: "Detecta dominios clon, IBAN que no cuadran y avisos de fraude compartidos entre empresas.",
  },
  {
    name: "Consola IT",
    text: "Tu proveedor de IT gestiona varias empresas con permisos delegados.",
  },
  {
    name: "Base",
    text: "Cada empresa aislada en la base de datos, permisos por puesto y registro de todo lo que se hace.",
  },
];

export const TRUST_POINTS: readonly string[] = [
  "Los datos de tu empresa no se mezclan con los de nadie: lo impide la propia base de datos.",
  "Si algo falla, el sistema se cierra en vez de quedarse abierto.",
  "Cada persona ve solo lo que su puesto le permite.",
  "Nada se comparte sin tu permiso. No hay rankings.",
  "Cualquiera puede comprobar una prueba sin tener cuenta.",
  "Solo evidencias fechadas y verificables, nunca notas ni puntuaciones.",
];

/** Verified in the official press note (MTDFP, 2026-08-10), first half of 2026. */
export const INCIBE_FACT =
  "Según INCIBE, el 30,6 % de las consultas de empresas al 017 en el primer semestre de 2026 fueron estafas en las que alguien se hace pasar por una entidad o persona de confianza.";

export const INCIBE_SOURCE_URL =
  "https://digital.gob.es/content/dam/portal-mtdfp/comunicacion/comunicacion_ministro/2026/08/2026-08-10/260810_NdP_BalanceConsultas017.pdf";

export const PLANS: readonly { name: string; assets: number }[] = [
  { name: "Free", assets: 10 },
  { name: "Starter", assets: 25 },
  { name: "Pro", assets: 100 },
  { name: "Enterprise", assets: 500 },
];

export const SOURCE_URL = "https://github.com/Dani1lopez/soc360-pymes";
