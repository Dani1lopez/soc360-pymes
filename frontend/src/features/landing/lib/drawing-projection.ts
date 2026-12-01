import { FINDING_ANCHORS, isometric, type Point3 } from "./office-layout";

/** The static drawing's box and the isometric scale it uses. */
export const DRAWING = { width: 640, height: 520, scale: 62, origin: [320, 330] as const };

export function drawingPoint(point: Point3) {
  return isometric(point, DRAWING.scale, DRAWING.origin);
}

/** Pin positions for the static drawing, as percentages of the drawing box. */
export const STATIC_PIN_POSITIONS: Record<number, { left: string; top: string }> =
  Object.fromEntries(
    Object.entries(FINDING_ANCHORS).map(([id, anchor]) => {
      const [x, y] = drawingPoint(anchor);
      return [id, { left: `${(x / DRAWING.width) * 100}%`, top: `${(y / DRAWING.height) * 100}%` }];
    }),
  );
