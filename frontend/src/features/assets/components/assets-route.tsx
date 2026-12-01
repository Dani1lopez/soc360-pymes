import { useCallback } from "react";
import { useNavigate, useSearch } from "@tanstack/react-router";
import { AssetsPage } from "./assets-page";

/**
 * Adaptador de la ruta de activos: `?asset=<id>` (desde la búsqueda global) abre
 * el panel de ese activo; al cerrarlo se limpia la URL.
 */
export function AssetsRoute() {
  const { asset } = useSearch({ from: "/app/_authenticated/_reader/assets" });
  const navigate = useNavigate();
  const clearFocus = useCallback(() => {
    void navigate({ to: "/app/assets", search: {}, replace: true });
  }, [navigate]);
  return <AssetsPage focusAssetId={asset} onFocusClosed={clearFocus} />;
}
