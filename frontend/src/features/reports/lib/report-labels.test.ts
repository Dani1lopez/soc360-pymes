import { describe, expect, it } from "vitest";
import { reportTypeLabel } from "./report-labels";

describe("report labels", () => {
  it.each([
    ["vulnerability", "Vulnerabilidades"],
    ["executive", "Ejecutivo"],
    ["technical", "Técnico"],
    ["compliance", "Cumplimiento"],
  ])("labels type %s", (value, label) => expect(reportTypeLabel(value)).toBe(label));

  it.each(["future", "constructor", "__proto__"])("survives unknown %s", (value) => {
    expect(reportTypeLabel(value)).toBe(value);
  });
});
