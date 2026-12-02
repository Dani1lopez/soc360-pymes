import { fireEvent, screen, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, test } from "vitest";
import { server } from "@/test/msw";
import { renderWithQueryClient } from "@/test/render";
import { IncidentsPage } from "./incidents-page";

describe("IncidentsPage", () => {
  test("admin can declare an incident after confirmation and view orientative deadlines", async () => {
    let postBody: unknown = null;
    server.use(
      http.get("*/api/v1/incidents", () =>
        HttpResponse.json({
          items: [
            {
              id: "inc-1",
              category: "data_breach",
              affects_personal_data: true,
              chile_applies: false,
              summary_for_customers: "Acceso indebido contenido en entorno de correo.",
              status: "open",
              declared_at: "2026-12-02T10:00:00Z",
              closed_at: null,
              closed_reason: null,
              deadlines: [
                {
                  key: "rgpd_aepd_72h",
                  framework: "RGPD",
                  title: "RGPD art. 33 — Notificación orientativa a la AEPD (72 h)",
                  due_at: "2026-12-05T10:00:00Z",
                  remaining_seconds: 250000,
                  is_overdue: false,
                  informational_note: "Plazo orientativo.",
                  source_url: "https://www.aepd.es/",
                },
              ],
            },
          ],
          total: 1,
          limit: 20,
          offset: 0,
        }),
      ),
      http.post("*/api/v1/incidents", async ({ request }) => {
        postBody = await request.json();
        return HttpResponse.json(
          {
            id: "inc-2",
            category: "data_breach",
            affects_personal_data: true,
            chile_applies: false,
            summary_for_customers: "Brecha verificada y contenida sin afectación adicional.",
            status: "open",
            declared_at: "2026-12-02T11:00:00Z",
            closed_at: null,
            closed_reason: null,
            deadlines: [],
          },
          { status: 201 },
        );
      }),
    );

    renderWithQueryClient(<IncidentsPage canManage />);

    expect(
      await screen.findByText(/RGPD art\. 33 — Notificación orientativa a la AEPD/i),
    ).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Resumen para clientes"), {
      target: { value: "Brecha verificada y contenida sin afectación adicional." },
    });
    fireEvent.click(
      screen.getByRole("button", { name: /Declarar incidente y avisar a clientes/i }),
    );

    expect(screen.getByRole("alertdialog")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Confirmar y notificar/i }));

    await waitFor(() => expect(postBody).not.toBeNull());
  });

  test("viewer does not see declare or close incident controls", async () => {
    server.use(
      http.get("*/api/v1/incidents", () =>
        HttpResponse.json({ items: [], total: 0, limit: 20, offset: 0 }),
      ),
    );

    renderWithQueryClient(<IncidentsPage canManage={false} />);
    expect(await screen.findByText("Sin incidentes declarados")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Declarar incidente/i })).not.toBeInTheDocument();
  });
});
