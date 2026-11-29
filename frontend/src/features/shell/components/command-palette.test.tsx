import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { currentUserQueryKey } from "@/features/auth";
import { makeUser } from "@/test/fixtures/auth";
import { renderShell } from "@/test/render";
import { AppShell } from "./app-shell";

beforeEach(() => vi.spyOn(window, "scrollTo").mockImplementation(() => {}));
afterEach(() => vi.restoreAllMocks());

async function openWithShortcut() {
  await screen.findByRole("navigation", { name: "Navegación principal" });
  fireEvent.keyDown(document, { key: "k", ctrlKey: true });
  return screen.getByRole("dialog", { name: "Paleta de comandos" });
}

test("opens with Ctrl+K, filters and navigates with Enter", async () => {
  const { router } = renderShell(<AppShell />, currentUserQueryKey, makeUser({ role: "admin" }));
  const palette = await openWithShortcut();
  const input = within(palette).getByRole("combobox", { name: "Buscar comando" });
  expect(input).toHaveFocus();
  expect(within(palette).getAllByRole("option")).toHaveLength(7);

  fireEvent.change(input, { target: { value: "vuln" } });
  const options = within(palette).getAllByRole("option");
  expect(options).toHaveLength(1);
  expect(options[0]).toHaveTextContent("Vulnerabilidades");
  expect(options[0]).toHaveAttribute("aria-selected", "true");

  fireEvent.keyDown(input, { key: "Enter" });
  await waitFor(() => expect(router.state.location.pathname).toBe("/vulnerabilities"));
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
});

test("moves the selection with the arrow keys and wraps around", async () => {
  renderShell(<AppShell />, currentUserQueryKey, makeUser({ role: "admin" }));
  const palette = await openWithShortcut();
  const input = within(palette).getByRole("combobox");
  const selected = () =>
    within(palette)
      .getAllByRole("option")
      .find((option) => option.getAttribute("aria-selected") === "true");

  expect(selected()).toHaveTextContent("Panel");
  fireEvent.keyDown(input, { key: "ArrowDown" });
  expect(selected()).toHaveTextContent("Activos");
  expect(input).toHaveAttribute("aria-activedescendant", selected()?.id);
  fireEvent.keyDown(input, { key: "ArrowUp" });
  fireEvent.keyDown(input, { key: "ArrowUp" });
  expect(selected()).toHaveTextContent("Configuración");
});

test("only offers the sections the role can open and shows an empty state", async () => {
  renderShell(<AppShell />, currentUserQueryKey, makeUser({ role: "viewer" }));
  const palette = await openWithShortcut();
  expect(within(palette).queryByRole("option", { name: /Usuarios/ })).not.toBeInTheDocument();
  fireEvent.change(within(palette).getByRole("combobox"), { target: { value: "usuarios" } });
  expect(within(palette).getByText("Sin resultados.")).toBeInTheDocument();
});

test("opens from the top bar button, navigates on click and closes on Escape", async () => {
  const { router } = renderShell(<AppShell />, currentUserQueryKey, makeUser());
  fireEvent.click(
    within(await screen.findByRole("banner")).getByRole("button", { name: /Buscar/ }),
  );
  let palette = screen.getByRole("dialog", { name: "Paleta de comandos" });
  fireEvent.keyDown(within(palette).getByRole("combobox"), { key: "Escape" });
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();

  fireEvent.keyDown(document, { key: "k", metaKey: true });
  palette = screen.getByRole("dialog", { name: "Paleta de comandos" });
  fireEvent.click(within(palette).getByRole("option", { name: /Informes/ }));
  await waitFor(() => expect(router.state.location.pathname).toBe("/reports"));
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
});
