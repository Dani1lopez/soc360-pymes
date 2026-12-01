import { SEVERITY_LABELS, type SeverityLevel } from "../lib/landing-content";

export function SeverityChip({ level }: { level: SeverityLevel }) {
  return (
    <span className="lp-chip" data-level={level}>
      {SEVERITY_LABELS[level]}
    </span>
  );
}
