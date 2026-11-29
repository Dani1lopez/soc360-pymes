import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { SectionCard } from "./section-card";

describe("SectionCard", () => {
  it("renders a region labelled by its level-2 heading", () => {
    render(
      <SectionCard
        title="Estado del hallazgo"
        description="Ajusta el cierre."
        actions={<button type="button">Acción</button>}
      >
        <p>Contenido</p>
      </SectionCard>,
    );
    const region = screen.getByRole("region", { name: "Estado del hallazgo" });
    expect(
      screen.getByRole("heading", { level: 2, name: "Estado del hallazgo" }),
    ).toBeInTheDocument();
    expect(region).toHaveTextContent("Ajusta el cierre.");
    expect(region).toContainElement(screen.getByRole("button", { name: "Acción" }));
    expect(region).toContainElement(screen.getByText("Contenido"));
  });

  it("uses the given heading id", () => {
    render(<SectionCard title="Seguridad" titleId="settings-security" />);
    expect(screen.getByRole("heading", { name: "Seguridad" })).toHaveAttribute(
      "id",
      "settings-security",
    );
    expect(screen.getByRole("region", { name: "Seguridad" })).toHaveAttribute(
      "aria-labelledby",
      "settings-security",
    );
  });
});
