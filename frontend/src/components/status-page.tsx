import { Link } from "@tanstack/react-router";
import { ArrowLeft } from "lucide-react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

type StatusPageProps = {
  /** Short code above the title, e.g. "Error 404". */
  code: string;
  title: string;
  message: string;
  linkLabel?: string;
  /**
   * `main` when the page renders on its own (outside the shell), `section` when
   * it renders inside the shell, which already owns the `main` landmark.
   */
  standalone?: boolean;
};

/** Full-page status message (not found, forbidden) with a single way back. */
export function StatusPage({
  code,
  title,
  message,
  linkLabel = "Volver al panel",
  standalone = false,
}: StatusPageProps) {
  const Tag = standalone ? "main" : "section";
  return (
    <Tag
      className={cn(
        "flex items-center justify-center px-6 py-16",
        standalone ? "min-h-screen bg-background text-foreground" : "min-h-[60vh]",
      )}
    >
      <div className="max-w-md text-center">
        <p className="font-mono text-xs tracking-[0.2em] text-primary uppercase">{code}</p>
        <h1 className="mt-3 text-2xl font-semibold tracking-tight">{title}</h1>
        <p className="mt-2 text-muted-foreground">{message}</p>
        <Button asChild className="mt-6">
          <Link to="/app">
            <ArrowLeft aria-hidden="true" />
            {linkLabel}
          </Link>
        </Button>
      </div>
    </Tag>
  );
}

export function NotFoundPage() {
  return (
    <StatusPage
      standalone
      code="Error 404"
      title="Página no encontrada"
      message="La dirección no existe o ha cambiado. Comprueba el enlace o vuelve al panel."
    />
  );
}
