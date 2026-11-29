import { describe, expect, it } from "vitest";
import { filterCommands, isPaletteShortcut, type Command } from "./commands";

const commands: Command[] = [
  { id: "nav:/", label: "Panel", group: "Navegación", keywords: ["inicio", "dashboard"] },
  { id: "nav:/vulnerabilities", label: "Vulnerabilidades", group: "Navegación", keywords: [] },
  { id: "nav:/settings", label: "Configuración", group: "Navegación", keywords: ["ajustes"] },
];

describe("filterCommands", () => {
  it("returns every command for an empty or blank query", () => {
    expect(filterCommands(commands, "")).toEqual(commands);
    expect(filterCommands(commands, "   ")).toEqual(commands);
  });

  it("matches labels ignoring case and accents", () => {
    expect(filterCommands(commands, "CONFIGURACION").map((c) => c.id)).toEqual(["nav:/settings"]);
    expect(filterCommands(commands, "vuln").map((c) => c.id)).toEqual(["nav:/vulnerabilities"]);
  });

  it("matches keywords and requires every word", () => {
    expect(filterCommands(commands, "dashboard").map((c) => c.id)).toEqual(["nav:/"]);
    expect(filterCommands(commands, "panel ajustes")).toEqual([]);
  });

  it("ranks label prefix matches before other matches", () => {
    const ranked = filterCommands(
      [
        { id: "a", label: "Informes de activos", group: "Navegación", keywords: [] },
        { id: "b", label: "Activos", group: "Navegación", keywords: [] },
      ],
      "activos",
    );
    expect(ranked.map((c) => c.id)).toEqual(["b", "a"]);
  });
});

describe("isPaletteShortcut", () => {
  it.each([
    [{ key: "k", metaKey: true, ctrlKey: false, altKey: false }, true],
    [{ key: "K", metaKey: false, ctrlKey: true, altKey: false }, true],
    [{ key: "k", metaKey: false, ctrlKey: false, altKey: false }, false],
    [{ key: "k", metaKey: false, ctrlKey: true, altKey: true }, false],
    [{ key: "j", metaKey: true, ctrlKey: false, altKey: false }, false],
  ])("%o -> %s", (event, expected) => {
    expect(isPaletteShortcut(event)).toBe(expected);
  });
});
