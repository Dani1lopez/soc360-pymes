import { EXAMPLE_FINDINGS } from "../lib/landing-content";
import type { InspectionFrame } from "../lib/inspection-timeline";
import { SeverityChip } from "./severity-chip";

/** The right-hand form: findings appear as the scan plane crosses them. */
export function InspectionSheet({ frame }: { frame: InspectionFrame }) {
  const shown = EXAMPLE_FINDINGS.filter((finding) => frame.revealed.includes(finding.id));
  return (
    <section className="lp-sheet" aria-labelledby="sheet-title">
      <header className="lp-sheet-head">
        <p id="sheet-title" className="lp-sheet-title">
          Hoja de revisión
        </p>
        <dl className="lp-sheet-meta">
          <div>
            <dt>Empresa</dt>
            <dd>Ejemplo, S.L.</dd>
          </div>
          <div>
            <dt>Equipos</dt>
            <dd>12</dd>
          </div>
        </dl>
      </header>
      <ol className="lp-findings" aria-live="polite">
        {shown.map((finding) => (
          <li key={finding.id} className="lp-finding">
            <span className="lp-ticket">
              <span className="sr-only">Defecto </span>
              {String(finding.id).padStart(2, "0")}
            </span>
            <div className="lp-finding-body">
              <SeverityChip level={finding.severity} />
              <p className="lp-finding-title">{finding.title}</p>
              <p className="lp-origin">
                {finding.device} · {finding.port} · {finding.foundAt}
              </p>
            </div>
          </li>
        ))}
        {shown.length === 0 && <li className="lp-finding-empty">Revisando equipos…</li>}
      </ol>
      <footer className="lp-sheet-foot">
        <span
          className="lp-verdict"
          data-stamped={frame.stamped}
          aria-hidden={frame.stamped ? undefined : true}
        >
          Revisado
        </span>
      </footer>
      <p className="lp-sheet-note">Datos de ejemplo.</p>
    </section>
  );
}
