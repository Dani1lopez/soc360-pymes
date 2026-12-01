import { describe, expect, test } from "vitest";
import { inspectionFrameAt, RUN_MS, STATIC_FRAME } from "./inspection-timeline";

describe("inspectionFrameAt", () => {
  test.each([
    [500, "inventory"],
    [3_000, "scan"],
    [7_000, "findings"],
    [10_000, "report"],
  ] as const)("at %i ms the hero shows the %s station", (ms, station) => {
    expect(inspectionFrameAt(ms).station).toBe(station);
  });

  test("reveals findings in the order the scan plane crosses them", () => {
    expect(inspectionFrameAt(1_900).revealed).toEqual([]);
    const midSweep = inspectionFrameAt(4_000);
    expect(midSweep.revealed).toContain(1);
    expect(midSweep.revealed).not.toContain(2);
    expect(inspectionFrameAt(6_500).revealed).toEqual([1, 2, 3]);
  });

  test("stamps the sheet only in the report phase", () => {
    expect(inspectionFrameAt(8_900).stamped).toBe(false);
    expect(inspectionFrameAt(9_100).stamped).toBe(true);
  });

  test("plays once and then rests on the fully inspected sheet", () => {
    expect(inspectionFrameAt(RUN_MS - 1).finished).toBe(false);
    expect(inspectionFrameAt(RUN_MS)).toEqual(STATIC_FRAME);
    expect(inspectionFrameAt(RUN_MS * 3 + 500)).toEqual(STATIC_FRAME);
  });

  test("the static frame is a fully inspected sheet", () => {
    expect(STATIC_FRAME).toMatchObject({ revealed: [1, 2, 3], stamped: true, build: 1 });
  });
});
