import { describe, expect, it } from "vitest";
import { measureOverflow } from "./use-horizontal-overflow";

describe("measureOverflow", () => {
  it.each([
    ["no overflow when the content fits", 0, 390, { start: false, end: false }],
    ["hidden content at the end before scrolling", 0, 900, { start: false, end: true }],
    ["hidden content on both sides in the middle", 200, 900, { start: true, end: true }],
    [
      "hidden content only at the start once scrolled to the end",
      510,
      900,
      { start: true, end: false },
    ],
  ])("reports %s", (_case, scrollLeft, scrollWidth, expected) => {
    expect(measureOverflow({ scrollLeft, scrollWidth, clientWidth: 390 })).toEqual(expected);
  });
});
