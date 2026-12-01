/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** Login of the public read-only demo account; the demo button hides without it. */
  readonly VITE_PUBLIC_DEMO_EMAIL?: string;
  readonly VITE_PUBLIC_DEMO_PASSWORD?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
