import { render, screen } from "@testing-library/react";
import { expect, test } from "vitest";
import { PageHeader } from "./page-header";

test("renders title with optional eyebrow, description and actions", () => {
  render(
    <PageHeader
      eyebrow="Operaciones"
      title="Vulnerabilidades"
      description="Prioriza hallazgos abiertos por severidad."
      actions={<button type="button">Exportar</button>}
    />,
  );

  expect(screen.getByRole("heading", { level: 1, name: "Vulnerabilidades" })).toBeInTheDocument();
  expect(screen.getByText("Operaciones")).toBeInTheDocument();
  expect(screen.getByText("Prioriza hallazgos abiertos por severidad.")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Exportar" })).toBeInTheDocument();
});

test("omits optional eyebrow, description and actions when absent", () => {
  const { container } = render(<PageHeader title="Resumen" />);

  expect(screen.getByRole("heading", { level: 1, name: "Resumen" })).toBeInTheDocument();
  expect(container.querySelector("p")).not.toBeInTheDocument();
});
