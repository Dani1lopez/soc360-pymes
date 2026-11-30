export type Command = {
  id: string;
  label: string;
  group: string;
  keywords: readonly string[];
};

type ShortcutEvent = Pick<KeyboardEvent, "key" | "metaKey" | "ctrlKey" | "altKey">;

/** `Cmd+K` en macOS y `Ctrl+K` en el resto; con Alt es otro atajo. */
export function isPaletteShortcut(event: ShortcutEvent): boolean {
  return event.key.toLowerCase() === "k" && (event.metaKey || event.ctrlKey) && !event.altKey;
}

/** Mínimo de caracteres para buscar en el servidor: con uno solo hay demasiado ruido. */
export const MIN_SEARCH_LENGTH = 2;

export function isSearchable(text: string): boolean {
  return text.trim().length >= MIN_SEARCH_LENGTH;
}

function normalize(value: string): string {
  return value
    .normalize("NFD")
    .replace(/\p{Diacritic}/gu, "")
    .toLowerCase();
}

/**
 * Filtra por todas las palabras de la búsqueda (etiqueta o palabras clave, sin
 * distinguir mayúsculas ni tildes) y pone primero las etiquetas que empiezan
 * por la búsqueda. Sin búsqueda devuelve la lista tal cual.
 */
export function filterCommands<T extends Command>(commands: readonly T[], query: string): T[] {
  const needle = normalize(query.trim());
  if (needle === "") return [...commands];
  const words = needle.split(/\s+/);
  const scored = commands.flatMap((command, index) => {
    const label = normalize(command.label);
    const haystack = [label, ...command.keywords.map(normalize)].join(" ");
    if (!words.every((word) => haystack.includes(word))) return [];
    return [{ command, index, rank: label.startsWith(needle) ? 0 : 1 }];
  });
  scored.sort((a, b) => a.rank - b.rank || a.index - b.index);
  return scored.map((entry) => entry.command);
}
