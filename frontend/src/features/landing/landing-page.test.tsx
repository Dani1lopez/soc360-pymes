import { describe, expect, test } from "vitest";
import { render, screen, within, fireEvent } from "@testing-library/react";
import {
  RouterProvider,
  createMemoryHistory,
  createRootRoute,
  createRoute,
  createRouter,
} from "@tanstack/react-router";
import { LandingPage } from "./landing-page";

function renderLanding() {
  const rootRoute = createRootRoute();
  const routes = ["/app", "/login"].map((path) =>
    createRoute({ getParentRoute: () => rootRoute, path, component: () => null }),
  );
  const index = createRoute({ getParentRoute: () => rootRoute, path: "/", component: LandingPage });
  const router = createRouter({
    routeTree: rootRoute.addChildren([index, ...routes]),
    history: createMemoryHistory({ initialEntries: ["/"] }),
  });
  render(<RouterProvider router={router} />);
}

describe("LandingPage", () => {
  test("shows the approved headline and sends every demo button to the app", async () => {
    renderLanding();
    expect(
      await screen.findByRole("heading", {
        level: 1,
        name: "La revisión de seguridad que tu empresa nunca ha pasado.",
      }),
    ).toBeInTheDocument();
    const demoLinks = screen.getAllByRole("link", { name: "Probar la demo" });
    expect(demoLinks).toHaveLength(2);
    for (const link of demoLinks) expect(link).toHaveAttribute("href", "/app");
    expect(screen.getAllByRole("link", { name: "Entrar" })[0]).toHaveAttribute("href", "/login");
    expect(
      screen.getByText(/libro de revisiones sellado de la seguridad de tu empresa/i),
    ).toBeInTheDocument();
    expect(screen.getAllByText(/SOC de cadena/i).length).toBeGreaterThanOrEqual(1);
    expect(document.body.textContent).not.toMatch(/certificado|nota global/i);
    expect(
      screen.getByRole("heading", {
        level: 2,
        name: "Abre el libro de revisiones de una empresa de ejemplo.",
      }),
    ).toBeInTheDocument();
  });

  test("lists the four layers, the company steps, the six modules and plans without prices", async () => {
    renderLanding();
    const rail = await screen.findByRole("list", { name: "Estaciones de la revisión" });
    expect(
      within(rail)
        .getAllByRole("listitem")
        .map((item) => item.textContent),
    ).toEqual(["01Verificar", "02Demostrar", "03Compartir", "04Defender"]);
    const how = screen.getByRole("region", { name: "Cómo funciona" });
    expect(
      within(how)
        .getAllByRole("heading", { level: 3 })
        .map((heading) => heading.textContent),
    ).toEqual(["Demuestras que es tuyo", "Revisamos", "Queda sellado", "Lo compartes si quieres"]);
    const table = screen.getByRole("table");
    expect(
      within(table)
        .getAllByRole("rowheader")
        .map((cell) => cell.textContent),
    ).toEqual([
      "Verificar",
      "Demostrar",
      "Compartir",
      "Defender (SOC de cadena)",
      "Consola IT",
      "Base",
    ]);
    const plans = screen.getByRole("region", { name: "Planes" });
    expect(plans).toHaveTextContent("Free10 equipos");
    expect(plans).toHaveTextContent("Enterprise500 equipos");
    expect(plans.textContent).not.toMatch(/€|\$|mes/);
  });

  test("without motion the sheet shows every example finding, sealed and labelled as example", async () => {
    renderLanding();
    const sheet = await screen.findByRole("region", { name: "Hoja de revisión" });
    expect(within(sheet).getAllByRole("listitem")).toHaveLength(3);
    expect(within(sheet).getByText("Crítica")).toBeInTheDocument();
    expect(within(sheet).getByText(/IBAN distinto del habitual/)).toBeInTheDocument();
    expect(within(sheet).getByText(/ya se está explotando/)).toBeInTheDocument();
    expect(within(sheet).getByText(/correos en nombre de tu empresa/)).toBeInTheDocument();
    expect(within(sheet).getByText("Sellado")).toHaveAttribute("data-stamped", "true");
    expect(within(sheet).getByText("Datos de ejemplo.")).toBeInTheDocument();
  });

  test("trust section lists the six points and links the official INCIBE source", async () => {
    renderLanding();
    const trust = await screen.findByRole("region", { name: "Por qué fiarse" });
    expect(within(trust).getAllByRole("listitem")).toHaveLength(6);
    expect(trust).toHaveTextContent("Nada se comparte sin tu permiso. No hay rankings.");
    expect(trust).toHaveTextContent("Cualquiera puede comprobar una prueba sin tener cuenta.");
    expect(trust).toHaveTextContent("30,6 %");
    expect(within(trust).getByRole("link", { name: /Fuente: INCIBE 017/ })).toHaveAttribute(
      "href",
      expect.stringContaining("digital.gob.es"),
    );
  });

  test("the menu button opens the section links and closes on Escape or a link", async () => {
    renderLanding();
    const button = await screen.findByRole("button", { name: "Menú" });
    const nav = screen.getByRole("navigation", { name: "Secciones" });
    expect(button).toHaveAttribute("aria-expanded", "false");
    expect(button).toHaveAttribute("aria-controls", nav.id);

    fireEvent.click(button);
    expect(button).toHaveAttribute("aria-expanded", "true");
    fireEvent.keyDown(document, { key: "Escape" });
    expect(button).toHaveAttribute("aria-expanded", "false");
    expect(button).toHaveFocus();

    fireEvent.click(button);
    fireEvent.click(within(nav).getByRole("link", { name: "Planes" }));
    expect(button).toHaveAttribute("aria-expanded", "false");
  });
});
