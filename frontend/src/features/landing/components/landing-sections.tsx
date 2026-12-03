import { DemoLink } from "./demo-link";
import { SectionHeading } from "./section-heading";
import {
  INCIBE_FACT,
  INCIBE_SOURCE_URL,
  MODULES,
  PLANS,
  SOURCE_URL,
  STEPS,
  TRUST_POINTS,
} from "../lib/landing-content";
export function HowItWorks() {
  return (
    <section id="como-funciona" className="lp-section" aria-labelledby="how-title">
      <SectionHeading number="02" id="how-title">
        Cómo funciona
      </SectionHeading>
      <ol className="lp-stations">
        {STEPS.map((step, index) => (
          <li key={step.title} className="lp-station">
            <div className="lp-station-text">
              <span className="lp-rail-number">{String(index + 1).padStart(2, "0")}</span>
              <h3 className="lp-station-title">{step.title}</h3>
              <p>{step.text}</p>
            </div>
          </li>
        ))}
      </ol>
    </section>
  );
}

export function WhatsIncluded() {
  return (
    <section id="que-incluye" className="lp-section" aria-labelledby="included-title">
      <SectionHeading number="03" id="included-title">
        Qué incluye
      </SectionHeading>
      <table className="lp-form-table">
        <thead>
          <tr>
            <th scope="col">Nº</th>
            <th scope="col">Apartado</th>
            <th scope="col">Qué hace</th>
          </tr>
        </thead>
        <tbody>
          {MODULES.map((module, index) => (
            <tr key={module.name}>
              <td className="lp-cell-number">{String(index + 1).padStart(2, "0")}</td>
              <th scope="row">{module.name}</th>
              <td>{module.text}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

export function WhyTrust() {
  return (
    <section className="lp-section" aria-labelledby="trust-title">
      <SectionHeading number="04" id="trust-title">
        Por qué fiarse
      </SectionHeading>
      <ul className="lp-checks">
        {TRUST_POINTS.map((point) => (
          <li key={point} className="lp-check">
            <span className="lp-check-box" aria-hidden="true" />
            <p>{point}</p>
          </li>
        ))}
      </ul>
      <p>{INCIBE_FACT}</p>
      <div className="flex flex-wrap gap-4">
        <a className="lp-text-link" href={SOURCE_URL} rel="noreferrer">
          Ver el código
        </a>
        <a className="lp-text-link" href={INCIBE_SOURCE_URL} target="_blank" rel="noreferrer">
          Fuente: INCIBE 017 (nota oficial, agosto de 2026)
        </a>
      </div>
    </section>
  );
}

export function Plans() {
  return (
    <section id="planes" className="lp-section" aria-labelledby="plans-title">
      <SectionHeading number="05" id="plans-title">
        Planes
      </SectionHeading>
      <dl className="lp-plans">
        {PLANS.map((plan) => (
          <div key={plan.name} className="lp-plan">
            <dt>{plan.name}</dt>
            <dd>
              <span className="lp-plan-number">{plan.assets}</span> equipos
            </dd>
          </div>
        ))}
      </dl>
    </section>
  );
}

export function Closing() {
  return (
    <section className="lp-closing" aria-labelledby="closing-title">
      <h2 id="closing-title" className="lp-closing-title">
        Abre el libro de revisiones de una empresa de ejemplo.
      </h2>
      <DemoLink variant="stamp" />
    </section>
  );
}

export function LandingFooter() {
  return (
    <footer className="lp-footer">
      <span>SOC360 PyMEs</span>
      <span>Código abierto (MIT)</span>
      <a href={SOURCE_URL} rel="noreferrer">
        GitHub
      </a>
    </footer>
  );
}
