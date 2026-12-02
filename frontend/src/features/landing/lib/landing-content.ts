/** Copy and example data for the public landing. Severity labels match the app. */

export type SeverityLevel = "critical" | "high" | "medium" | "low" | "info";

export const SEVERITY_LABELS: Record<SeverityLevel, string> = {
  critical: "Crítica",
  high: "Alta",
  medium: "Media",
  low: "Baja",
  info: "Informativa",
};

export type Station = { id: StationId; title: string; text: string };
export type StationId = "inventory" | "scan" | "findings" | "report";

export const STATIONS: readonly Station[] = [
  {
    id: "inventory",
    title: "Inventario",
    text: "Apunta tus equipos: ordenadores, router, impresoras, servidores.",
  },
  {
    id: "scan",
    title: "Escaneo",
    text: "Miramos qué puertas tiene abiertas cada equipo, como lo haría un atacante.",
  },
  {
    id: "findings",
    title: "Defectos",
    text: "Cada fallo sale clasificado por gravedad, para que sepas qué va primero.",
  },
  {
    id: "report",
    title: "Informe",
    text: "Un resumen claro de lo encontrado. Si activas el análisis con IA, te explica cada fallo y cómo arreglarlo.",
  },
];

/** Example findings shown on the inspection sheet. Synthetic and labelled as such. */
export type ExampleFinding = {
  id: number;
  severity: SeverityLevel;
  title: string;
  device: string;
  port: string;
  foundAt: string;
};

export const EXAMPLE_FINDINGS: readonly ExampleFinding[] = [
  {
    id: 1,
    severity: "critical",
    title: "La impresora de recepción acepta conexiones remotas sin cifrar",
    device: "impresora-recepcion",
    port: "puerto 23",
    foundAt: "09:12",
  },
  {
    id: 2,
    severity: "high",
    title: "El servidor de archivos usa una versión con fallos conocidos",
    device: "srv-archivos",
    port: "puerto 445",
    foundAt: "09:14",
  },
  {
    id: 3,
    severity: "medium",
    title: "El router muestra su modelo exacto a cualquiera",
    device: "router",
    port: "puerto 80",
    foundAt: "09:15",
  },
];

export const MODULES: readonly { name: string; text: string }[] = [
  { name: "Equipos", text: "Todo lo que tu empresa tiene conectado a la red, en una lista." },
  { name: "Escaneos", text: "Lanza revisiones y sigue en qué punto está cada una." },
  {
    name: "Vulnerabilidades",
    text: "Cada fallo con su gravedad y su estado: abierta, corregida, riesgo aceptado o falso positivo.",
  },
  { name: "Informes", text: "Resúmenes de lo encontrado para compartir con quien decide." },
  { name: "Panel", text: "El estado de tu seguridad de un vistazo." },
  {
    name: "Usuarios y permisos",
    text: "Quién entra y qué puede hacer: lector, analista o administrador.",
  },
  {
    name: "Evidencias firmadas",
    text: "Pruebas fechadas y encadenadas con Ed25519, verificables en todo momento.",
  },
  {
    name: "SOC de cadena",
    text: "Compartición con consentimiento, acuerdos SLA, dominios clon e indicadores de fraude.",
  },
  {
    name: "Consola IT y cuestionarios",
    text: "Gestión multicliente delegada y copiloto de cuestionarios citado en evidencias.",
  },
];

export const TRUST_POINTS: readonly string[] = [
  "Los datos de tu empresa no se mezclan con los de nadie: lo impide la propia base de datos.",
  "Si algo falla, el sistema se cierra en vez de quedarse abierto.",
  "Cada persona ve solo lo que su puesto le permite.",
  "SOC de cadena frente a fraude por suplantación y BEC (según balances de INCIBE 017, la suplantación corporativa concentra en torno al 20 % de las consultas de empresas).",
  "Solo evidencias fechadas y verificables, nunca puntuaciones únicas.",
];

export const INCIBE_SOURCE_URL = "https://www.incibe.es/linea-de-ayuda-en-ciberseguridad";

export const PLANS: readonly { name: string; assets: number }[] = [
  { name: "Free", assets: 10 },
  { name: "Starter", assets: 25 },
  { name: "Pro", assets: 100 },
  { name: "Enterprise", assets: 500 },
];

export const SOURCE_URL = "https://github.com/Dani1lopez/soc360-pymes";
