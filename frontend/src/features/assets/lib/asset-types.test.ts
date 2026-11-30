import { describe, expect, it } from "vitest";
import { assetTypeLabel, describeAssetError } from "./asset-types";

describe("assetTypeLabel", () => {
  it("falls back to the raw value for an unexpected type", () => {
    expect(assetTypeLabel("mainframe")).toBe("mainframe");
  });
});

describe("describeAssetError", () => {
  it("translates the backend contract messages", () => {
    expect(describeAssetError("value must be a valid FQDN")).toBe(
      "Introduce un dominio válido, por ejemplo acme-corp.example.",
    );
  });

  it("keeps an unknown message untouched", () => {
    expect(describeAssetError("boom")).toBe("boom");
  });
});
