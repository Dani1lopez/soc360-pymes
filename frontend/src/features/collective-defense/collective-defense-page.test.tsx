import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { CollectiveDefensePage } from "./collective-defense-page";

vi.mock("./api", () => ({
  fetchLookalikes: vi.fn().mockResolvedValue({ items: [], total: 0, limit: 25, offset: 0 }),
  fetchVerifiedIbans: vi.fn().mockResolvedValue({ items: [], total: 0 }),
  fetchIndicators: vi.fn().mockResolvedValue({ items: [], total: 0, limit: 25, offset: 0 }),
  checkInvoice: vi.fn(),
  createVerifiedIban: vi.fn(),
  retireVerifiedIban: vi.fn(),
  updateLookalikeStatus: vi.fn(),
  createIndicator: vi.fn(),
  disputeIndicator: vi.fn(),
}));

describe("CollectiveDefensePage", () => {
  it("renders invoice check form and tabs in plain Spanish without forbidden wording", () => {
    const qc = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    const { container } = render(
      <QueryClientProvider client={qc}>
        <CollectiveDefensePage />
      </QueryClientProvider>,
    );

    expect(screen.getByRole("heading", { name: /defensa colectiva/i })).toBeInTheDocument();
    expect(
      screen.getAllByRole("button", { name: /comprobar factura/i }).length,
    ).toBeGreaterThanOrEqual(2);
    expect(screen.getByRole("button", { name: /dominios parecidos/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /mis iban verificados/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /indicadores sospechosos/i })).toBeInTheDocument();
    // Invariant 5: never use the word "fraudulento"
    expect(container.textContent?.toLowerCase()).not.toContain("fraudulent");
  });
});
