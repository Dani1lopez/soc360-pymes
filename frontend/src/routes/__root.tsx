import type { QueryClient } from "@tanstack/react-query";
import { createRootRouteWithContext, Outlet } from "@tanstack/react-router";
import { NotFoundPage } from "@/components/status-page";
import { SessionWatcher } from "@/features/auth";

export const Route = createRootRouteWithContext<{ queryClient: QueryClient }>()({
  component: () => (
    <>
      <SessionWatcher />
      <Outlet />
    </>
  ),
  notFoundComponent: NotFoundPage,
});
