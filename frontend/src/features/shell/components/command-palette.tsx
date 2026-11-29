import { useEffect, useId, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useNavigate } from "@tanstack/react-router";
import { CornerDownLeft, Search } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useCurrentUser } from "@/features/auth";
import { cn } from "@/lib/utils";
import { useModalFocus } from "@/lib/use-modal-focus";
import { filterCommands, isPaletteShortcut } from "../lib/commands";
import { navigationFor } from "../lib/navigation";

const IS_MAC = typeof navigator !== "undefined" && /Mac|iPhone|iPad/.test(navigator.platform);

/**
 * Paleta `Cmd+K` / `Ctrl+K`: salta a cualquier sección permitida para el rol
 * sin pasar por la barra lateral. Patrón combobox + listbox del APG de WAI-ARIA.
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

  const items = user
    ? navigationFor(user).map((item) => ({
        ...item,
        id: `nav:${item.to}`,
        group: "Ir a",
      }))
    : [];
  const results = filterCommands(items, query);
  const activeIndex = Math.min(active, Math.max(results.length - 1, 0));
  const activeItem = results[activeIndex];
  const optionId = (index: number) => `${listId}-${index}`;

  function run(item: (typeof results)[number] | undefined) {
    if (item === undefined) return;
    onClose();
    void navigate({ to: item.to });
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
            placeholder="Ir a una sección…"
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
          {results.length > 0 && (
            <li
              role="presentation"
              className="px-2 pt-1 pb-2 font-mono text-[0.65rem] tracking-[0.18em] text-muted-foreground uppercase"
            >
              Ir a
            </li>
          )}
          {results.map((item, index) => (
            <li
              key={item.id}
              id={optionId(index)}
              role="option"
              aria-selected={index === activeIndex}
              className={cn(
                "flex cursor-pointer items-center gap-3 rounded-md px-2 py-2 text-sm",
                index === activeIndex
                  ? "bg-accent text-accent-foreground"
                  : "text-muted-foreground hover:bg-accent/60",
              )}
              onMouseMove={() => setActive(index)}
              onClick={() => run(item)}
            >
              <item.icon aria-hidden="true" className="size-4 shrink-0" />
              <span className="flex-1">{item.label}</span>
              {index === activeIndex && (
                <CornerDownLeft aria-hidden="true" className="size-3.5 text-muted-foreground" />
              )}
            </li>
          ))}
          {results.length === 0 && (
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
