import { fireEvent, screen, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { server } from "@/test/msw";
import { renderWithQueryClient } from "@/test/render";
import { RemediationTab } from "./remediation-tab";

describe("RemediationTab", () => {
  it("renders SLA metrics, MTTR, and lets customer dispute an exclusion", async () => {
    let disputeBody: unknown = null;

    server.use(
      http.get("/api/v1/remediation/relationships/rel-1/agreements", () =>
        HttpResponse.json({
          items: [
            {
              id: "ag-1",
              relationship_id: "rel-1",
              supplier_tenant_id: "sup-1",
              customer_tenant_id: "cus-1",
              proposed_by_tenant_id: "cus-1",
              accepted_by_tenant_id: "sup-1",
              rules: [{ match: "kev", days: 14 }],
              effective_from: "2026-01-01T00:00:00Z",
              status: "active",
              created_at: "2026-01-01T00:00:00Z",
              accepted_at: "2026-01-01T01:00:00Z",
            },
          ],
        }),
      ),
      http.get("/api/v1/remediation/relationships/rel-1/metrics", () =>
        HttpResponse.json({
          relationship_id: "rel-1",
          agreement_id: "ag-1",
          has_sufficient_data: true,
          status_label: "ok",
          fixed_in_sla: 3,
          fixed_out_of_sla: 1,
          open_in_sla: 2,
          open_overdue: 0,
          excluded_count: 1,
          overall_mttr_days: 6.5,
          mttr_by_category: { kev: 4.0, critical: 9.0 },
          excluded_items: [
            {
              exclusion_id: "excl-1",
              category: "critical",
              status: "accepted_risk",
              reason: "Mitigado con WAF",
              disputed: false,
              dispute_comment: null,
              dispute_created_at: null,
            },
          ],
          computed_at: "2026-01-10T00:00:00Z",
        }),
      ),
      http.post(
        "/api/v1/remediation/relationships/rel-1/exclusions/excl-1/dispute",
        async ({ request }) => {
          disputeBody = await request.json();
          return HttpResponse.json(
            {
              id: "disp-1",
              relationship_id: "rel-1",
              exclusion_id: "excl-1",
              status: "disputed",
              comment: "Falta evidencia del WAF",
              created_at: "2026-01-10T01:00:00Z",
            },
            { status: 201 },
          );
        },
      ),
    );

    renderWithQueryClient(<RemediationTab relationshipId="rel-1" />);

    expect(await screen.findByText("6.5 días")).toBeInTheDocument();
    expect(screen.getByText(/excluida por el proveedor: Mitigado con WAF/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /en desacuerdo/i }));
    fireEvent.change(screen.getByLabelText(/comentario de desacuerdo/i), {
      target: { value: "Falta evidencia del WAF" },
    });
    fireEvent.click(screen.getByRole("button", { name: /enviar desacuerdo/i }));

    await waitFor(() => {
      expect(disputeBody).toEqual({ comment: "Falta evidencia del WAF" });
    });
  });

  it("renders 'sin datos suficientes' when scans are missing", async () => {
    server.use(
      http.get("/api/v1/remediation/relationships/rel-1/agreements", () =>
        HttpResponse.json({ items: [] }),
      ),
      http.get("/api/v1/remediation/relationships/rel-1/metrics", () =>
        HttpResponse.json({
          relationship_id: "rel-1",
          agreement_id: null,
          has_sufficient_data: false,
          status_label: "sin datos suficientes",
          fixed_in_sla: 0,
          fixed_out_of_sla: 0,
          open_in_sla: 0,
          open_overdue: 0,
          excluded_count: 0,
          overall_mttr_days: null,
          mttr_by_category: {},
          excluded_items: [],
          computed_at: null,
        }),
      ),
    );

    renderWithQueryClient(<RemediationTab relationshipId="rel-1" />);
    expect(await screen.findByText(/sin datos suficientes/i)).toBeInTheDocument();
  });
});
