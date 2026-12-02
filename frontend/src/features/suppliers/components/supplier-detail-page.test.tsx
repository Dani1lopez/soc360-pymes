import { screen } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it, vi } from "vitest";
import { makeSharedProfileItem, makeSupplierProfile } from "@/test/fixtures/sharing";
import { server } from "@/test/msw";
import { renderWithQueryClient } from "@/test/render";
import { SupplierDetailPage } from "./supplier-detail-page";

vi.mock("@tanstack/react-router", () => ({
  Link: ({
    to,
    search,
    children,
    className,
  }: {
    to?: string;
    search?: Record<string, string | undefined>;
    children: React.ReactNode;
    className?: string;
  }) => {
    const qs = search
      ? new URLSearchParams(
          Object.entries(search).filter((entry): entry is [string, string] => Boolean(entry[1])),
        ).toString()
      : "";
    const href = `${to ?? "/app/proveedores"}${qs ? `?${qs}` : ""}`;
    return (
      <a href={href} className={className}>
        {children}
      </a>
    );
  },
}));

describe("SupplierDetailPage", () => {
  it("renders empty evidence state without calling supplier insecure", async () => {
    server.use(
      http.get("/api/v1/suppliers/rel-1/profile", () =>
        HttpResponse.json(makeSupplierProfile({ items: [] })),
      ),
    );

    renderWithQueryClient(<SupplierDetailPage relationshipId="rel-1" />);
    expect(await screen.findByText(/aún no ha compartido evidencias/i)).toBeInTheDocument();
  });

  it("renders shared evidence items with status text and /verificar link", async () => {
    const hash = "b".repeat(64);
    server.use(
      http.get("/api/v1/suppliers/rel-1/profile", () =>
        HttpResponse.json(
          makeSupplierProfile({
            items: [
              makeSharedProfileItem({
                id: "item-1",
                scope: "email_posture",
                record_hash: hash,
                is_expired: false,
                status_label: "vigente",
              }),
              makeSharedProfileItem({
                id: "item-2",
                scope: "kev_exposure",
                record_hash: null,
                is_expired: true,
                status_label: "caducada",
              }),
            ],
          }),
        ),
      ),
    );

    renderWithQueryClient(<SupplierDetailPage relationshipId="rel-1" />);
    expect(await screen.findByText(/postura de correo/i)).toBeInTheDocument();
    expect(screen.getByText("vigente")).toBeInTheDocument();
    expect(screen.getByText("Caducada")).toBeInTheDocument();
    const verifyLink = screen.getByRole("link", { name: /^verificar$/i });
    expect(verifyLink).toHaveAttribute("href", `/verificar?hash=${hash}`);
  });
});
