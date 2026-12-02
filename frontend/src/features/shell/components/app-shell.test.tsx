import { fireEvent, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { setActingTenant } from "@/api/session";
import { currentUserQueryKey } from "@/features/auth";
import { makeUser } from "@/test/fixtures/auth";
import { renderShell } from "@/test/render";
import { AppShell } from "./app-shell";

beforeEach(() => {
  setActingTenant(null);
  vi.spyOn(window, "scrollTo").mockImplementation(() => {});
});
afterEach(() => {
  setActingTenant(null);
  vi.restoreAllMocks();
});

test.each([
  ["viewer", "Lector", 13],
  ["analyst", "Analista", 13],
  ["admin", "Administrador", 14],
  ["superadmin", "Superadministrador", 14],
] as const)("renders %s navigation and identity", async (role, label, count) => {
  renderShell(<AppShell />, currentUserQueryKey, makeUser({ role }));
  const nav = await screen.findByRole("navigation", { name: "Navegación principal" });
  expect(within(nav).getByRole("link", { name: "Configuración" })).toHaveAttribute(
    "href",
    "/app/settings",
  );
  expect(within(nav).getAllByRole("link")).toHaveLength(count);
  expect(
    within(screen.getByRole("banner")).getByRole("button", { name: /^Tema:/ }),
  ).toBeInTheDocument();
  expect(screen.getByText("Ana Demo")).toBeInTheDocument();
  expect(screen.getByText(label)).toBeInTheDocument();
  if (role === "viewer" || role === "analyst") {
    expect(within(nav).queryByText("Usuarios")).not.toBeInTheDocument();
  } else {
    expect(within(nav).getByText("Usuarios")).toBeInTheDocument();
  }
  expect(within(nav).getByRole("link", { name: "Panel" })).toHaveAttribute("aria-current", "page");
});
// Logout is covered end to end by app/shell-flow.test.tsx ("shell logout ends at login").
test("shows permanent acting-tenant indicator when acting as a client", async () => {
  setActingTenant({ id: "22222222-2222-2222-2222-222222222222", name: "Beta PyME" });
  renderShell(<AppShell />, currentUserQueryKey, makeUser({ role: "admin" }));
  expect(await screen.findByText("Actuando en Beta PyME")).toBeInTheDocument();
});

test("toggles the mobile menu", async () => {
  renderShell(<AppShell />, currentUserQueryKey, makeUser());
  const menu = await screen.findByRole("button", { name: "Menú" });
  expect(menu).toHaveAttribute("aria-expanded", "false");
  fireEvent.click(menu);
  expect(menu).toHaveAttribute("aria-expanded", "true");
});
