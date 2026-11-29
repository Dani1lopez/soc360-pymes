import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { LinkifiedText } from "./linkified-text";

describe("LinkifiedText", () => {
  it("turns http and https URLs into external links and keeps the rest as text", () => {
    const { container } = render(
      <LinkifiedText
        text={"Ver https://nvd.nist.gov/vuln/detail/CVE-2024-1, y http://example.com/a."}
      />,
    );
    const links = screen.getAllByRole("link");
    expect(links.map((link) => link.getAttribute("href"))).toEqual([
      "https://nvd.nist.gov/vuln/detail/CVE-2024-1",
      "http://example.com/a",
    ]);
    for (const link of links) {
      expect(link).toHaveAttribute("target", "_blank");
      expect(link).toHaveAttribute("rel", "noopener noreferrer");
    }
    expect(container).toHaveTextContent(
      "Ver https://nvd.nist.gov/vuln/detail/CVE-2024-1, y http://example.com/a.",
    );
  });

  it("never links other schemes", () => {
    render(<LinkifiedText text="javascript:alert(1) ftp://example.com data:text/html,x" />);
    expect(screen.queryByRole("link")).not.toBeInTheDocument();
  });

  it("keeps line breaks of the original text", () => {
    const { container } = render(<LinkifiedText text={"uno\ndos"} />);
    expect(container.firstElementChild).toHaveClass("whitespace-pre-line");
  });
});
