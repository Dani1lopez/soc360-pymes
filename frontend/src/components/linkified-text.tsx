import { cn } from "@/lib/utils";

// Solo http(s): cualquier otro esquema (javascript:, data:…) queda como texto.
const URL_PATTERN = /https?:\/\/[^\s<>"'`]+/g;
const TRAILING_PUNCTUATION = /[.,;:!?)\]]+$/;

type Part = { text: string; href?: string };

function splitLinks(text: string): Part[] {
  const parts: Part[] = [];
  let last = 0;
  for (const match of text.matchAll(URL_PATTERN)) {
    const start = match.index;
    // La puntuación que cierra la frase no forma parte del enlace.
    const href = match[0].replace(TRAILING_PUNCTUATION, "");
    if (start > last) parts.push({ text: text.slice(last, start) });
    parts.push({ text: href, href });
    last = start + href.length;
  }
  if (last < text.length) parts.push({ text: text.slice(last) });
  return parts;
}

/** Texto libre con sus saltos de línea y las URLs http(s) como enlaces externos. */
export function LinkifiedText({ text, className }: { text: string; className?: string }) {
  return (
    <p className={cn("text-sm break-words whitespace-pre-line", className)}>
      {splitLinks(text).map((part, index) =>
        part.href === undefined ? (
          part.text
        ) : (
          <a
            key={index}
            href={part.href}
            target="_blank"
            rel="noopener noreferrer"
            className="text-primary underline-offset-2 hover:underline"
          >
            {part.text}
          </a>
        ),
      )}
    </p>
  );
}
