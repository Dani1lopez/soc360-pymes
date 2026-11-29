type QueryLike = { state: { dataUpdatedAt: number } };

const TIME = new Intl.DateTimeFormat("es-ES", { hour: "2-digit", minute: "2-digit" });

export function latestUpdate(queries: readonly QueryLike[]): number {
  return queries.reduce((latest, query) => Math.max(latest, query.state.dataUpdatedAt), 0);
}

export function freshnessLabel({ fetching, updatedAt }: { fetching: boolean; updatedAt: number }) {
  if (fetching) return "Sincronizando…";
  if (updatedAt === 0) return "Sin sincronizar";
  return `Actualizado ${TIME.format(updatedAt)}`;
}
