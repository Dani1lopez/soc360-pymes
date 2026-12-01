import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { setActiveTenantId } from "@/lib/active-tenant";
import type { Role, UserResponse, VulnerabilityResponse } from "@/api/schema";
import { currentUserQueryKey } from "@/features/auth";
import { makeAsset } from "@/test/fixtures/assets";
import { makeUser } from "@/test/fixtures/auth";
import { makeScan } from "@/test/fixtures/scans";
import { makeVulnerability, vulnerabilityList } from "@/test/fixtures/vulnerabilities";
import { server } from "@/test/msw";
import { renderShell } from "@/test/render";
import { VulnerabilitiesPage } from "./vulnerabilities-page";

const asset = makeAsset();
const scan = makeScan({ asset_id: asset.id });

function setup(
  items: VulnerabilityResponse[],
  {
    role = "admin",
    onList,
    user,
  }: { role?: Role; user?: UserResponse; onList?: (params: Record<string, string>) => void } = {},
) {
  server.use(
    http.get("*/api/v1/scans/", () =>
      HttpResponse.json({ items: [scan], total: 1, limit: 200, offset: 0 }),
    ),
    http.get("*/api/v1/assets/", () =>
      HttpResponse.json({ items: [asset], total: 1, limit: 200, offset: 0 }),
    ),
    http.get("*/api/v1/vulnerabilities/", ({ request }) => {
      const params = Object.fromEntries(new URL(request.url).searchParams);
      onList?.(params);
      const offset = Number(params.offset ?? 0);
      const limit = Number(params.limit ?? 20);
      const matching = items.filter(
        (item) =>
          (!params.status || item.status === params.status) &&
          (!params.severity || item.severity === params.severity),
      );
      return HttpResponse.json(
        vulnerabilityList(matching.slice(offset, offset + limit), {
          total: matching.length,
          offset,
          limit,
        }),
      );
    }),
  );
  return renderShell(<VulnerabilitiesPage />, currentUserQueryKey, user ?? makeUser({ role }));
}

beforeEach(() => setActiveTenantId(null));

describe("VulnerabilitiesPage", () => {
  it.each(["admin", "superadmin"] as const)("warns %s without a tenant", async (role) => {
    setup([], { user: makeUser({ role, tenant_id: null, is_superadmin: role === "superadmin" }) });
    expect(
      await screen.findByText(
        role === "superadmin"
          ? "Selecciona una organización en la cabecera para crear registros."
          : /necesitas una cuenta asociada a una organización/,
      ),
    ).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Registrar hallazgo/ })).not.toBeInTheDocument();
  });
  it("lists findings with severity, status, CVSS, CVE and asset", async () => {
    setup([
      makeVulnerability(),
      makeVulnerability({
        id: "2",
        title: "HSTS ausente",
        severity: "high",
        status: "fixed",
        cvss_score: 7,
        cve_id: null,
      }),
    ]);

    expect(await screen.findByText("Inyección SQL en el buscador")).toBeInTheDocument();
    const table = screen.getByRole("table");
    expect(within(table).getByText("Crítica")).toBeInTheDocument();
    expect(within(table).getByText("Abierta")).toBeInTheDocument();
    expect(within(table).getByText("Corregida")).toBeInTheDocument();
    expect(within(table).getByText("9.8")).toBeInTheDocument();
    expect(within(table).getByText("7.0")).toBeInTheDocument();
    expect(within(table).getByText("CVE-2026-12345")).toBeInTheDocument();
    expect(within(table).getAllByText(asset.value)).toHaveLength(2);
  });

  it("queries filtered pages and resets pagination each time a filter changes", async () => {
    const requested = vi.fn();
    setup(
      [
        makeVulnerability({ id: "fixed", title: "Corregida crítica", status: "fixed" }),
        ...Array.from({ length: 21 }, (_, index) =>
          makeVulnerability({
            id: `low-${index}`,
            title: `Abierta baja ${index}`,
            severity: "low",
          }),
        ),
        makeVulnerability({ id: "critical", title: "Abierta crítica" }),
      ],
      { onList: requested },
    );

    await screen.findByText("Corregida crítica");
    expect(requested).toHaveBeenLastCalledWith({ offset: "0", limit: "20" });
    fireEvent.click(screen.getByRole("button", { name: "Siguiente" }));
    await screen.findByText("Abierta crítica");
    expect(requested).toHaveBeenLastCalledWith({ offset: "20", limit: "20" });

    fireEvent.change(screen.getByLabelText("Mostrar"), { target: { value: "open" } });
    await screen.findByText("Abierta baja 0");
    expect(requested).toHaveBeenLastCalledWith({ offset: "0", limit: "20", status: "open" });
    expect(screen.queryByText("Corregida crítica")).not.toBeInTheDocument();
    expect(screen.getByText("Mostrando 1–20 de 22")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Siguiente" }));
    await screen.findByText("Abierta baja 20");
    expect(requested).toHaveBeenLastCalledWith({ offset: "20", limit: "20", status: "open" });

    fireEvent.change(screen.getByLabelText("Filtrar por severidad"), {
      target: { value: "critical" },
    });
    await screen.findByText("Mostrando 1–1 de 1");
    expect(requested).toHaveBeenLastCalledWith({
      offset: "0",
      limit: "20",
      status: "open",
      severity: "critical",
    });
    expect(screen.queryByText("Abierta baja 20")).not.toBeInTheDocument();
    expect(screen.getByText("Abierta crítica")).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Mostrar"), { target: { value: "all" } });
    await screen.findByText("Corregida crítica");
    expect(requested).toHaveBeenLastCalledWith({ offset: "0", limit: "20", severity: "critical" });
    fireEvent.change(screen.getByLabelText("Filtrar por severidad"), { target: { value: "all" } });
    await screen.findByText("Abierta baja 0");
    await waitFor(() => expect(requested).toHaveBeenLastCalledWith({ offset: "0", limit: "20" }));
  });

  it("shows an empty state when there is nothing", async () => {
    setup([]);
    expect(await screen.findByText("No hay hallazgos")).toBeInTheDocument();
  });

  it("hides write actions from a viewer", async () => {
    setup([makeVulnerability()], { role: "viewer" });

    await screen.findByText("Inyección SQL en el buscador");
    expect(screen.queryByRole("button", { name: /Registrar hallazgo/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Eliminar" })).not.toBeInTheDocument();
  });

  it.each(["admin", "superadmin"] as const)("registers a finding as %s", async (role) => {
    const tenantId = role === "superadmin" ? "selected-tenant" : makeUser().tenant_id;
    setActiveTenantId("selected-tenant");
    setup([makeVulnerability()], {
      user: makeUser({
        role,
        tenant_id: role === "superadmin" ? null : makeUser().tenant_id,
        is_superadmin: role === "superadmin",
      }),
    });
    const posted = vi.fn();
    server.use(
      http.post("*/api/v1/vulnerabilities/", async ({ request }) => {
        posted(await request.json());
        return HttpResponse.json(makeVulnerability(), { status: 201 });
      }),
    );

    await screen.findByText("Inyección SQL en el buscador");
    fireEvent.click(screen.getByRole("button", { name: /Registrar hallazgo/ }));
    fireEvent.change(screen.getByLabelText("Escaneo"), { target: { value: scan.id } });
    fireEvent.change(screen.getByLabelText("Título"), { target: { value: "Puerto abierto" } });
    fireEvent.change(screen.getByLabelText("Severidad"), { target: { value: "medium" } });
    fireEvent.change(screen.getByLabelText(/^CVSS/), { target: { value: "6,5" } });
    fireEvent.click(screen.getByRole("button", { name: "Guardar hallazgo" }));

    await waitFor(() =>
      expect(posted).toHaveBeenCalledWith({
        tenant_id: tenantId,
        scan_id: scan.id,
        title: "Puerto abierto",
        severity: "medium",
        cve_id: null,
        cvss_score: 6.5,
        description: null,
      }),
    );
  });

  it("rejects an incomplete form without calling the API", async () => {
    setup([makeVulnerability()]);
    const posted = vi.fn();
    server.use(
      http.post("*/api/v1/vulnerabilities/", () => {
        posted();
        return HttpResponse.json(makeVulnerability(), { status: 201 });
      }),
    );

    await screen.findByText("Inyección SQL en el buscador");
    fireEvent.click(screen.getByRole("button", { name: /Registrar hallazgo/ }));
    fireEvent.click(screen.getByRole("button", { name: "Guardar hallazgo" }));

    expect(await screen.findByText("Introduce un título.")).toBeInTheDocument();
    expect(posted).not.toHaveBeenCalled();
  });

  it("filters by scan on the server and resets the page", async () => {
    const requests: Record<string, string>[] = [];
    const items = Array.from({ length: 21 }, (_, index) =>
      makeVulnerability({ id: `vuln-${index}` }),
    );
    setup(items, { onList: (params) => requests.push(params) });

    await screen.findAllByText("Inyección SQL en el buscador");
    fireEvent.click(screen.getByRole("button", { name: "Siguiente" }));
    await waitFor(() => expect(requests.at(-1)?.offset).toBe("20"));
    fireEvent.change(screen.getByLabelText("Filtrar por escaneo"), {
      target: { value: scan.id },
    });

    await waitFor(() => expect(requests.at(-1)).toMatchObject({ scan_id: scan.id, offset: "0" }));
  });

  it("deletes a finding after confirming", async () => {
    setup([makeVulnerability()]);
    const deleted = vi.fn();
    server.use(
      http.delete("*/api/v1/vulnerabilities/:id", ({ params }) => {
        deleted(params.id);
        return new HttpResponse(null, { status: 204 });
      }),
    );

    await screen.findByText("Inyección SQL en el buscador");
    fireEvent.click(screen.getByRole("button", { name: "Eliminar" }));
    fireEvent.click(screen.getByRole("button", { name: "Eliminar hallazgo" }));

    await waitFor(() => expect(deleted).toHaveBeenCalledWith(makeVulnerability().id));
  });

  it("links the reference URLs of the description in the triage drawer", async () => {
    const vulnerability = makeVulnerability({
      description:
        "Detalle del fallo.\nReferencia: https://nvd.nist.gov/vuln/detail/CVE-2026-12345",
    });
    setup([vulnerability], { role: "viewer" });
    server.use(http.get("*/api/v1/vulnerabilities/:id", () => HttpResponse.json(vulnerability)));

    fireEvent.click(await screen.findByRole("button", { name: vulnerability.title }));

    const drawer = await screen.findByRole("dialog", { name: vulnerability.title });
    expect(
      await within(drawer).findByRole("link", {
        name: "https://nvd.nist.gov/vuln/detail/CVE-2026-12345",
      }),
    ).toHaveAttribute("href", "https://nvd.nist.gov/vuln/detail/CVE-2026-12345");
  });

  it("opens the triage drawer from a finding and keeps the filters when it closes", async () => {
    const vulnerability = makeVulnerability();
    setup([vulnerability], { role: "viewer" });
    server.use(http.get("*/api/v1/vulnerabilities/:id", () => HttpResponse.json(vulnerability)));

    await screen.findByText(vulnerability.title);
    fireEvent.change(screen.getByLabelText("Filtrar por severidad"), {
      target: { value: "critical" },
    });
    await screen.findByText("Mostrando 1–1 de 1");
    fireEvent.click(screen.getByRole("button", { name: vulnerability.title }));

    const drawer = await screen.findByRole("dialog", { name: vulnerability.title });
    expect(await within(drawer).findByText("CVE-2026-12345")).toBeInTheDocument();
    expect(within(drawer).getByText("9.8")).toBeInTheDocument();
    expect(within(drawer).getByText(asset.value)).toBeInTheDocument();
    expect(within(drawer).getByText(vulnerability.description ?? "")).toBeInTheDocument();
    expect(within(drawer).getByRole("link", { name: /Abrir ficha completa/ })).toHaveAttribute(
      "href",
      `/app/vulnerabilities/${vulnerability.id}`,
    );
    expect(
      within(drawer).queryByRole("button", { name: "Guardar estado" }),
    ).not.toBeInTheDocument();

    fireEvent.click(within(drawer).getByRole("button", { name: "Cerrar panel" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(screen.getByLabelText("Filtrar por severidad")).toHaveValue("critical");
    expect(screen.getByText("Mostrando 1–1 de 1")).toBeInTheDocument();
  });

  it("changes the status from the triage drawer as admin", async () => {
    const vulnerability = makeVulnerability();
    setup([vulnerability]);
    const patched = vi.fn();
    server.use(
      http.get("*/api/v1/vulnerabilities/:id", () => HttpResponse.json(vulnerability)),
      http.patch("*/api/v1/vulnerabilities/:id", async ({ request }) => {
        const body = await request.json();
        patched(body);
        return HttpResponse.json({ ...vulnerability, status: "fixed" });
      }),
    );

    await screen.findByText(vulnerability.title);
    fireEvent.click(screen.getByRole("button", { name: vulnerability.title }));
    const drawer = await screen.findByRole("dialog", { name: vulnerability.title });
    fireEvent.change(await within(drawer).findByLabelText("Estado"), {
      target: { value: "fixed" },
    });
    fireEvent.click(within(drawer).getByRole("button", { name: "Guardar estado" }));

    await waitFor(() => expect(patched).toHaveBeenCalledWith({ status: "fixed" }));
  });
});
