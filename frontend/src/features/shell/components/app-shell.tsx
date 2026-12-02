import { useState } from "react";
import { LogOut, Menu } from "lucide-react";
import { ThemeToggle } from "@/components/theme-toggle";
import { Link, Outlet } from "@tanstack/react-router";
import { roleLabel, useCurrentUser, useSignOut } from "@/features/auth";
import { NotificationsBell } from "@/features/notifications";
import { ClientSelector } from "@/features/provider-console";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { navigationFor } from "../lib/navigation";
import { BrandMark } from "./brand-mark";
import { CommandPalette } from "./command-palette";
import { DataFreshness } from "./data-freshness";
import { TenantSwitcher } from "./tenant-switcher";

export function AppShell() {
  const { data: user } = useCurrentUser();
  const signOut = useSignOut();
  const [menuOpen, setMenuOpen] = useState(false);
  return (
    <div className="min-h-screen bg-background text-foreground md:grid md:grid-cols-[15rem_minmax(0,1fr)]">
      {menuOpen && (
        <div
          aria-hidden="true"
          className="fixed inset-0 z-20 bg-background/70 backdrop-blur-sm md:hidden"
          onClick={() => setMenuOpen(false)}
        />
      )}
      <aside
        className={cn(
          menuOpen ? "flex" : "hidden",
          "fixed inset-y-0 left-0 z-30 w-64 flex-col border-r border-border bg-card shadow-xl md:sticky md:top-0 md:z-auto md:flex md:h-screen md:w-auto md:shadow-none",
        )}
      >
        <div className="flex h-14 shrink-0 items-center border-b border-border px-5">
          <BrandMark />
        </div>
        <nav
          id="primary-navigation"
          aria-label="Navegación principal"
          className="flex flex-1 flex-col gap-0.5 p-3"
        >
          <span className="px-3 pt-2 pb-2 font-mono text-[0.65rem] uppercase tracking-[0.18em] text-muted-foreground">
            Operaciones
          </span>
          {user &&
            navigationFor(user).map((item) => (
              <Link
                key={item.to}
                to={item.to}
                activeOptions={{ exact: true }}
                className="relative flex items-center gap-3 rounded-md px-3 py-2 text-sm text-muted-foreground transition-colors hover:bg-accent/70 hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring/60 focus-visible:outline-none"
                activeProps={{
                  "aria-current": "page",
                  className:
                    "bg-accent font-medium !text-accent-foreground before:absolute before:inset-y-1.5 before:left-0 before:w-0.5 before:rounded-full before:bg-primary",
                }}
                onClick={() => setMenuOpen(false)}
              >
                <item.icon aria-hidden="true" className="size-4 shrink-0" />
                {item.label}
              </Link>
            ))}
        </nav>
        {user && (
          <div className="border-t border-border px-5 py-4">
            <span className="block truncate text-sm font-medium">{user.full_name}</span>
            <span className="mt-0.5 block font-mono text-[0.7rem] uppercase tracking-wider text-muted-foreground">
              {roleLabel(user.role)}
            </span>
          </div>
        )}
      </aside>
      <div className="flex min-w-0 flex-col md:row-start-1 md:col-start-2">
        <header className="sticky top-0 z-10 flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-border bg-background/90 px-4 py-2 backdrop-blur md:h-14 md:flex-nowrap md:px-6 md:py-0">
          <BrandMark className="md:hidden" />
          <div className="order-last flex w-full items-center gap-4 md:order-none md:w-auto">
            <TenantSwitcher />
            <ClientSelector />
            <DataFreshness />
          </div>
          <div className="ml-auto flex items-center gap-1 sm:gap-2">
            <CommandPalette />
            <NotificationsBell />
            <Button
              variant="outline"
              size="sm"
              className="md:hidden"
              aria-expanded={menuOpen}
              aria-controls="primary-navigation"
              onClick={() => setMenuOpen(!menuOpen)}
            >
              <Menu aria-hidden="true" />
              Menú
            </Button>
            <ThemeToggle />
            <Button
              variant="ghost"
              size="sm"
              disabled={signOut.isPending}
              onClick={() => signOut.mutate()}
            >
              <LogOut aria-hidden="true" />
              <span className="sr-only sm:not-sr-only">Cerrar sesión</span>
            </Button>
          </div>
        </header>
        <main className="min-w-0 flex-1 p-6">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
