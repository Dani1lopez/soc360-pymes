import { createFileRoute } from "@tanstack/react-router";
import { AssetsRoute } from "@/features/assets";

type AssetsSearch = { asset?: string };

export const Route = createFileRoute("/_authenticated/_reader/assets")({
  validateSearch: (search: Record<string, unknown>): AssetsSearch =>
    typeof search.asset === "string" && search.asset !== "" ? { asset: search.asset } : {},
  component: AssetsRoute,
});
