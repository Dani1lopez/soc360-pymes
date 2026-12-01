import type { LoginRequest } from "@/api/schema";

type DemoEnv = Pick<ImportMetaEnv, "VITE_PUBLIC_DEMO_EMAIL" | "VITE_PUBLIC_DEMO_PASSWORD">;

/**
 * Login of the public read-only demo account, injected at build time.
 *
 * It ends up in the bundle on purpose: the account is a documented viewer of a
 * demo company that cannot change anything. Without both values the login page
 * shows no demo button.
 */
export function getDemoCredentials(env?: DemoEnv): LoginRequest | null {
  // Read here, not as a default parameter: Vitest rewrites import.meta.env as
  // text, and a formatter line break inside it left the stubbed values unseen.
  const source = env ?? import.meta.env;
  const email = source.VITE_PUBLIC_DEMO_EMAIL?.trim();
  const secret = source.VITE_PUBLIC_DEMO_PASSWORD;
  if (!email || !secret) return null;
  return { email, password: secret };
}
