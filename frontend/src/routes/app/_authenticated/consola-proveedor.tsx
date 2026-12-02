import { createFileRoute } from "@tanstack/react-router";
import { ProviderConsolePage } from "@/features/provider-console";

export const Route = createFileRoute("/app/_authenticated/consola-proveedor")({
  component: ProviderConsolePage,
});
