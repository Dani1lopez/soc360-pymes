import { act, screen, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { renderApp } from "./render-app";
import { __resetSession, SESSION_CLEARED_EVENT } from "@/api/session";
import { makeUser, tokenBody } from "@/test/fixtures/auth";
import { makeDashboardSummary } from "@/test/fixtures/dashboard";
import { currentUserQueryKey } from "@/features/auth";
import { server } from "@/test/msw";

beforeEach(() => {
  __resetSession();
  vi.spyOn(window, "scrollTo").mockImplementation(() => {});
});
afterEach(() => {
  __resetSession();
  vi.restoreAllMocks();
});
function mount(path: string, authenticated: boolean) {
  server.use(
    http.post("*/api/v1/auth/refresh", () =>
      authenticated ? HttpResponse.json(tokenBody("t1")) : new HttpResponse(null, { status: 401 }),
    ),
    http.get("*/api/v1/users/me", () => HttpResponse.json(makeUser())),
    // La portada de `_reader` es el panel: sin datos, la ruta no monta.
    http.get("*/api/v1/dashboard/summary", () => HttpResponse.json(makeDashboardSummary())),
  );
  return renderApp(path);
}
test("sends anonymous visitors to login with their destination", async () => {
  const { router } = mount("/app", false);
  expect(await screen.findByRole("heading", { name: "Iniciar sesión" })).toBeInTheDocument();
  expect(router.state.location.pathname).toBe("/login");
  expect(router.state.location.search).toEqual({ redirect: "/app" });
});
test("shows the public landing at the root without asking anonymous visitors to log in", async () => {
  const { router } = mount("/", false);
  expect(
    await screen.findByRole("heading", {
      level: 1,
      name: "La revisión de seguridad que tu empresa nunca ha pasado.",
    }),
  ).toBeInTheDocument();
  expect(router.state.location.pathname).toBe("/");
});

test("renders the authenticated dashboard", async () => {
  mount("/app", true);
  expect(await screen.findByRole("heading", { name: /Hola, Ana/ })).toBeInTheDocument();
  expect(await screen.findByText("Activos vigilados")).toBeInTheDocument();
});
test("redirects authenticated login visitors to the requested destination", async () => {
  const { router } = mount("/login?redirect=/app/forbidden", true);
  expect(await screen.findByRole("heading", { name: "Acceso denegado" })).toBeInTheDocument();
  expect(router.state.location.pathname).toBe("/app/forbidden");
});
test.each(["//evil.com", "/a/..//evil.com"])(
  "rejects the external login destination %s",
  async (destination) => {
    const { router } = mount(`/login?redirect=${encodeURIComponent(destination)}`, true);
    expect(await screen.findByRole("heading", { name: /Hola, Ana/ })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/app");
    expect(router.state.location.href).not.toContain("evil.com");
  },
);
test("renders a designed not-found page with a way back for unknown routes", async () => {
  mount("/esto-no-existe", true);
  expect(await screen.findByRole("heading", { name: "Página no encontrada" })).toBeInTheDocument();
  expect(screen.getByRole("link", { name: /Volver al panel/ })).toHaveAttribute("href", "/app");
  expect(screen.queryByText("Not Found")).not.toBeInTheDocument();
});
test.each([
  ["/scans", "/app/scans"],
  ["/vulnerabilities/v1", "/app/vulnerabilities/v1"],
  ["/forbidden", "/app/forbidden"],
])("sends the old app path %s to its new home under /app", async (oldPath, newPath) => {
  const { router } = mount(oldPath, true);
  await waitFor(() => expect(router.state.location.pathname).toBe(newPath));
});
test("leaves paths that only look like an old app path on the not-found page", async () => {
  const { router } = mount("/scansx", true);
  expect(await screen.findByRole("heading", { name: "Página no encontrada" })).toBeInTheDocument();
  expect(router.state.location.pathname).toBe("/scansx");
});
test("offers the same way back on the forbidden page as on the not-found page", async () => {
  mount("/app/forbidden", true);
  expect(await screen.findByRole("heading", { name: "Acceso denegado" })).toBeInTheDocument();
  expect(screen.getByRole("link", { name: /Volver al panel/ })).toHaveAttribute("href", "/app");
});
test("clears cached users and navigates on session loss", async () => {
  const { router, queryClient } = mount("/app", true);
  await screen.findByRole("heading", { name: /Hola, Ana/ });
  expect(queryClient.getQueryData(currentUserQueryKey)).toBeDefined();
  __resetSession();
  server.use(http.post("*/api/v1/auth/refresh", () => new HttpResponse(null, { status: 401 })));
  act(() => window.dispatchEvent(new Event(SESSION_CLEARED_EVENT)));
  await waitFor(() => expect(router.state.location.pathname).toBe("/login"));
  expect(queryClient.getQueryData(currentUserQueryKey)).toBeUndefined();
});
