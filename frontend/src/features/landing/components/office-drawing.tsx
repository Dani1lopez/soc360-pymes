import {
  BUILDING,
  FRONT_WINDOWS,
  RAIL_Z,
  SIDE_WINDOWS,
  TRACK,
  WINDOW,
  type Point3,
} from "../lib/office-layout";
import { DRAWING, drawingPoint } from "../lib/drawing-projection";

const path = (points: Point3[]) =>
  points
    .map(
      (p, i) =>
        `${i === 0 ? "M" : "L"}${drawingPoint(p)
          .map((n) => n.toFixed(1))
          .join(" ")}`,
    )
    .join(" ") + " Z";

const W = BUILDING.width / 2;
const D = BUILDING.depth / 2;
const H = BUILDING.height;

function pane(center: Point3, axis: "front" | "side") {
  const w = WINDOW.width / 2;
  const h = WINDOW.height / 2;
  const [x, y, z] = center;
  return axis === "front"
    ? path([
        [x - w, y - h, z],
        [x + w, y - h, z],
        [x + w, y + h, z],
        [x - w, y + h, z],
      ])
    : path([
        [x, y - h, z + w],
        [x, y - h, z - w],
        [x, y + h, z - w],
        [x, y + h, z + w],
      ]);
}

/**
 * The static inspection line: same geometry and camera as the 3D scene, drawn
 * as SVG for reduced motion, small screens and browsers without WebGL.
 */
export function OfficeDrawing() {
  const gantryX = TRACK.to;
  return (
    <svg
      className="lp-drawing"
      viewBox={`0 0 ${DRAWING.width} ${DRAWING.height}`}
      aria-hidden="true"
      focusable="false"
    >
      <path
        d={path([
          [-4, 0, -2.6],
          [4, 0, -2.6],
          [4, 0, 2.6],
          [-4, 0, 2.6],
        ])}
        fill="var(--lp-ground)"
        stroke="var(--lp-ink)"
      />
      {[-RAIL_Z, RAIL_Z].map((z) => (
        <path
          key={z}
          d={`M${drawingPoint([TRACK.from - 0.6, 0, z]).join(" ")} L${drawingPoint([TRACK.to + 0.6, 0, z]).join(" ")}`}
          stroke="var(--lp-ink)"
          strokeDasharray="8 6"
        />
      ))}
      <g stroke="var(--lp-ink)" strokeLinejoin="round">
        <path
          d={path([
            [-W, 0, D],
            [W, 0, D],
            [W, H, D],
            [-W, H, D],
          ])}
          fill="var(--lp-paper)"
        />
        <path
          d={path([
            [W, 0, D],
            [W, 0, -D],
            [W, H, -D],
            [W, H, D],
          ])}
          fill="var(--lp-paper-shade)"
        />
        <path
          d={path([
            [-W, H, D],
            [W, H, D],
            [W, H, -D],
            [-W, H, -D],
          ])}
          fill="var(--lp-paper-top)"
        />
        {FRONT_WINDOWS.map(([x, y]) => (
          <path key={`f${x}${y}`} d={pane([x, y, D], "front")} fill="none" />
        ))}
        {SIDE_WINDOWS.map(([z, y]) => (
          <path key={`s${z}${y}`} d={pane([W, y, z], "side")} fill="none" />
        ))}
        <path
          d={path([
            [0.1, 0, D],
            [0.6, 0, D],
            [0.6, 0.8, D],
            [0.1, 0.8, D],
          ])}
          fill="var(--lp-ink-wash)"
        />
        <path
          d={path([
            [0.2, H, -0.1],
            [0.9, H, -0.1],
            [0.9, H + 0.3, -0.1],
            [0.2, H + 0.3, -0.1],
          ])}
          fill="var(--lp-ink)"
        />
        <path
          d={path([
            [0.2, H + 0.3, -0.1],
            [0.9, H + 0.3, -0.1],
            [0.9, H + 0.3, -0.6],
            [0.2, H + 0.3, -0.6],
          ])}
          fill="var(--lp-ink-soft)"
        />
        <path
          d={path([
            [0.9, H, -0.1],
            [0.9, H, -0.6],
            [0.9, H + 0.3, -0.6],
            [0.9, H + 0.3, -0.1],
          ])}
          fill="var(--lp-ink)"
        />
      </g>
      <g fill="var(--lp-ink)">
        <path
          d={path([
            [gantryX - 0.08, 0, -RAIL_Z],
            [gantryX + 0.08, 0, -RAIL_Z],
            [gantryX + 0.08, 3.7, -RAIL_Z],
            [gantryX - 0.08, 3.7, -RAIL_Z],
          ])}
        />
        <path
          d={path([
            [gantryX - 0.08, 0, RAIL_Z],
            [gantryX + 0.08, 0, RAIL_Z],
            [gantryX + 0.08, 3.7, RAIL_Z],
            [gantryX - 0.08, 3.7, RAIL_Z],
          ])}
        />
        <path
          d={path([
            [gantryX, 3.6, -RAIL_Z - 0.1],
            [gantryX, 3.6, RAIL_Z + 0.1],
            [gantryX, 3.82, RAIL_Z + 0.1],
            [gantryX, 3.82, -RAIL_Z - 0.1],
          ])}
        />
      </g>
      <path
        d={path([
          [gantryX, 0, -RAIL_Z],
          [gantryX, 0, RAIL_Z],
          [gantryX, 3.6, RAIL_Z],
          [gantryX, 3.6, -RAIL_Z],
        ])}
        fill="var(--lp-carbon)"
        fillOpacity="0.42"
      />
    </svg>
  );
}
