import { describe, expect, it } from "vitest";
import { makeDashboardSummary } from "@/test/fixtures/dashboard";
import { postureOf, severityShares } from "./posture";

const NONE = { critical: 0, high: 0, medium: 0, low: 0, info: 0 };

describe("postureOf", () => {
  it("flags open critical findings first", () => {
    expect(postureOf(makeDashboardSummary())).toEqual({
      level: "critical",
      title: "Riesgo crítico",
      detail: "2 hallazgos críticos abiertos requieren acción inmediata.",
    });
  });

  it("asks for attention on open high findings", () => {
    const summary = makeDashboardSummary({ open_by_severity: { ...NONE, high: 1 } });
    expect(postureOf(summary)).toMatchObject({
      level: "attention",
      title: "Requiere atención",
      detail: "1 hallazgo de severidad alta abierto.",
    });
  });

  it("asks for attention when 24 h coverage is below 80 %", () => {
    const summary = makeDashboardSummary({ open_by_severity: { ...NONE, medium: 2 } });
    expect(postureOf(summary)).toMatchObject({
      level: "attention",
      detail: "Solo el 40 % de los activos se ha escaneado en las últimas 24 h.",
    });
  });

  it("reports a stable posture without critical, high or coverage gaps", () => {
    const summary = makeDashboardSummary({
      open_by_severity: { ...NONE, low: 1 },
      coverage_24h: { covered: 5, total: 5, ratio: 1, since: "2026-10-09T15:00:00Z" },
    });
    expect(postureOf(summary)).toMatchObject({ level: "stable", title: "Postura estable" });
  });

  it("does not judge a tenant without data", () => {
    const summary = makeDashboardSummary({
      assets_monitored: 0,
      open_by_severity: NONE,
      coverage_24h: { covered: 0, total: 0, ratio: null, since: "2026-10-09T15:00:00Z" },
      scan_success_30d: { completed: 0, failed: 0, ratio: null, since: "2026-09-10T15:00:00Z" },
      trend_30d: [],
    });
    expect(postureOf(summary)).toMatchObject({ level: "empty", title: "Sin datos todavía" });
  });
});

describe("severityShares", () => {
  it("returns the percentage of each non-empty severity, most severe first", () => {
    expect(severityShares({ critical: 1, high: 0, medium: 3, low: 0, info: 0 })).toEqual([
      { severity: "critical", label: "Crítica", count: 1, percent: 25 },
      { severity: "medium", label: "Media", count: 3, percent: 75 },
    ]);
  });

  it("is empty when nothing is open", () => {
    expect(severityShares(NONE)).toEqual([]);
  });
});
