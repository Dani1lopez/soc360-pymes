import {
  AlertTriangle,
  Bell,
  Building2,
  FileText,
  LayoutDashboard,
  Mail,
  Radar,
  Server,
  Settings,
  ShieldAlert,
  ShieldCheck,
  Users,
  type LucideIcon,
} from "lucide-react";
import type { Role, UserResponse } from "@/api/schema";
import { ADMIN_ROLES, READ_ROLES, hasAnyRole } from "@/features/auth";

type NavigationItem = {
  label: string;
  to:
    | "/app"
    | "/app/assets"
    | "/app/email"
    | "/app/perfil"
    | "/app/proveedores"
    | "/app/consola-proveedor"
    | "/app/cuestionarios"
    | "/app/notificaciones"
    | "/app/incidentes"
    | "/app/scans"
    | "/app/vulnerabilities"
    | "/app/reports"
    | "/app/users"
    | "/app/settings";
  allowed: readonly Role[];
  icon: LucideIcon;
  /** Sinónimos para la paleta de comandos. */
  keywords: readonly string[];
};
export const NAV_ITEMS: readonly NavigationItem[] = [
  {
    label: "Panel",
    to: "/app",
    allowed: READ_ROLES,
    icon: LayoutDashboard,
    keywords: ["inicio", "dashboard", "postura"],
  },
  {
    label: "Activos",
    to: "/app/assets",
    allowed: READ_ROLES,
    icon: Server,
    keywords: ["inventario", "dominios", "ip"],
  },
  {
    label: "Correo",
    to: "/app/email",
    allowed: READ_ROLES,
    icon: Mail,
    keywords: ["spf", "dkim", "dmarc", "suplantacion"],
  },
  {
    label: "Perfil de confianza",
    to: "/app/perfil",
    allowed: READ_ROLES,
    icon: ShieldCheck,
    keywords: ["compartir", "evidencias", "confianza", "invitaciones"],
  },
  {
    label: "Proveedores",
    to: "/app/proveedores",
    allowed: READ_ROLES,
    icon: Building2,
    keywords: ["terceros", "cadena", "proveedores", "suministro"],
  },
  {
    label: "Consola IT",
    to: "/app/consola-proveedor",
    allowed: READ_ROLES,
    icon: ShieldAlert,
    keywords: ["msp", "proveedor", "delegacion", "clientes", "consola"],
  },
  {
    label: "Cuestionarios",
    to: "/app/cuestionarios",
    allowed: READ_ROLES,
    icon: FileText,
    keywords: ["cuestionarios", "controles", "nis2", "ens", "iso27001"],
  },
  {
    label: "Notificaciones",
    to: "/app/notificaciones",
    allowed: READ_ROLES,
    icon: Bell,
    keywords: ["avisos", "alertas", "kev", "campana"],
  },
  {
    label: "Incidentes",
    to: "/app/incidentes",
    allowed: READ_ROLES,
    icon: AlertTriangle,
    keywords: ["brecha", "rgpd", "nis2", "plazos", "anci"],
  },
  {
    label: "Escaneos",
    to: "/app/scans",
    allowed: READ_ROLES,
    icon: Radar,
    keywords: ["nmap", "scan"],
  },
  {
    label: "Vulnerabilidades",
    to: "/app/vulnerabilities",
    allowed: READ_ROLES,
    icon: ShieldAlert,
    keywords: ["hallazgos", "cve", "triage"],
  },
  { label: "Informes", to: "/app/reports", allowed: READ_ROLES, icon: FileText, keywords: ["pdf"] },
  { label: "Usuarios", to: "/app/users", allowed: ADMIN_ROLES, icon: Users, keywords: ["equipo"] },
  {
    label: "Configuración",
    to: "/app/settings",
    allowed: READ_ROLES,
    icon: Settings,
    keywords: ["ajustes", "contraseña", "perfil"],
  },
];

export function navigationFor(user: Pick<UserResponse, "role">) {
  return NAV_ITEMS.filter((item) => hasAnyRole(user, item.allowed));
}
