import { createFileRoute, notFound, redirect } from "@tanstack/react-router";
import { legacyAppHref } from "@/lib/legacy-path";

// Catch-all: old app paths move to /app, anything else is a real not-found.
export const Route = createFileRoute("/$")({
  beforeLoad: ({ location }) => {
    const href = legacyAppHref(location.pathname, location.searchStr);
    if (href) throw redirect({ href, replace: true });
    throw notFound();
  },
});
