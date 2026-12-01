import { createFileRoute, redirect } from "@tanstack/react-router";

// The authenticated app lives under /app. Until the public landing ships,
// the root sends visitors there.
export const Route = createFileRoute("/")({
  beforeLoad: () => {
    throw redirect({ to: "/app" });
  },
});
