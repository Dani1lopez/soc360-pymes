import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { setActiveTenantId } from "@/lib/active-tenant";
import type { ReportResponse, Role, UserResponse } from "@/api/schema";
import { currentUserQueryKey } from "@/features/auth";
import { formatDateTime } from "@/lib/format";
import { makeAsset, assetList } from "@/test/fixtures/assets";
import { makeUser } from "@/test/fixtures/auth";
import { makeReport, reportList } from "@/test/fixtures/reports";
import { server } from "@/test/msw";
import { renderShell } from "@/test/render";
import { ReportsPage } from "./reports-page";

const asset = makeAsset();
function setup(
  items: ReportResponse[] = [makeReport()],
  role: Role = "admin",
  user?: UserResponse,
) {
  server.use(
    http.get("*/api/v1/assets/", () => HttpResponse.json(assetList([asset]))),
    http.get("*/api/v1/reports/", () => HttpResponse.json(reportList(items))),
  );
  return renderShell(<ReportsPage />, currentUserQueryKey, user ?? makeUser({ role }));
}

beforeEach(() => setActiveTenantId(null));

describe("ReportsPage", () => {
  it.each(["admin", "superadmin"] as const)("warns %s without a tenant", async (role) => {
    setup([], role, makeUser({ role, tenant_id: null, is_superadmin: role === "superadmin" }));
    expect(
      await screen.findByText(
        role === "superadmin"
          ? "Selecciona una organización en la cabecera para crear registros."
          : /necesitas una cuenta asociada a una organización/,
      ),
    ).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Nuevo informe/ })).not.toBeInTheDocument();
  });
  it("lists type, asset and update date with download actions, without a status", async () => {
    const report = makeReport({ generated_at: "2026-10-03T12:00:00Z" });
    setup([report]);
    await screen.findByText(report.name);
    expect(
      screen.getByText(/Cada descarga se genera en el momento con los datos actuales/),
    ).toBeInTheDocument();
    const table = within(screen.getByRole("table"));
    expect(await table.findByText(asset.value)).toBeInTheDocument();
    expect(table.getByText("Vulnerabilidades")).toBeInTheDocument();
    expect(table.queryByRole("columnheader", { name: "Estado" })).not.toBeInTheDocument();
    expect(table.queryByRole("columnheader", { name: "Generado" })).not.toBeInTheDocument();
    expect(table.queryByText("Pendiente")).not.toBeInTheDocument();
    expect(table.queryByText(formatDateTime(report.generated_at))).not.toBeInTheDocument();
    expect(table.getByText(formatDateTime(report.updated_at))).toBeInTheDocument();
    expect(table.getByRole("button", { name: "MD" })).toBeInTheDocument();
    expect(table.getByRole("button", { name: "JSON" })).toBeInTheDocument();
    expect(table.getByRole("button", { name: "PDF" })).toBeInTheDocument();
  });
  it("shows an empty state", async () => {
    setup([]);
    expect(await screen.findByText("No hay informes")).toBeInTheDocument();
  });
  it("retries a failed API request", async () => {
    setup();
    server.use(
      http.get("*/api/v1/reports/", () =>
        HttpResponse.json({ detail: "Servicio no disponible" }, { status: 500 }),
      ),
    );
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    server.use(http.get("*/api/v1/reports/", () => HttpResponse.json(reportList([makeReport()]))));
    fireEvent.click(screen.getByRole("button", { name: "Reintentar" }));
    expect(await screen.findByText(makeReport().name)).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });
  it("hides write actions from viewers while keeping download actions", async () => {
    setup([makeReport()], "viewer");
    await screen.findByText(makeReport().name);
    for (const name of ["Nuevo informe", "Editar", "Eliminar"]) {
      expect(screen.queryByRole("button", { name })).not.toBeInTheDocument();
    }
    expect(screen.getByRole("columnheader", { name: "Acciones" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "MD" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "JSON" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "PDF" })).toBeInTheDocument();
  });
  it.each(["admin", "superadmin"] as const)(
    "creates using the effective tenant as %s",
    async (role) => {
      const tenantId = role === "superadmin" ? "selected-tenant" : makeUser().tenant_id;
      setActiveTenantId("selected-tenant");
      setup(
        undefined,
        role,
        makeUser({
          role,
          tenant_id: role === "superadmin" ? null : makeUser().tenant_id,
          is_superadmin: role === "superadmin",
        }),
      );
      const posted = vi.fn();
      server.use(
        http.post("*/api/v1/reports/", async ({ request }) => {
          posted(await request.json());
          return HttpResponse.json(makeReport(), { status: 201 });
        }),
      );
      await screen.findByText(makeReport().name);
      await screen.findByRole("option", { name: asset.value });
      fireEvent.click(screen.getByRole("button", { name: /Nuevo informe/ }));
      const form = within(screen.getByRole("region", { name: "Nuevo informe" }));
      fireEvent.change(form.getByLabelText("Nombre"), { target: { value: " Ejecutivo " } });
      fireEvent.change(form.getByLabelText("Activo"), { target: { value: asset.id } });
      fireEvent.change(form.getByLabelText("Tipo"), { target: { value: "executive" } });
      fireEvent.click(form.getByRole("button", { name: "Crear informe" }));
      await waitFor(() =>
        expect(posted).toHaveBeenCalledWith({
          tenant_id: tenantId,
          asset_id: asset.id,
          name: "Ejecutivo",
          report_type: "executive",
          summary: null,
        }),
      );
      await waitFor(() =>
        expect(screen.queryByRole("region", { name: "Nuevo informe" })).not.toBeInTheDocument(),
      );
    },
  );
  it("offers no status filter", async () => {
    setup();
    await screen.findByText(makeReport().name);
    expect(screen.queryByLabelText("Estado")).not.toBeInTheDocument();
  });
  it.each([["Tipo", "technical", "report_type"]])(
    "filters %s on the server",
    async (label, value, key) => {
      setup();
      const seen = vi.fn();
      server.use(
        http.get("*/api/v1/reports/", ({ request }) => {
          const params = Object.fromEntries(new URL(request.url).searchParams);
          seen(params);
          return HttpResponse.json(
            reportList(params[key] ? [makeReport({ name: "Filtrado" })] : [makeReport()]),
          );
        }),
      );
      await screen.findByText(makeReport().name);
      fireEvent.change(screen.getByLabelText(label), { target: { value } });
      expect(await screen.findByText("Filtrado")).toBeInTheDocument();
      expect(seen).toHaveBeenCalledWith({ offset: "0", limit: "20", [key]: value });
    },
  );
  it("edits name and summary only, without a status field", async () => {
    setup();
    const patched = vi.fn();
    server.use(
      http.patch("*/api/v1/reports/:id", async ({ request, params }) => {
        patched(params.id, await request.json());
        return HttpResponse.json(makeReport({ name: "Editado", status: "completed" }));
      }),
    );
    await screen.findByText(makeReport().name);
    fireEvent.click(screen.getByRole("button", { name: "Editar" }));
    const form = within(screen.getByRole("region", { name: "Editar informe" }));
    expect(form.queryByLabelText("Activo")).not.toBeInTheDocument();
    expect(form.queryByLabelText("Tipo")).not.toBeInTheDocument();
    fireEvent.change(form.getByLabelText("Nombre"), { target: { value: "Editado" } });
    expect(form.queryByLabelText("Estado")).not.toBeInTheDocument();
    fireEvent.click(form.getByRole("button", { name: "Guardar cambios" }));
    await waitFor(() =>
      expect(patched).toHaveBeenCalledWith(makeReport().id, {
        name: "Editado",
        summary: null,
      }),
    );
  });
  it("deletes only after confirmation", async () => {
    setup();
    const deleted = vi.fn();
    server.use(
      http.delete("*/api/v1/reports/:id", ({ params }) => {
        deleted(params.id);
        return new HttpResponse(null, { status: 204 });
      }),
    );
    await screen.findByText(makeReport().name);
    fireEvent.click(screen.getByRole("button", { name: "Eliminar" }));
    expect(deleted).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Eliminar informe" }));
    await waitFor(() => expect(deleted).toHaveBeenCalledWith(makeReport().id));
  });
  it("downloads pdf and shows an alert when download fails", async () => {
    const report = makeReport();
    setup([report], "viewer");
    const requested = vi.fn();
    const createObjectURL = vi.fn(() => "blob:report");
    const revokeObjectURL = vi.fn();
    Object.defineProperty(URL, "createObjectURL", { writable: true, value: createObjectURL });
    Object.defineProperty(URL, "revokeObjectURL", { writable: true, value: revokeObjectURL });
    server.use(
      http.get("*/api/v1/reports/:id/download", ({ request, params }) => {
        requested(params.id, new URL(request.url).searchParams.get("format"));
        return new HttpResponse("%PDF-1.4", {
          headers: { "Content-Type": "application/pdf" },
        });
      }),
    );

    await screen.findByText(report.name);
    fireEvent.click(screen.getByRole("button", { name: "PDF" }));
    await waitFor(() => expect(createObjectURL).toHaveBeenCalledTimes(1));
    expect(requested).toHaveBeenCalledWith(report.id, "pdf");
    expect(revokeObjectURL).toHaveBeenCalledWith("blob:report");

    server.use(
      http.get("*/api/v1/reports/:id/download", () =>
        HttpResponse.json({ detail: "Error al generar informe" }, { status: 500 }),
      ),
    );
    fireEvent.click(screen.getByRole("button", { name: "JSON" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Error del servidor. Inténtalo de nuevo más tarde.",
    );
  });
});
