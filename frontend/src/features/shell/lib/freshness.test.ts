import { expect, test } from "vitest";
import { freshnessLabel, latestUpdate } from "./freshness";

test("reports syncing while any query fetches", () => {
  expect(freshnessLabel({ fetching: true, updatedAt: 0 })).toBe("Sincronizando…");
  expect(freshnessLabel({ fetching: true, updatedAt: Date.now() })).toBe("Sincronizando…");
});

test("reports missing data before the first sync", () => {
  expect(freshnessLabel({ fetching: false, updatedAt: 0 })).toBe("Sin sincronizar");
});

test("reports the local time of the latest update", () => {
  const updatedAt = new Date(2026, 0, 1, 9, 5).getTime();
  expect(freshnessLabel({ fetching: false, updatedAt })).toBe("Actualizado 09:05");
});

test("picks the most recent update across queries", () => {
  expect(latestUpdate([])).toBe(0);
  expect(latestUpdate([{ state: { dataUpdatedAt: 5 } }, { state: { dataUpdatedAt: 9 } }])).toBe(9);
});
