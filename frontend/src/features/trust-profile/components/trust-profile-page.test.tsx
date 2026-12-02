import { fireEvent, screen, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { makeInvitation, makeRelationship, makeRelationshipList } from "@/test/fixtures/sharing";
import { server } from "@/test/msw";
import { renderWithQueryClient } from "@/test/render";
import { TrustProfilePage } from "./trust-profile-page";

describe("TrustProfilePage", () => {
  it("renders loading state before data resolves", () => {
    server.use(
      http.get("/api/v1/sharing/relationships", async () => {
        await new Promise(() => {});
      }),
    );

    renderWithQueryClient(<TrustProfilePage />);
    expect(screen.getByRole("status")).toHaveTextContent(/cargando relaciones/i);
  });

  it("renders empty state with actionable CTA", async () => {
    server.use(
      http.get("/api/v1/sharing/relationships", () => HttpResponse.json(makeRelationshipList([]))),
    );

    renderWithQueryClient(<TrustProfilePage />);
    expect(
      await screen.findByText(/todavía no compartes tu perfil con clientes/i),
    ).toBeInTheDocument();
  });

  it("renders error state on API failure", async () => {
    server.use(
      http.get("/api/v1/sharing/relationships", () =>
        HttpResponse.json({ detail: "Server error" }, { status: 500 }),
      ),
    );

    renderWithQueryClient(<TrustProfilePage />);
    expect(await screen.findByRole("alert")).toHaveTextContent(
      /no se pudo cargar tu lista de clientes/i,
    );
  });

  it("renders relationships and revokes after confirmation dialog", async () => {
    let revoked = false;
    const rel = makeRelationship({
      id: "rel-1",
      customer_tenant_id: "tenant-cliente-acme",
      status: "active",
    });

    server.use(
      http.get("/api/v1/sharing/relationships", ({ request }) => {
        expect(new URL(request.url).searchParams.get("role")).toBe("supplier");
        return HttpResponse.json(
          makeRelationshipList([revoked ? { ...rel, status: "revoked" } : rel]),
        );
      }),
      http.post("/api/v1/sharing/relationships/rel-1/revoke", () => {
        revoked = true;
        return HttpResponse.json({ ...rel, status: "revoked" });
      }),
    );

    renderWithQueryClient(<TrustProfilePage canManage />);

    expect(await screen.findByText("tenant-cliente-acme")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /^revocar$/i }));
    expect(screen.getByRole("alertdialog")).toBeInTheDocument();
    expect(screen.getByText(/dejará de ver tus evidencias compartidas/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /confirmar revocación/i }));

    await waitFor(() => {
      expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
    });
    expect(await screen.findByText("Revocada")).toBeInTheDocument();
  });

  it("shows one-time invitation token once and dismisses it", async () => {
    const inv = makeInvitation({ token: "soc360_one_time_token_xyz" });
    server.use(
      http.get("/api/v1/sharing/relationships", () => HttpResponse.json(makeRelationshipList([]))),
      http.post("/api/v1/sharing/invitations", () => HttpResponse.json(inv, { status: 201 })),
    );

    renderWithQueryClient(<TrustProfilePage canManage />);

    await screen.findByText(/todavía no compartes tu perfil/i);
    const buttons = screen.getAllByRole("button", { name: /compartir con un cliente/i });
    fireEvent.click(buttons[0]!);

    expect(await screen.findByText("soc360_one_time_token_xyz")).toBeInTheDocument();
    expect(screen.getByText(/se muestra una sola vez/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /cerrar/i }));
    expect(screen.queryByText("soc360_one_time_token_xyz")).not.toBeInTheDocument();
  });

  it("hides revoke and share controls when canManage is false", async () => {
    server.use(
      http.get("/api/v1/sharing/relationships", () =>
        HttpResponse.json(makeRelationshipList([makeRelationship()])),
      ),
    );

    renderWithQueryClient(<TrustProfilePage canManage={false} />);
    await screen.findByText("ten-cus-0000-0000-000000000001");
    expect(screen.queryByRole("button", { name: /revocar/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /compartir/i })).not.toBeInTheDocument();
  });
});
