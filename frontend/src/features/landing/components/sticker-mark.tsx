/**
 * The windshield sticker: a round inspection disc with a check, legible at 16 px.
 * Decorative by default; pass a title to give it an accessible name.
 */
export function StickerMark({ size = 28, title }: { size?: number; title?: string }) {
  return (
    <svg
      className="lp-sticker"
      width={size}
      height={size}
      viewBox="0 0 32 32"
      role={title ? "img" : undefined}
      aria-hidden={title ? undefined : true}
      aria-label={title}
    >
      <circle cx="16" cy="16" r="15" fill="var(--lp-ink)" />
      <circle cx="16" cy="16" r="11.5" fill="none" stroke="var(--lp-paper)" strokeWidth="1.5" />
      <path
        d="M10.5 16.5l3.6 3.6 7.4-8"
        fill="none"
        stroke="var(--lp-paper)"
        strokeWidth="2.6"
        strokeLinecap="square"
      />
    </svg>
  );
}
