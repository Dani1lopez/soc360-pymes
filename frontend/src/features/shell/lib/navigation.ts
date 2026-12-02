import {
  FileText,
  LayoutDashboard,
  Mail,
  Radar,
  Server,
  Settings,
  ShieldAlert,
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
