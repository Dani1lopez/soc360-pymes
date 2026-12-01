import { describe, expect, test } from "vitest";
import { legacyAppHref } from "./legacy-path";

describe("legacyAppHref", () => {
  test.each([
    ["/assets", "", "/app/assets"],
    ["/scans/s1", "?tab=raw", "/app/scans/s1?tab=raw"],
    ["/vulnerabilities", "?status=open", "/app/vulnerabilities?status=open"],
    ["/reports", "", "/app/reports"],
    ["/settings", "", "/app/settings"],
    ["/users", "", "/app/users"],
    ["/forbidden", "", "/app/forbidden"],
  ])("moves %s%s under /app", (pathname, search, expected) => {
    expect(legacyAppHref(pathname, search)).toBe(expected);
  });

  test.each(["/", "/login", "/scansx", "/app/scans", "/esto-no-existe"])(
    "returns null for %s, which never was an app page",
    (pathname) => {
      expect(legacyAppHref(pathname, "")).toBeNull();
    },
  );
});
