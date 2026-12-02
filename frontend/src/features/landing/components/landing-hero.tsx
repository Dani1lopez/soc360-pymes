import { useCallback, useState } from "react";
import { Link } from "@tanstack/react-router";
import { STATIONS } from "../lib/landing-content";
import { STATIC_FRAME, type InspectionFrame } from "../lib/inspection-timeline";
import type { SceneControls } from "../lib/office-scene";
import { usePrefersReducedMotion } from "../hooks/use-prefers-reduced-motion";
import { DemoLink } from "./demo-link";
import { InspectionSheet } from "./inspection-sheet";
import { InspectionStage } from "./inspection-stage";

export function LandingHero() {
  const reducedMotion = usePrefersReducedMotion();
  const [fallback, setFallback] = useState(false);
  const [controls, setControls] = useState<SceneControls | null>(null);
  const [liveFrame, setLiveFrame] = useState<InspectionFrame>(STATIC_FRAME);
  const animate = !reducedMotion && !fallback;
  const frame = animate ? liveFrame : STATIC_FRAME;
  const useStatic = useCallback(() => setFallback(true), []);

  return (
    <section id="inicio" className="lp-hero" aria-labelledby="hero-title">
      <div className="lp-title-block">
        <h1 id="hero-title" className="lp-display">
          La revisión de seguridad que tu empresa nunca ha pasado.
        </h1>
        <div className="lp-title-side">
          <p className="lp-lede">
            El libro de revisiones sellado de la seguridad de tu empresa: verifica tu postura,
            compártela con consentimiento y activa tu SOC de cadena.
          </p>
          <div className="lp-actions">
            <DemoLink variant="stamp" />
            <Link to="/login" className="lp-text-link">
              Entrar
            </Link>
          </div>
        </div>
      </div>

      <div className="lp-line">
        <ol className="lp-rail" aria-label="Estaciones de la revisión">
          {STATIONS.map((station, index) => (
            <li
              key={station.id}
              className="lp-rail-step"
              aria-current={frame.station === station.id ? "step" : undefined}
            >
              <span className="lp-rail-number">{String(index + 1).padStart(2, "0")}</span>
              <span className="lp-rail-title">{station.title}</span>
            </li>
          ))}
        </ol>
        <InspectionStage
          animate={animate}
          frame={frame}
          onFrame={setLiveFrame}
          onStaticFallback={useStatic}
          onControls={setControls}
        />
        <InspectionSheet frame={frame} />
        {animate && controls && (
          <button
            type="button"
            className="lp-motion-toggle"
            onClick={frame.finished ? controls.replay : controls.finish}
          >
            {frame.finished ? "Repetir revisión" : "Saltar animación"}
          </button>
        )}
      </div>
    </section>
  );
}
