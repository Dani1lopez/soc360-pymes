import { fireEvent, screen, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it, vi } from "vitest";
import type {
  EmailPostureDomainList,
  EmailPostureDomainSummary,
  EmailPostureHistoryResponse,
} from "@/api/schema";
import { currentUserQueryKey } from "@/features/auth";
import { makeUser } from "@/test/fixtures/auth";
import { server } from "@/test/msw";
import { renderShell } from "@/test/render";
import { EmailPosturePage } from "./email-posture-page";

const ASSET_A = "11111111-1111-4111-8111-111111111111";
const ASSET_B = "22222222-2222-4222-8222-222222222222";
const PROHIBITED_WORDS = ["seguro", "certificado", "aprobado"] as const;

function makeDomainSummary(
  overrides: Partial<EmailPostureDomainSummary> = {},
): EmailPostureDomainSummary {
  return {
    asset_id: ASSET_A,
    domain: "ejemplo-pyme.es",
    verified: true,
    latest_check_id: "33333333-3333-4333-8333-333333333333",
    latest_checked_at: "2026-12-01T10:30:00Z",
    latest_overall: "spoofable",
    latest_results: {
      schema_version: 1,
      domain: "ejemplo-pyme.es",
      overall: "spoofable",
      mx: { status: "present", hosts: ["mx1.ejemplo-pyme.es"], has_mx: true, error: null },
      spf: {
        status: "missing",
        record: null,
        all_qualifier: null,
        lookup_count: 0,
        mechanisms: [],
        error: null,
      },
      dmarc: {
        status: "missing",
        policy: null,
        subdomain_policy: null,
        pct: 100,
        rua: [],
        adkim: "r",
        aspf: "r",
        record: null,
        inherited_from: null,
        error: null,
      },
      dkim: {
        status: "not_found_in_tested_selectors",
        tested_selectors: ["google", "selector1"],
        found_selectors: [],
        records: [],
      },
      mta_sts: { status: "missing", record: null, policy_id: null, error: null },
      queries_used: 6,
    },
    latest_guidance: [
      {
        code: "dmarc_missing",
        protocol: "dmarc",
        severity: "high",
        title: "Falta la política DMARC",
        what_it_means:
          "Sin DMARC, los proveedores de correo de tus clientes no tienen instrucciones para frenar suplantaciones.",
        steps: [
          "Empieza en modo observación (p=none) con buzón rua para no interrumpir correo legítimo.",
        ],
        suggested_record: "v=DMARC1; p=none; rua=mailto:dmarc@ejemplo-pyme.es; adkim=r; aspf=r",
        suggested_record_host: "_dmarc.ejemplo-pyme.es",
        reference_url:
          "https://www.incibe.es/empresas/blog/protege-el-correo-electronico-de-tu-empresa-con-spf-dkim-y-dmarc",
      },
    ],
    ...overrides,
  };
}

function setup(
  items: EmailPostureDomainSummary[] = [makeDomainSummary()],
  role: "admin" | "analyst" | "viewer" = "admin",
  history: EmailPostureHistoryResponse = { items: [], total: 0, limit: 10, offset: 0 },
) {
  const payload: EmailPostureDomainList = {
    items,
    total: items.length,
    limit: 20,
    offset: 0,
  };
  server.use(
    http.get("*/api/v1/email-posture/domains", () => HttpResponse.json(payload)),
    http.get("*/api/v1/email-posture/domains/:assetId/history", () => HttpResponse.json(history)),
  );
  return renderShell(<EmailPosturePage />, currentUserQueryKey, makeUser({ role }));
}

describe("EmailPosturePage", () => {
  it("renders domain status, remediation steps, and avoids prohibited Invariant 4 words", async () => {
    const { container } = setup([
      makeDomainSummary({ latest_overall: "spoofable" }),
      makeDomainSummary({
        asset_id: ASSET_B,
        domain: "protegido.es",
        latest_overall: "protected",
        latest_guidance: [],
      }),
    ]);

    expect(await screen.findByText("ejemplo-pyme.es")).toBeInTheDocument();
    expect(screen.getByText("Expuesto a suplantación")).toBeInTheDocument();
    expect(screen.getByText("Protegido frente a suplantación")).toBeInTheDocument();
    expect(screen.getByText("Falta la política DMARC")).toBeInTheDocument();
    expect(screen.getByText(/Empieza en modo observación \(p=none\)/)).toBeInTheDocument();
    expect(screen.getAllByText(/Evidencia del /).length).toBeGreaterThan(0);

    const text = (container.textContent ?? "").toLowerCase();
    for (const word of PROHIBITED_WORDS) {
      expect(text).not.toContain(word);
    }
  });

  it("copies the suggested DNS record to the clipboard", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", {
      value: { writeText },
      configurable: true,
    });

    setup([makeDomainSummary()]);
    const copyButton = await screen.findByRole("button", { name: /Copiar registro/ });
    fireEvent.click(copyButton);

    await waitFor(() => {
      expect(writeText).toHaveBeenCalledWith(
        "v=DMARC1; p=none; rua=mailto:dmarc@ejemplo-pyme.es; adkim=r; aspf=r",
      );
    });
    expect(await screen.findByText("Copiado")).toBeInTheDocument();
  });

  it("explains the unknown state when DNS resolution fails", async () => {
    setup([
      makeDomainSummary({
        latest_overall: "unknown",
        latest_guidance: [],
      }),
    ]);

    expect(await screen.findByText("No verificable (error DNS)")).toBeInTheDocument();
    expect(
      screen.getByText(/No se pudo completar la consulta DNS para este dominio/),
    ).toBeInTheDocument();
  });

  it("disables active check for unverified domains and handles 429 cooldown", async () => {
    setup([
      makeDomainSummary({
        asset_id: ASSET_A,
        domain: "verificado.es",
        verified: true,
      }),
      makeDomainSummary({
        asset_id: ASSET_B,
        domain: "sin-verificar.es",
        verified: false,
        latest_overall: null,
        latest_checked_at: null,
        latest_results: null,
        latest_guidance: [],
      }),
    ]);

    await screen.findByText("verificado.es");
    const buttons = screen.getAllByRole("button", { name: /Comprobar ahora/ });
    expect(buttons[0]).toBeEnabled();
    expect(buttons[1]).toBeDisabled();

    server.use(
      http.post("*/api/v1/email-posture/domains/:assetId/check", () =>
        HttpResponse.json(
          { detail: "Espera unos minutos antes de volver a comprobar este dominio." },
          { status: 429, headers: { "Retry-After": "600" } },
        ),
      ),
    );
    fireEvent.click(buttons[0]!);
    expect(await screen.findByRole("alert")).toHaveTextContent(
      /Espera unos minutos antes de volver a comprobar este dominio/,
    );
  });

  it("hides write actions for viewer role", async () => {
    setup([makeDomainSummary()], "viewer");
    await screen.findByText("ejemplo-pyme.es");
    expect(screen.queryByRole("button", { name: /Comprobar ahora/ })).not.toBeInTheDocument();
  });
});
