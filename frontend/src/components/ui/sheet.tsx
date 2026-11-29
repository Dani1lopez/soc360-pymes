import { useId, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useModalFocus } from "@/lib/use-modal-focus";

type SheetProps = {
  open: boolean;
  onClose: () => void;
  title: ReactNode;
  description?: ReactNode;
  /** Controles fijos al pie, fuera del área con scroll. */
  footer?: ReactNode;
  children: ReactNode;
};

/**
 * Panel lateral modal para revisar un registro sin abandonar la tabla: la
 * página de debajo no se desmonta, así que conserva filtros y paginación.
 */
export function Sheet({ open, onClose, title, description, footer, children }: SheetProps) {
  const titleId = useId();
  const descriptionId = useId();
  const { containerRef, onKeyDown } = useModalFocus(open, onClose);
  if (!open) return null;

  return createPortal(
    <div className="fixed inset-0 z-40">
      <div
        aria-hidden="true"
        data-testid="sheet-backdrop"
        className="absolute inset-0 bg-background/70 backdrop-blur-sm"
        onClick={onClose}
      />
      <div
        ref={containerRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        aria-describedby={description === undefined ? undefined : descriptionId}
        tabIndex={-1}
        onKeyDown={onKeyDown}
        className="absolute inset-y-0 right-0 flex w-full max-w-xl flex-col border-l border-border bg-card shadow-2xl outline-none motion-safe:animate-sheet-in"
      >
        <header className="flex items-start gap-3 border-b border-border px-5 py-4">
          <div className="min-w-0 flex-1 space-y-1">
            <h2 id={titleId} className="text-base font-semibold break-words">
              {title}
            </h2>
            {description !== undefined && (
              <p id={descriptionId} className="font-mono text-xs text-muted-foreground">
                {description}
              </p>
            )}
          </div>
          <Button variant="ghost" size="icon" aria-label="Cerrar panel" onClick={onClose}>
            <X aria-hidden="true" />
          </Button>
        </header>
        <div className="flex-1 space-y-5 overflow-y-auto px-5 py-5">{children}</div>
        {footer !== undefined && (
          <footer className="flex flex-wrap items-center gap-2 border-t border-border px-5 py-3">
            {footer}
          </footer>
        )}
      </div>
    </div>,
    document.body,
  );
}
