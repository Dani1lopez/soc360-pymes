import { useEffect, useRef, useState } from "react";
import { EXAMPLE_FINDINGS } from "../lib/landing-content";
import type { InspectionFrame } from "../lib/inspection-timeline";
import type { SceneControls } from "../lib/office-scene";
import { STATIC_PIN_POSITIONS } from "../lib/drawing-projection";
import { OfficeDrawing } from "./office-drawing";

const WIDE_QUERY = "(min-width: 60rem)";

/** WebGL is worth starting only on wide screens with a working context. */
function canRunScene() {
  if (typeof window.matchMedia !== "function" || !window.matchMedia(WIDE_QUERY).matches)
    return false;
  if (typeof WebGLRenderingContext === "undefined") return false;
  const canvas = document.createElement("canvas");
  return Boolean(canvas.getContext("webgl2") ?? canvas.getContext("webgl"));
}

type Props = {
  animate: boolean;
  frame: InspectionFrame;
  onFrame: (frame: InspectionFrame) => void;
  onStaticFallback: () => void;
  /** Receives playback controls once the 3D scene runs, and null when it stops. */
  onControls: (controls: SceneControls | null) => void;
};

/**
 * The centre of the hero. Loads the 3D inspection line on demand; until it is
 * ready, or when motion is off, it shows the same scene as a static drawing.
 */
export function InspectionStage({ animate, frame, onFrame, onStaticFallback, onControls }: Props) {
  const containerRef = useRef<HTMLDivElement>(null);
  const pinRefs = useRef(new Map<number, HTMLElement>());
  const [live, setLive] = useState(false);

  useEffect(() => {
    const container = containerRef.current;
    if (!animate || !container) return;
    if (!canRunScene()) {
      onStaticFallback();
      return;
    }
    let disposed = false;
    let dispose: (() => void) | undefined;
    import("../lib/office-scene")
      .then(({ createOfficeScene }) => {
        if (disposed) return;
        const scene = createOfficeScene(container, {
          onFrame,
          onError: onStaticFallback,
          pins: pinRefs.current,
        });
        dispose = scene.dispose;
        onControls({ finish: scene.finish, replay: scene.replay });
        setLive(true);
      })
      .catch(onStaticFallback);
    return () => {
      disposed = true;
      dispose?.();
      onControls(null);
      setLive(false);
    };
  }, [animate, onFrame, onStaticFallback, onControls]);

  const pins = EXAMPLE_FINDINGS.map((finding) => (
    <span
      key={finding.id}
      ref={(node) => {
        if (node) pinRefs.current.set(finding.id, node);
        else pinRefs.current.delete(finding.id);
      }}
      className="lp-pin"
      data-level={finding.severity}
      data-revealed={frame.revealed.includes(finding.id)}
      style={live ? undefined : STATIC_PIN_POSITIONS[finding.id]}
      aria-hidden="true"
    >
      {String(finding.id).padStart(2, "0")}
    </span>
  ));

  // Static pins are percentages of the drawing, so they share its box: the
  // drawing keeps its aspect ratio and would letterbox inside a wider stage.
  return (
    <div className="lp-stage" data-live={live}>
      <div ref={containerRef} className="lp-stage-canvas">
        {!live && (
          <div className="lp-drawing-box">
            <OfficeDrawing />
            {pins}
          </div>
        )}
      </div>
      {live && pins}
    </div>
  );
}
