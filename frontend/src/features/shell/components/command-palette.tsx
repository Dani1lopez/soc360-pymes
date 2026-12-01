import { useEffect, useId, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useNavigate } from "@tanstack/react-router";
import { CornerDownLeft, Search, ShieldAlert, Server, type LucideIcon } from "lucide-react";
import { Button } from "@/components/ui/button";
import { assetTypeLabel, useAssetSearch } from "@/features/assets";
import { useCurrentUser } from "@/features/auth";
import { useVulnerabilitySearch } from "@/features/vulnerabilities";
import { useDebouncedValue } from "@/lib/use-debounced-value";
import { cn } from "@/lib/utils";
import { useModalFocus } from "@/lib/use-modal-focus";
import { filterCommands, isPaletteShortcut, isSearchable } from "../lib/commands";
import { navigationFor } from "../lib/navigation";

/** Espera tras la última tecla antes de preguntar al servidor. */
const SEARCH_DELAY_MS = 250;

type Entry = {
  id: string;
  group: string;
  label: string;
  detail?: string;
  icon: LucideIcon;
  run: () => void;
};

const IS_MAC = typeof navigator !== "undefined" && /Mac|iPhone|iPad/.test(navigator.platform);

/**
 * Paleta `Cmd+K` / `Ctrl+K`: busca activos (por valor) y hallazgos (por título o
 * CVE) en el servidor y salta a cualquier sección permitida para el rol.
 * Patrón combobox + listbox del APG de WAI-ARIA.
 */
export function CommandPalette() {
  const [open, setOpen] = useState(false);

  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      if (!isPaletteShortcut(event)) return;
      event.preventDefault();
      setOpen((current) => !current);
    }
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, []);

  return (
    <>
      <Button
        variant="outline"
        size="sm"
        aria-haspopup="dialog"
        aria-keyshortcuts={IS_MAC ? "Meta+K" : "Control+K"}
        className="text-muted-foreground"
        onClick={() => setOpen(true)}
      >
        <Search aria-hidden="true" />
        <span className="sr-only sm:not-sr-only">Buscar</span>
        <kbd
          aria-hidden="true"
          className="hidden rounded border border-border px-1 font-mono text-[0.65rem] sm:inline"
        >
          {IS_MAC ? "⌘K" : "Ctrl K"}
        </kbd>
      </Button>
      {open && <PaletteDialog onClose={() => setOpen(false)} />}
    </>
  );
}

function PaletteDialog({ onClose }: { onClose: () => void }) {
  const navigate = useNavigate();
  const { data: user } = useCurrentUser();
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);
  const { containerRef, onKeyDown } = useModalFocus(true, onClose, inputRef);
  const titleId = useId();
  const listId = useId();

  const sections = user
    ? navigationFor(user).map((item) => ({ ...item, id: `nav:${item.to}`, group: "Ir a" }))
    : [];
  const text = query.trim();
  const debounced = useDebouncedValue(text, SEARCH_DELAY_MS);
  const searching = isSearchable(debounced);
  const assets = useAssetSearch(debounced, searching);
  const vulnerabilities = useVulnerabilitySearch(debounced, searching);
  // Pendiente mientras se escribe (aún sin enviar) o mientras responde el servidor.
  const pending =
    isSearchable(text) && (text !== debounced || assets.isFetching || vulnerabilities.isFetching);
  const failed = searching && (assets.isError || vulnerabilities.isError);

  function go(action: () => Promise<void>) {
    onClose();
    void action();
  }

  const results: Entry[] = [
    ...filterCommands(sections, query).map((item) => ({
      id: item.id,
      group: item.group,
      label: item.label,
      icon: item.icon,
      run: () => go(() => navigate({ to: item.to })),
    })),
    ...(searching && text === debounced ? (assets.data?.items ?? []) : []).map((asset) => ({
      id: `asset:${asset.id}`,
      group: "Activos",
      label: asset.value,
      detail: assetTypeLabel(asset.type),
      icon: Server,
      run: () => go(() => navigate({ to: "/app/assets", search: { asset: asset.id } })),
    })),
    ...(searching && text === debounced ? (vulnerabilities.data?.items ?? []) : []).map(
      (vulnerability) => ({
        id: `vulnerability:${vulnerability.id}`,
        group: "Hallazgos",
        label: vulnerability.title,
        detail: vulnerability.cve_id ?? undefined,
        icon: ShieldAlert,
        run: () =>
          go(() => navigate({ to: "/app/vulnerabilities/$id", params: { id: vulnerability.id } })),
      }),
    ),
  ];
  const activeIndex = Math.min(active, Math.max(results.length - 1, 0));
  const activeItem = results[activeIndex];
  const optionId = (index: number) => `${listId}-${index}`;

  function run(item: Entry | undefined) {
    item?.run();
  }

  function onInputKeyDown(event: React.KeyboardEvent<HTMLInputElement>) {
    if (results.length === 0) return;
    if (event.key === "ArrowDown") {
      event.preventDefault();
      setActive((activeIndex + 1) % results.length);
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      setActive((activeIndex - 1 + results.length) % results.length);
    } else if (event.key === "Enter") {
      event.preventDefault();
      run(activeItem);
    }
  }

  return createPortal(
    <div className="fixed inset-0 z-50 flex items-start justify-center px-4 pt-[12vh]">
      <div
        aria-hidden="true"
        className="absolute inset-0 bg-background/70 backdrop-blur-sm"
        onClick={onClose}
      />
      <div
        ref={containerRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        onKeyDown={onKeyDown}
        className="relative w-full max-w-lg overflow-hidden rounded-lg border border-border bg-card shadow-2xl"
      >
        <h2 id={titleId} className="sr-only">
          Paleta de comandos
        </h2>
        <div className="flex items-center gap-2 border-b border-border px-4">
          <Search aria-hidden="true" className="size-4 shrink-0 text-muted-foreground" />
          <input
            ref={inputRef}
            role="combobox"
            aria-label="Buscar comando"
            aria-expanded="true"
            aria-controls={listId}
            aria-autocomplete="list"
            aria-activedescendant={activeItem === undefined ? undefined : optionId(activeIndex)}
            placeholder="Buscar activos, hallazgos o secciones…"
            autoComplete="off"
            spellCheck={false}
            className="h-12 flex-1 bg-transparent text-sm outline-none placeholder:text-muted-foreground"
            value={query}
            onChange={(event) => {
              setQuery(event.target.value);
              setActive(0);
            }}
            onKeyDown={onInputKeyDown}
          />
          <kbd className="rounded border border-border px-1.5 font-mono text-[0.65rem] text-muted-foreground">
            Esc
          </kbd>
        </div>
        <ul
          id={listId}
          role="listbox"
          aria-label="Comandos"
          className="max-h-80 overflow-y-auto p-2"
        >
          {results.map((item, index) => (
            <PaletteOption
              key={item.id}
              item={item}
              id={optionId(index)}
              heading={index === 0 || results[index - 1]?.group !== item.group}
              selected={index === activeIndex}
              onHover={() => setActive(index)}
            />
          ))}
          {pending && (
            <li role="presentation" className="px-2 py-3 text-center text-sm text-muted-foreground">
              Buscando…
            </li>
          )}
          {failed && !pending && (
            <li role="presentation" className="px-2 py-3 text-center text-sm text-destructive">
              No se pudo buscar en activos y hallazgos.
            </li>
          )}
          {results.length === 0 && !pending && !failed && (
            <li role="presentation" className="px-2 py-6 text-center text-sm text-muted-foreground">
              Sin resultados.
            </li>
          )}
        </ul>
      </div>
    </div>,
    document.body,
  );
}

function PaletteOption({
  item,
  id,
  heading,
  selected,
  onHover,
}: {
  item: Entry;
  id: string;
  heading: boolean;
  selected: boolean;
  onHover: () => void;
}) {
  return (
    <>
      {heading && (
        <li
          role="presentation"
          className="px-2 pt-2 pb-2 font-mono text-[0.65rem] tracking-[0.18em] text-muted-foreground uppercase first:pt-1"
        >
          {item.group}
        </li>
      )}
      <li
        id={id}
        role="option"
        aria-selected={selected}
        className={cn(
          "flex cursor-pointer items-center gap-3 rounded-md px-2 py-2 text-sm",
          selected
            ? "bg-accent text-accent-foreground"
            : "text-muted-foreground hover:bg-accent/60",
        )}
        onMouseMove={onHover}
        onClick={item.run}
      >
        <item.icon aria-hidden="true" className="size-4 shrink-0" />
        <span className="min-w-0 flex-1 truncate">{item.label}</span>
        {item.detail !== undefined && (
          <span className="shrink-0 font-mono text-[0.7rem] text-muted-foreground">
            {item.detail}
          </span>
        )}
        {selected && (
          <CornerDownLeft aria-hidden="true" className="size-3.5 text-muted-foreground" />
        )}
      </li>
    </>
  );
}
