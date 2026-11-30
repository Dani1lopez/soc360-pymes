import type { ComponentProps } from "react";
import { useHorizontalOverflow } from "@/lib/use-horizontal-overflow";
import { cn } from "@/lib/utils";

/**
 * Cuando la tabla no cabe (móvil), el contenedor se vuelve una región
 * desplazable con foco de teclado, un degradado en el lado que esconde columnas
 * y un aviso de texto, para que nada quede oculto sin indicarlo.
 */
export function Table({ className, ...props }: ComponentProps<"table">) {
  const { ref, overflow } = useHorizontalOverflow<HTMLDivElement>();
  const scrollable = overflow.start || overflow.end;
  const side = overflow.start && overflow.end ? "both" : overflow.start ? "start" : "end";

  return (
    <div className="space-y-1.5">
      {scrollable && (
        <p className="text-right font-mono text-[11px] text-muted-foreground">
          Desliza para ver más columnas
        </p>
      )}
      <div
        className="relative rounded-lg border border-border bg-card"
        data-overflow={scrollable ? side : undefined}
      >
        <div
          ref={ref}
          className="w-full overflow-x-auto rounded-lg focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
          {...(scrollable
            ? {
                role: "region",
                "aria-label": "Tabla con desplazamiento horizontal",
                tabIndex: 0,
              }
            : {})}
        >
          <table className={cn("w-full caption-bottom text-sm", className)} {...props} />
        </div>
        <span
          aria-hidden="true"
          className={cn(
            "pointer-events-none absolute inset-y-0 left-0 w-8 rounded-l-lg bg-gradient-to-r from-card to-transparent transition-opacity",
            overflow.start ? "opacity-100" : "opacity-0",
          )}
        />
        <span
          aria-hidden="true"
          className={cn(
            "pointer-events-none absolute inset-y-0 right-0 w-8 rounded-r-lg bg-gradient-to-l from-card to-transparent transition-opacity",
            overflow.end ? "opacity-100" : "opacity-0",
          )}
        />
      </div>
    </div>
  );
}

/** Acciones de fila en una sola línea: todas las filas mantienen la misma altura. */
export function TableActions({ className, ...props }: ComponentProps<"div">) {
  return (
    <div
      className={cn("flex flex-nowrap items-center gap-2 whitespace-nowrap", className)}
      {...props}
    />
  );
}

export function TableHeader({ className, ...props }: ComponentProps<"thead">) {
  return (
    <thead
      className={cn("bg-muted/50 [&_tr]:border-b [&_tr]:hover:bg-transparent", className)}
      {...props}
    />
  );
}

export function TableBody({ className, ...props }: ComponentProps<"tbody">) {
  return <tbody className={cn("[&_tr:last-child]:border-0", className)} {...props} />;
}

export function TableRow({ className, ...props }: ComponentProps<"tr">) {
  return (
    <tr
      className={cn("border-b border-border/80 transition-colors hover:bg-muted/40", className)}
      {...props}
    />
  );
}

export function TableHead({ className, ...props }: ComponentProps<"th">) {
  return (
    <th
      scope="col"
      className={cn(
        "h-9 px-3.5 text-left align-middle font-mono text-[11px] font-medium tracking-[0.06em] text-muted-foreground uppercase",
        className,
      )}
      {...props}
    />
  );
}

type TableCellProps = ComponentProps<"td"> & {
  /** Dato técnico (IP, CVE, CVSS, fecha): mono, cifras tabulares y sin cortes. */
  data?: boolean;
};

export function TableCell({ className, data = false, ...props }: TableCellProps) {
  return (
    <td
      className={cn(
        "px-3.5 py-2.5 align-middle text-[13px]",
        data && "font-mono text-xs whitespace-nowrap",
        className,
      )}
      {...props}
    />
  );
}
