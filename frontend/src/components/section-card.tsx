import { useId, type ReactNode } from "react";
import { cn } from "@/lib/utils";

type SectionCardProps = {
  title: ReactNode;
  /** Id del encabezado; por defecto uno generado. */
  titleId?: string;
  description?: ReactNode;
  icon?: ReactNode;
  /** Acciones alineadas a la derecha del encabezado. */
  actions?: ReactNode;
  className?: string;
  children?: ReactNode;
};

/**
 * Tarjeta con encabezado de sección (h2) ligado por `aria-labelledby`: el
 * bloque base de formularios, fichas y paneles de cada módulo.
 */
export function SectionCard({
  title,
  titleId,
  description,
  icon,
  actions,
  className,
  children,
}: SectionCardProps) {
  const generatedId = useId();
  const headingId = titleId ?? generatedId;
  return (
    <section
      aria-labelledby={headingId}
      className={cn("space-y-4 rounded-lg border border-border bg-card p-5 sm:p-6", className)}
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 space-y-1">
          <h2
            id={headingId}
            className="flex items-center gap-2 text-base font-semibold tracking-tight"
          >
            {icon}
            {title}
          </h2>
          {description !== undefined && (
            <p className="text-sm text-muted-foreground">{description}</p>
          )}
        </div>
        {actions !== undefined && <div className="flex flex-wrap gap-2">{actions}</div>}
      </div>
      {children}
    </section>
  );
}
