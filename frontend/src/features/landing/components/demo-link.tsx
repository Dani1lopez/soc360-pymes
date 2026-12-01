import { Link } from "@tanstack/react-router";
import type { ReactNode } from "react";

/** The single path into the product: the demo company inside the app. */
export function DemoLink({
  variant,
  children = "Probar la demo",
}: {
  variant: "stamp" | "plain";
  children?: ReactNode;
}) {
  return (
    <Link to="/app" className={variant === "stamp" ? "lp-stamp-button" : "lp-text-link"}>
      {children}
    </Link>
  );
}
