const DAY_NAMES = ["domingo", "lunes", "martes", "miércoles", "jueves", "viernes", "sábado"];

function inRange(value: string, max: number): number | null {
  if (!/^\d{1,2}$/.test(value)) return null;
  const number = Number(value);
  return number <= max ? number : null;
}

function clock(hour: number, minute: number): string {
  return `${String(hour).padStart(2, "0")}:${String(minute).padStart(2, "0")}`;
}

/**
 * Lectura en castellano de las programaciones cron habituales. Devuelve null
 * cuando la expresión no es de una forma conocida: la interfaz muestra entonces
 * la ayuda de formato en lugar de inventar una traducción.
 */
export function describeCron(expression: string): string | null {
  const parts = expression.trim().split(/\s+/);
  if (parts.length !== 5) return null;
  const [minuteField, hourField, dayField, monthField, weekdayField] = parts as [
    string,
    string,
    string,
    string,
    string,
  ];
  const minute = inRange(minuteField, 59);
  if (minute === null || monthField !== "*") return null;

  if (hourField === "*") {
    return dayField === "*" && weekdayField === "*" ? `Cada hora, en el minuto ${minute}` : null;
  }
  const hour = inRange(hourField, 23);
  if (hour === null) return null;
  const at = `a las ${clock(hour, minute)}`;

  if (dayField === "*" && weekdayField === "*") return `Cada día ${at}`;
  if (dayField === "*" && weekdayField === "1-5") return `De lunes a viernes ${at}`;
  if (dayField === "*") {
    const weekday = inRange(weekdayField, 7);
    return weekday === null ? null : `Cada ${DAY_NAMES[weekday % 7]} ${at}`;
  }
  const day = inRange(dayField, 31);
  if (day === null || day === 0 || weekdayField !== "*") return null;
  return `El día ${day} de cada mes ${at}`;
}
