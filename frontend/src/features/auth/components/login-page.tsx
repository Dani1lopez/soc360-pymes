import { useState, type FormEvent } from "react";
import { ShieldCheck } from "lucide-react";
import { useNavigate, useSearch } from "@tanstack/react-router";
import { isApiError } from "@/api/errors";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useCountdown } from "@/lib/use-countdown";
import { sanitizeRedirect } from "../lib/guards";
import { useDemoLogin } from "../hooks/use-demo-login";
import { useDemoStatus } from "../hooks/use-demo-status";
import { useLogin } from "../hooks/use-login";
import type { LoginRequest } from "@/api/schema";

export function LoginPage() {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const mutation = useLogin();
  const demoMutation = useDemoLogin();
  const demoStatus = useDemoStatus();
  const countdown = useCountdown();
  const search = useSearch({ from: "/login" });
  const navigate = useNavigate();
  const isDemoEnabled = demoStatus.data?.enabled === true;
  const isPending = mutation.isPending || demoMutation.isPending;
  const error = mutation.error ?? demoMutation.error;
  const fields = isApiError(error) && error.kind === "validation" ? error.fieldErrors : [];
  const emailError = fields
    .filter((field) => field.field === "email")
    .map((field) => field.message)
    .join(" ");
  const passwordError = fields
    .filter((field) => field.field === "password")
    .map((field) => field.message)
    .join(" ");
  let message = error ? "No se pudo iniciar sesión." : null;
  if (isApiError(error)) {
    message = error.kind === "validation" ? "Revisa los campos del formulario." : error.message;
    if (error.kind === "rate_limited" && error.retryAfterSeconds !== null) {
      // Mientras corre la cuenta atrás se enseña el tiempo que queda de verdad.
      const remaining = countdown.remaining > 0 ? countdown.remaining : error.retryAfterSeconds;
      message = `Demasiados intentos. Vuelve a intentarlo en ${remaining} s.`;
    }
  }
  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    signIn({ email, password });
  }
  function handleSignInError(cause: unknown) {
    // El 429 trae cuántos segundos hay que esperar: el botón se bloquea
    // hasta que pasen, en lugar de fallar otra vez contra el rate limit.
    if (isApiError(cause) && cause.kind === "rate_limited" && cause.retryAfterSeconds !== null) {
      countdown.start(cause.retryAfterSeconds);
    }
  }
  function handleSignInSuccess() {
    void navigate({ href: sanitizeRedirect(search.redirect) });
  }
  function signIn(credentials: LoginRequest) {
    if (isPending) return;
    demoMutation.reset();
    mutation.mutate(credentials, {
      onError: handleSignInError,
      onSuccess: handleSignInSuccess,
    });
  }
  function signInDemo() {
    if (isPending) return;
    mutation.reset();
    demoMutation.mutate(undefined, {
      onError: handleSignInError,
      onSuccess: handleSignInSuccess,
    });
  }
  return (
    <main className="grid min-h-screen bg-background text-foreground lg:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)]">
      <aside className="relative hidden flex-col justify-between overflow-hidden border-r border-border bg-card p-10 lg:flex">
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-0 bg-[linear-gradient(to_right,var(--border)_1px,transparent_1px),linear-gradient(to_bottom,var(--border)_1px,transparent_1px)] bg-[size:2.5rem_2.5rem] opacity-40 [mask-image:radial-gradient(ellipse_at_top_left,black,transparent_70%)]"
        />
        <p className="relative flex items-center gap-2.5 text-lg font-semibold tracking-tight">
          <span className="grid size-9 place-items-center rounded-md border border-primary/40 bg-primary/10 text-primary">
            <ShieldCheck aria-hidden="true" className="size-5" />
          </span>
          SOC360 PyMEs
        </p>
        <div className="relative max-w-md space-y-4">
          <p className="font-mono text-xs uppercase tracking-[0.2em] text-primary">
            Consola de seguridad
          </p>
          <p className="text-3xl leading-tight font-semibold tracking-tight">
            Activos, escaneos y vulnerabilidades de tu organización en una sola consola.
          </p>
          <p className="text-sm text-muted-foreground">
            Prioriza por severidad, sigue cada hallazgo hasta su cierre y comparte informes con
            dirección.
          </p>
        </div>
        <p className="relative font-mono text-xs text-muted-foreground">Acceso restringido</p>
      </aside>
      <div className="flex items-center justify-center p-6">
        <section aria-labelledby="login-heading" className="w-full max-w-sm">
          <p className="mb-10 flex items-center gap-2 text-lg font-semibold tracking-tight lg:hidden">
            <ShieldCheck aria-hidden="true" className="size-7 text-primary" />
            SOC360 PyMEs
          </p>
          <h1 id="login-heading" className="text-2xl font-semibold tracking-tight">
            Iniciar sesión
          </h1>
          <p className="mt-1.5 mb-8 text-sm text-muted-foreground">
            Usa las credenciales de tu cuenta corporativa.
          </p>
          <form onSubmit={handleSubmit} className="space-y-5">
            <div className="space-y-1.5">
              <label htmlFor="login-email" className="text-sm font-medium">
                Correo electrónico
              </label>
              <Input
                id="login-email"
                type="email"
                autoComplete="username"
                required
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                aria-invalid={emailError ? true : undefined}
                aria-describedby={emailError ? "login-email-error" : undefined}
                className="h-10"
              />
              {emailError && (
                <p id="login-email-error" className="text-sm text-destructive">
                  {emailError}
                </p>
              )}
            </div>
            <div className="space-y-1.5">
              <label htmlFor="login-password" className="text-sm font-medium">
                Contraseña
              </label>
              <Input
                id="login-password"
                type="password"
                autoComplete="current-password"
                required
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                aria-invalid={passwordError ? true : undefined}
                aria-describedby={passwordError ? "login-password-error" : undefined}
                className="h-10"
              />
              {passwordError && (
                <p id="login-password-error" className="text-sm text-destructive">
                  {passwordError}
                </p>
              )}
            </div>
            {message && (
              <p
                role="alert"
                className="rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2 text-sm text-destructive"
              >
                {message}
              </p>
            )}
            <Button
              type="submit"
              size="lg"
              disabled={isPending || countdown.remaining > 0}
              className="w-full"
            >
              {isPending
                ? "Entrando…"
                : countdown.remaining > 0
                  ? `Espera ${countdown.remaining} s`
                  : "Entrar"}
            </Button>
          </form>
          {isDemoEnabled && (
            <div className="mt-8 border-t border-border pt-6">
              <p className="text-sm font-medium">¿Solo quieres echar un vistazo?</p>
              <p className="mt-1 mb-4 text-sm text-muted-foreground">
                Entra en una empresa de ejemplo con datos de prueba. Es de solo lectura: no puedes
                cambiar nada.
              </p>
              <Button
                type="button"
                variant="outline"
                size="lg"
                disabled={isPending || countdown.remaining > 0}
                onClick={signInDemo}
                className="w-full"
              >
                Entrar a la demo
              </Button>
            </div>
          )}
        </section>
      </div>
    </main>
  );
}
