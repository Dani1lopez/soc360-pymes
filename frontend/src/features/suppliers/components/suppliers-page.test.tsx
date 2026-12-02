import { screen } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it, vi } from "vitest";
import { makeRelationship, makeRelationshipList } from "@/test/fixtures/sharing";
import { server } from "@/test/msw";
import { renderWithQueryClient } from "@/test/render";
import { SuppliersPage } from "./suppliers-page";

vi.mock("@tanstack/react-router", () => ({
  Link: ({ children, className }: { children: React.ReactNode; className?: string }) => (
    <a href="/app/proveedores/mock" className={className}>
      {children}
    </a>
  ),
}));

describe("SuppliersPage", () => {
  it("renders loading state", () => {
    server.use(
      http.get("/api/v1/sharing/relationships", async () => {
        await new Promise(() => {});
      }),
    );
    renderWithQueryClient(<SuppliersPage />);
    expect(screen.getByRole("status")).toHaveTextContent(/cargando panel de proveedores/i);
  });

  it("renders empty state explaining next step", async () => {
    server.use(
      http.get("/api/v1/sharing/relationships", () => HttpResponse.json(makeRelationshipList([]))),
    );
    renderWithQueryClient(<SuppliersPage />);
    expect(await screen.findByText(/aún no tienes proveedores conectados/i)).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: /invita a tu primer proveedor/i }),
    ).toBeInTheDocument();
  });

  it("renders error state on API failure", async () => {
    server.use(
      http.get("/api/v1/sharing/relationships", () =>
        HttpResponse.json({ detail: "fail" }, { status: 500 }),
      ),
    );
    renderWithQueryClient(<SuppliersPage />);
    expect(await screen.findByRole("alert")).toHaveTextContent(
      /no se pudo cargar el panel de proveedores/i,
    );
  });

  it("renders paginated suppliers list for 500 suppliers", async () => {
    const pageItems = Array.from({ length: 25 }, (_, i) =>
      makeRelationship({
        id: `rel-${i}`,
        supplier_tenant_id: `proveedor-largo-con-caracteres-especiales-${i}-empresa-sl`,
      }),
    );
    server.use(
      http.get("/api/v1/sharing/relationships", ({ request }) => {
        expect(new URL(request.url).searchParams.get("role")).toBe("customer");
        return HttpResponse.json(
          makeRelationshipList(pageItems, { total: 500, limit: 25, offset: 0 }),
        );
      }),
    );

    renderWithQueryClient(<SuppliersPage />);
    expect(
      await screen.findByText("proveedor-largo-con-caracteres-especiales-0-empresa-sl"),
    ).toBeInTheDocument();
    expect(screen.getByText(/mostrando 1–25 de 500/i)).toBeInTheDocument();
  });
});
