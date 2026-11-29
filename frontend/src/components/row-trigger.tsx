import type { ComponentProps } from "react";
import { cn } from "@/lib/utils";

/** Texto de una fila que abre su panel de detalle sin salir de la tabla. */
export function RowTrigger({ className, ...props }: ComponentProps<"button">) {
  return (
    <button
      type="button"
      aria-haspopup="dialog"
      className={cn(
        "cursor-pointer rounded-sm text-left text-primary hover:underline focus-visible:ring-2 focus-visible:ring-ring/60 focus-visible:outline-none",
        className,
      )}
      {...props}
    />
  );
}
