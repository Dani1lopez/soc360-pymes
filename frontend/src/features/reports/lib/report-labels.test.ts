import { describe, expect, it } from "vitest";
import { reportTypeLabel } from "./report-labels";

describe("report labels", () => {
  it.each(["future", "constructor", "__proto__"])("survives unknown %s", (value) => {
    expect(reportTypeLabel(value)).toBe(value);
  });
});
