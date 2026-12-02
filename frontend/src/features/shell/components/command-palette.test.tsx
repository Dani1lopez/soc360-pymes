import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { currentUserQueryKey } from "@/features/auth";
import { assetList, makeAsset } from "@/test/fixtures/assets";
import { makeUser } from "@/test/fixtures/auth";
import { makeVulnerability, vulnerabilityList } from "@/test/fixtures/vulnerabilities";
import { server } from "@/test/msw";
import { renderShell } from "@/test/render";
import { AppShell } from "./app-shell";

type Seen = { assets: URLSearchParams[]; vulnerabilities: URLSearchParams[] };

function useSearchResults({
  assets = [],
  vulnerabilities = [],
}: {
  assets?: ReturnType<typeof makeAsset>[];
  vulnerabilities?: ReturnType<typeof makeVulnerability>[];
} = {}): Seen {
  const seen: Seen = { assets: [], vulnerabilities: [] };
  server.use(
    http.get("*/api/v1/assets/", ({ request }) => {
      seen.assets.push(new URL(request.url).searchParams);
      return HttpResponse.json(assetList(assets));
    }),
    http.get("*/api/v1/vulnerabilities/", ({ request }) => {
      seen.vulnerabilities.push(new URL(request.url).searchParams);
      return HttpResponse.json(vulnerabilityList(vulnerabilities));
    }),
  );
  return seen;
}

beforeEach(() => vi.spyOn(window, "scrollTo").mockImplementation(() => {}));
afterEach(() => vi.restoreAllMocks());

async function openWithShortcut() {
  await screen.findByRole("navigation", { name: "Navegación principal" });
  fireEvent.keyDown(document, { key: "k", ctrlKey: true });
  return screen.getByRole("dialog", { name: "Paleta de comandos" });
}

test("opens with Ctrl+K, filters and navigates with Enter", async () => {
  useSearchResults();
  const { router } = renderShell(<AppShell />, currentUserQueryKey, makeUser({ role: "admin" }));
  const palette = await openWithShortcut();
  const input = within(palette).getByRole("combobox", { name: "Buscar comando" });
  expect(input).toHaveFocus();
  expect(within(palette).getAllByRole("option")).toHaveLength(14);

  fireEvent.change(input, { target: { value: "vuln" } });
  const options = within(palette).getAllByRole("option");
  expect(options).toHaveLength(1);
  expect(options[0]).toHaveTextContent("Vulnerabilidades");
  expect(options[0]).toHaveAttribute("aria-selected", "true");

  fireEvent.keyDown(input, { key: "Enter" });
  await waitFor(() => expect(router.state.location.pathname).toBe("/app/vulnerabilities"));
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
  useSearchResults();
  renderShell(<AppShell />, currentUserQueryKey, makeUser({ role: "viewer" }));
  const palette = await openWithShortcut();
  expect(within(palette).queryByRole("option", { name: /Usuarios/ })).not.toBeInTheDocument();
  fireEvent.change(within(palette).getByRole("combobox"), { target: { value: "usuarios" } });
  expect(await within(palette).findByText("Sin resultados.")).toBeInTheDocument();
});

test("searches assets and findings by text and opens a finding", async () => {
  const seen = useSearchResults({
    assets: [makeAsset({ id: "a-1", value: "ssh.acme.example" })],
    vulnerabilities: [
      makeVulnerability({ id: "v-9", title: "OpenSSH weak cipher", cve_id: "CVE-2023-48795" }),
    ],
  });
  const { router } = renderShell(<AppShell />, currentUserQueryKey, makeUser({ role: "viewer" }));
  const palette = await openWithShortcut();
  const input = within(palette).getByRole("combobox", { name: "Buscar comando" });
  expect(input).toHaveAttribute("placeholder", "Buscar activos, hallazgos o secciones…");

  fireEvent.change(input, { target: { value: " ssh " } });
  const finding = await within(palette).findByRole("option", { name: /OpenSSH weak cipher/ });
  expect(finding).toHaveTextContent("CVE-2023-48795");
  expect(within(palette).getByRole("option", { name: /ssh\.acme\.example/ })).toBeInTheDocument();
  expect(within(palette).getByText("Activos")).toBeInTheDocument();
  expect(within(palette).getByText("Hallazgos")).toBeInTheDocument();
  expect(seen.assets.at(-1)?.get("q")).toBe("ssh");
  expect(seen.assets.at(-1)?.get("limit")).toBe("5");
  expect(seen.vulnerabilities.at(-1)?.get("q")).toBe("ssh");

  fireEvent.click(finding);
  await waitFor(() => expect(router.state.location.pathname).toBe("/app/vulnerabilities/v-9"));
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
});

test("opens the chosen asset on the assets page", async () => {
  useSearchResults({ assets: [makeAsset({ id: "a-1", value: "web.acme.example" })] });
  const { router } = renderShell(<AppShell />, currentUserQueryKey, makeUser());
  const palette = await openWithShortcut();
  fireEvent.change(within(palette).getByRole("combobox"), { target: { value: "web" } });
  fireEvent.click(await within(palette).findByRole("option", { name: /web\.acme\.example/ }));

  await waitFor(() => expect(router.state.location.pathname).toBe("/app/assets"));
  expect(router.state.location.search).toEqual({ asset: "a-1" });
});

test("does not query the API for a single character", async () => {
  const seen = useSearchResults();
  renderShell(<AppShell />, currentUserQueryKey, makeUser());
  const palette = await openWithShortcut();
  vi.useFakeTimers();
  try {
    fireEvent.change(within(palette).getByRole("combobox"), { target: { value: "p" } });
    // Más que la espera de la búsqueda (250 ms): si fuera a consultar, ya lo habría hecho.
    await act(() => vi.advanceTimersByTimeAsync(1000));
    expect(within(palette).getByRole("option", { name: /Panel/ })).toBeInTheDocument();
    expect(seen.assets).toHaveLength(0);
    expect(seen.vulnerabilities).toHaveLength(0);
  } finally {
    vi.useRealTimers();
  }
});

test("says when the search fails and keeps the sections", async () => {
  server.use(
    http.get("*/api/v1/assets/", () => new HttpResponse(null, { status: 503 })),
    http.get("*/api/v1/vulnerabilities/", () => new HttpResponse(null, { status: 503 })),
  );
  vi.spyOn(console, "error").mockImplementation(() => {});
  renderShell(<AppShell />, currentUserQueryKey, makeUser());
  const palette = await openWithShortcut();
  fireEvent.change(within(palette).getByRole("combobox"), { target: { value: "informes" } });
  expect(
    await within(palette).findByText("No se pudo buscar en activos y hallazgos."),
  ).toBeInTheDocument();
  expect(within(palette).getByRole("option", { name: /Informes/ })).toBeInTheDocument();
});

test("opens from the top bar button, navigates on click and closes on Escape", async () => {
  useSearchResults();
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
  await waitFor(() => expect(router.state.location.pathname).toBe("/app/reports"));
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
});
