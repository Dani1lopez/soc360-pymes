import { fireEvent, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { setActingTenant } from "@/api/session";
import { currentUserQueryKey } from "@/features/auth";
import { makeUser } from "@/test/fixtures/auth";
import { renderShell } from "@/test/render";
import { ProviderConsolePage } from "./provider-console-page";

beforeEach(() => {
  setActingTenant(null);
});

afterEach(() => {
  setActingTenant(null);
  vi.restoreAllMocks();
});

test("renders delegated clients and switches acting tenant", async () => {
  const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
    const url = typeof input === "string" ? input : input.toString();
    if (url.includes("/api/v1/delegations/console/clients")) {
      return new Response(
        JSON.stringify({
          items: [
            {
              client_tenant_id: "22222222-2222-2222-2222-222222222222",
              client_name: "Beta PyME",
              delegation_id: "33333333-3333-3333-3333-333333333333",
              permissions: ["read", "run_scans"],
              expires_at: "2027-01-01T00:00:00Z",
              asset_count: 12,
              open_kev_count: 2,
              email_posture_status: "protected",
              last_evidence_at: "2026-12-01T10:00:00Z",
            },
          ],
          total: 1,
          limit: 50,
          offset: 0,
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    }
    if (url.includes("/api/v1/delegations/granted")) {
      return new Response(JSON.stringify({ items: [], total: 0, limit: 50, offset: 0 }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    }
    return new Response("{}", { status: 404 });
  });

  renderShell(<ProviderConsolePage />, currentUserQueryKey, makeUser({ role: "admin" }));

  expect(await screen.findByText("Beta PyME")).toBeInTheDocument();
  expect(screen.getByText("Protegido")).toBeInTheDocument();

  const actBtn = screen.getByRole("button", { name: "Actuar en cliente" });
  fireEvent.click(actBtn);

  expect(await screen.findByRole("button", { name: "Salir de Beta PyME" })).toBeInTheDocument();
  expect(fetchMock).toHaveBeenCalled();
});
