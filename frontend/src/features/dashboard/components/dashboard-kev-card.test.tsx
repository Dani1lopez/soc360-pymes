import { screen } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { currentUserQueryKey } from "@/features/auth";
import { makeUser } from "@/test/fixtures/auth";
import { makeDashboardSummary } from "@/test/fixtures/dashboard";
import { server } from "@/test/msw";
import { renderShell } from "@/test/render";
import { DashboardPage } from "./dashboard-page";

describe("DashboardPage actively exploited card (F02)", () => {
  it("renders actively exploited open metric card", async () => {
    const user = makeUser({ role: "admin" });
    server.use(
      http.get("/api/v1/users/me", () => HttpResponse.json(user)),
      http.get("/api/v1/dashboard/summary", () =>
        HttpResponse.json(
          makeDashboardSummary({
            actively_exploited_open: 4,
            threat_intel_updated_at: new Date().toISOString(),
          }),
        ),
      ),
    );

    renderShell(<DashboardPage />, currentUserQueryKey, user);
    expect(await screen.findByText("Explotadas activamente abiertas")).toBeInTheDocument();
    expect(screen.getByText("4")).toBeInTheDocument();
  });
});
