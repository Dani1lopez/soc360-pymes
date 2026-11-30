import { queryOptions, useQuery } from "@tanstack/react-query";
import { fetchAsset, listAssets } from "../api/assets-api";

/** Resultados por búsqueda: pocos, porque la paleta solo enseña los mejores. */
export const ASSET_SEARCH_LIMIT = 5;

export function useAssetSearch(text: string, enabled: boolean) {
  return useQuery({
    // Bajo el prefijo "assets": cualquier invalidación de la feature lo refresca.
    queryKey: ["assets", "search", text] as const,
    queryFn: () => listAssets({ offset: 0, limit: ASSET_SEARCH_LIMIT, q: text }),
    enabled,
  });
}

export function assetQueryOptions(id: string) {
  return queryOptions({
    queryKey: ["assets", "detail", id] as const,
    queryFn: () => fetchAsset(id),
  });
}
