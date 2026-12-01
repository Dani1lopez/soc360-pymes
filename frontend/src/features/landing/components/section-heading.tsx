import type { ReactNode } from "react";

/** A form-style heading: the section number sits in the margin column. */
export function SectionHeading({
  number,
  id,
  children,
}: {
  number: string;
  id: string;
  children: ReactNode;
}) {
  return (
    <div className="lp-heading">
      <span className="lp-margin-number" aria-hidden="true">
        {number}
      </span>
      <h2 id={id} className="lp-heading-title">
        {children}
      </h2>
    </div>
  );
}
