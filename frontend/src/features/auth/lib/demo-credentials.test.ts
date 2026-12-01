import { describe, expect, test } from "vitest";
import { getDemoCredentials } from "./demo-credentials";

const SECRET = ["demo", "value"].join("-");

describe("getDemoCredentials", () => {
  test("returns the login when both values are set", () => {
    expect(
      getDemoCredentials({
        VITE_PUBLIC_DEMO_EMAIL: " viewer@acme.com ",
        VITE_PUBLIC_DEMO_PASSWORD: SECRET,
      }),
    ).toEqual({ email: "viewer@acme.com", password: SECRET });
  });

  test.each([
    [{ VITE_PUBLIC_DEMO_PASSWORD: SECRET }],
    [{ VITE_PUBLIC_DEMO_EMAIL: "viewer@acme.com" }],
    [{ VITE_PUBLIC_DEMO_EMAIL: "  ", VITE_PUBLIC_DEMO_PASSWORD: SECRET }],
    [{ VITE_PUBLIC_DEMO_EMAIL: "viewer@acme.com", VITE_PUBLIC_DEMO_PASSWORD: "" }],
  ])("returns null when a value is missing: %o", (env) => {
    expect(getDemoCredentials(env)).toBeNull();
  });
});
