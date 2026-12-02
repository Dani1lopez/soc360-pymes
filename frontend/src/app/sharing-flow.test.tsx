import { screen } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { __resetSession } from "@/api/session";
import { makeUser, tokenBody } from "@/test/fixtures/auth";
import { makeRelationship, makeRelationshipList } from "@/test/fixtures/sharing";
import { server } from "@/test/msw";
import { renderApp } from "./render-app";

beforeEach(() => {
  __resetSession();
  vi.spyOn(window, "scrollTo").mockImplementation(() => {});
});

afterEach(() => {
  __resetSession();
  vi.restoreAllMocks();
});

describe("Sharing routes integration (F07)", () => {
  it("viewer can open /app/perfil and does not see Revocar", async () => {
    server.use(
      http.post("*/api/v1/auth/refresh", () => HttpResponse.json(tokenBody("viewer"))),
      http.get("*/api/v1/users/me", () => HttpResponse.json(makeUser({ role: "viewer" }))),
      http.get("*/api/v1/sharing/relationships", ({ request }) => {
        expect(new URL(request.url).searchParams.get("role")).toBe("supplier");
        return HttpResponse.json(
          makeRelationshipList([
            makeRelationship({ customer_tenant_id: "cliente-visible-viewer" }),
          ]),
        );
      }),
    );

    renderApp("/app/perfil");

    expect(await screen.findByText("cliente-visible-viewer")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /revocar/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /compartir/i })).not.toBeInTheDocument();
  });

  it("viewer can open /app/proveedores and see suppliers list without invite button", async () => {
    server.use(
      http.post("*/api/v1/auth/refresh", () => HttpResponse.json(tokenBody("viewer"))),
      http.get("*/api/v1/users/me", () => HttpResponse.json(makeUser({ role: "viewer" }))),
      http.get("*/api/v1/sharing/relationships", ({ request }) => {
        expect(new URL(request.url).searchParams.get("role")).toBe("customer");
        return HttpResponse.json(
          makeRelationshipList([
            makeRelationship({ supplier_tenant_id: "proveedor-visible-viewer" }),
          ]),
        );
      }),
    );

    renderApp("/app/proveedores");

    expect(await screen.findByText("proveedor-visible-viewer")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /invitar/i })).not.toBeInTheDocument();
  });
});
