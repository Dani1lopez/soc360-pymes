import { describe, expect, it } from "vitest";
import { describeCron } from "./cron";

describe("describeCron", () => {
  it.each([
    ["0 2 * * *", "Cada día a las 02:00"],
    ["30 14 * * 1", "Cada lunes a las 14:30"],
    ["0 2 * * 0", "Cada domingo a las 02:00"],
    ["0 2 * * 7", "Cada domingo a las 02:00"],
    ["0 8 * * 1-5", "De lunes a viernes a las 08:00"],
    ["15 3 1 * *", "El día 1 de cada mes a las 03:15"],
    ["5 * * * *", "Cada hora, en el minuto 5"],
    ["  0   2 * * *  ", "Cada día a las 02:00"],
  ])("describes %j", (expression, text) => {
    expect(describeCron(expression)).toBe(text);
  });

  it.each(["", "*/5 * * * *", "0 2 * * mon", "61 2 * * *", "0 24 * * *", "0 2 * 1 *", "0 2"])(
    "returns null for %j",
    (expression) => {
      expect(describeCron(expression)).toBeNull();
    },
  );
});
