import { isRedirect } from "@tanstack/react-router";
import { expect, test } from "vitest";
import { sanitizeRedirect, requireRoles } from "./guards";
import { ADMIN_ROLES } from "./roles";
import { makeUser } from "@/test/fixtures/auth";

test.each([
  "//evil.com",
  "/\\evil.com",
  "/\t/evil.com",
  "/\n/evil.com",
  "/\\/evil.com",
  "/a/..//evil.com",
  "/a/../\\evil.com",
  "https://evil.com",
  "javascript:alert(1)",
  "",
  42,
  undefined,
  "/login?redirect=/x",
])("rejects unsafe redirect %s", (value) => {
  expect(sanitizeRedirect(value)).toBe("/app");
});
test("preserves a local target", () => {
  expect(sanitizeRedirect("/assets?x=1#top")).toBe("/assets?x=1#top");
});
test.each(["viewer", "analyst"] as const)(
  "redirects %s away from admin routes to /forbidden",
  (role) => {
    let thrown: unknown;
    try {
      requireRoles(makeUser({ role }), ADMIN_ROLES);
    } catch (error) {
      thrown = error;
    }
    expect(isRedirect(thrown)).toBe(true);
    if (!isRedirect(thrown)) return;
    expect(thrown.options.to).toBe("/app/forbidden");
  },
);
test("allows admin access", () => {
  expect(() => requireRoles(makeUser({ role: "admin" }), ADMIN_ROLES)).not.toThrow();
});
