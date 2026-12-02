import { Link } from "@tanstack/react-router";
import { Bell } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useUnreadNotificationsCount } from "../hooks/use-notifications";

export function NotificationsBell() {
  const { data } = useUnreadNotificationsCount();
  const count = data?.unread_count ?? 0;

  return (
    <Button asChild variant="ghost" size="sm" className="relative">
      <Link
        to="/app/notificaciones"
        aria-label={count > 0 ? `Notificaciones (${count} sin leer)` : "Notificaciones"}
      >
        <Bell className="size-4" aria-hidden="true" />
        <span className="sr-only sm:not-sr-only">Notificaciones</span>
        {count > 0 && (
          <span
            data-testid="notifications-badge"
            className="ml-1 inline-flex min-w-5 items-center justify-center rounded-full bg-destructive px-1.5 py-0.5 text-[0.7rem] font-semibold leading-none text-destructive-foreground"
          >
            {count > 99 ? "99+" : count}
          </span>
        )}
      </Link>
    </Button>
  );
}
