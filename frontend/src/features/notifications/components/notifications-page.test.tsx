import { fireEvent, screen, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, test } from "vitest";
import { server } from "@/test/msw";
import { renderWithQueryClient } from "@/test/render";
import { NotificationsPage } from "./notifications-page";

describe("NotificationsPage", () => {
  test("renders notifications list and marks one as read", async () => {
    let readCalled = false;
    server.use(
      http.get("*/api/v1/notifications", () =>
        HttpResponse.json({
          items: [
            {
              id: "n-1",
              kind: "kev_exposure",
              title: "Aviso de exposición KEV en Proveedor Demo",
              body: "Proveedor Demo: 1 vulnerabilidad explotada activamente (CVE-2026-90001) sin corregir.",
              link: "/app/proveedores/1",
              created_at: "2026-12-02T10:00:00Z",
              read_at: null,
            },
          ],
          total: 1,
          unread_count: 1,
          limit: 20,
          offset: 0,
        }),
      ),
      http.post("*/api/v1/notifications/n-1/read", () => {
        readCalled = true;
        return HttpResponse.json({
          id: "n-1",
          kind: "kev_exposure",
          title: "Aviso de exposición KEV en Proveedor Demo",
          body: "Proveedor Demo: 1 vulnerabilidad explotada activamente (CVE-2026-90001) sin corregir.",
          link: "/app/proveedores/1",
          created_at: "2026-12-02T10:00:00Z",
          read_at: "2026-12-02T10:05:00Z",
        });
      }),
    );

    renderWithQueryClient(<NotificationsPage />);
    expect(
      await screen.findByText("Aviso de exposición KEV en Proveedor Demo"),
    ).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Marcar leída/i }));
    await waitFor(() => expect(readCalled).toBe(true));
  });

  test("shows empty state when no notifications", async () => {
    server.use(
      http.get("*/api/v1/notifications", () =>
        HttpResponse.json({
          items: [],
          total: 0,
          unread_count: 0,
          limit: 20,
          offset: 0,
        }),
      ),
    );

    renderWithQueryClient(<NotificationsPage />);
    expect(await screen.findByText("Sin notificaciones")).toBeInTheDocument();
  });
});
