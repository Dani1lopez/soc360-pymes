import { createFileRoute } from "@tanstack/react-router";
import { VerifyPage } from "@/features/verify";

type VerifySearch = {
  hash?: string;
};

export const Route = createFileRoute("/verificar")({
  validateSearch: (search: Record<string, unknown>): VerifySearch => ({
    hash: typeof search.hash === "string" && search.hash.trim() ? search.hash.trim() : undefined,
  }),
  component: function VerifyRoute() {
    const { hash } = Route.useSearch();
    return <VerifyPage initialHash={hash} />;
  },
});
