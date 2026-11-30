import { render, screen } from "@testing-library/react";
import { expect, test } from "vitest";
import type { Severity } from "@/api/schema";
import { SeverityBadge } from "./severity-badge";

test.each(["emergency", null, undefined])(
  "falls back to a neutral badge for an unexpected severity (%s)",
  (value) => {
    render(<SeverityBadge severity={value as unknown as Severity} />);
    const badge = screen.getByText("Desconocida");
    expect(badge).toHaveClass("bg-muted", "text-muted-foreground");
    expect(badge.querySelector(".lucide-circle-help")).toHaveAttribute("aria-hidden", "true");
  },
);
