import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { Table, TableActions, TableBody, TableCell, TableRow } from "./table";

const originals = {
  scrollWidth: Object.getOwnPropertyDescriptor(HTMLElement.prototype, "scrollWidth"),
  clientWidth: Object.getOwnPropertyDescriptor(HTMLElement.prototype, "clientWidth"),
};

function setWidths(scrollWidth: number, clientWidth: number) {
  Object.defineProperty(HTMLElement.prototype, "scrollWidth", {
    configurable: true,
    get: () => scrollWidth,
  });
  Object.defineProperty(HTMLElement.prototype, "clientWidth", {
    configurable: true,
    get: () => clientWidth,
  });
}

afterEach(() => {
  for (const [key, descriptor] of Object.entries(originals)) {
    if (descriptor) Object.defineProperty(HTMLElement.prototype, key, descriptor);
  }
});

function renderTable() {
  return render(
    <Table>
      <TableBody>
        <TableRow>
          <TableCell>Celda</TableCell>
        </TableRow>
      </TableBody>
    </Table>,
  );
}

describe("Table", () => {
  it("adds no scroll cue when the table fits", () => {
    setWidths(390, 390);
    renderTable();
    expect(screen.queryByRole("region")).not.toBeInTheDocument();
    expect(screen.queryByText("Desliza para ver más columnas")).not.toBeInTheDocument();
  });

  it("marks an overflowing table as a focusable scroll region with a hint", () => {
    setWidths(900, 390);
    renderTable();
    const region = screen.getByRole("region", { name: "Tabla con desplazamiento horizontal" });
    expect(region).toHaveAttribute("tabindex", "0");
    expect(region).toContainElement(screen.getByRole("table"));
    expect(screen.getByText("Desliza para ver más columnas")).toBeInTheDocument();
    expect(region.parentElement).toHaveAttribute("data-overflow", "end");
  });

  it("moves the fade to the start once scrolled to the end", () => {
    setWidths(900, 390);
    renderTable();
    const region = screen.getByRole("region", { name: "Tabla con desplazamiento horizontal" });
    region.scrollLeft = 510;
    fireEvent.scroll(region);
    expect(region.parentElement).toHaveAttribute("data-overflow", "start");
  });
});

describe("TableActions", () => {
  it("keeps row actions on a single line so rows share one height", () => {
    render(
      <TableActions>
        <button type="button">Editar</button>
        <button type="button">Eliminar</button>
      </TableActions>,
    );
    const group = screen.getByRole("button", { name: "Editar" }).parentElement;
    expect(group).toHaveClass("flex-nowrap", "whitespace-nowrap");
    expect(group).not.toHaveClass("flex-wrap");
  });
});
