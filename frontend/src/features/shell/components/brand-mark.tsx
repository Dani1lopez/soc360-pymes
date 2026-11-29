import { ShieldCheck } from "lucide-react";
import { cn } from "@/lib/utils";

export function BrandMark({ className }: { className?: string }) {
  return (
    <span className={cn("flex items-center gap-2.5", className)}>
      <span className="grid size-8 place-items-center rounded-md border border-primary/40 bg-primary/10 text-primary">
        <ShieldCheck aria-hidden="true" className="size-4.5" />
      </span>
      <span className="flex flex-col leading-none">
        <span className="text-[0.95rem] font-semibold tracking-tight">SOC360</span>
        <span className="mt-1 font-mono text-[0.65rem] uppercase tracking-[0.18em] text-muted-foreground">
          PyMEs
        </span>
      </span>
    </span>
  );
}
