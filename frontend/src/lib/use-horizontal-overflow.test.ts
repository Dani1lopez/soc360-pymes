import { describe, expect, it } from "vitest";
import { measureOverflow } from "./use-horizontal-overflow";

describe("measureOverflow", () => {
  it("reports no overflow when the content fits", () => {
    expect(measureOverflow({ scrollLeft: 0, scrollWidth: 390, clientWidth: 390 })).toEqual({
      start: false,
      end: false,
    });
  });

  it("reports hidden content at the end before scrolling", () => {
    expect(measureOverflow({ scrollLeft: 0, scrollWidth: 900, clientWidth: 390 })).toEqual({
      start: false,
      end: true,
    });
  });

  it("reports hidden content on both sides in the middle", () => {
    expect(measureOverflow({ scrollLeft: 200, scrollWidth: 900, clientWidth: 390 })).toEqual({
      start: true,
      end: true,
    });
  });

  it("reports hidden content only at the start once scrolled to the end", () => {
    expect(measureOverflow({ scrollLeft: 510, scrollWidth: 900, clientWidth: 390 })).toEqual({
      start: true,
      end: false,
    });
  });
});
