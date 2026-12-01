/**
 * The app used to live at the root (/scans, /assets...) before the landing took
 * "/". Old bookmarks and shared links still point there, so they are sent to the
 * same page under /app instead of the not-found page.
 */
const LEGACY_APP_SECTIONS = [
  "assets",
  "scans",
  "vulnerabilities",
  "reports",
  "settings",
  "users",
  "forbidden",
] as const;

/** The /app address an old app path moved to, or null when it never was one. */
export function legacyAppHref(pathname: string, search: string): string | null {
  const section = pathname.split("/")[1] ?? "";
  if (!(LEGACY_APP_SECTIONS as readonly string[]).includes(section)) return null;
  return `/app${pathname}${search}`;
}
