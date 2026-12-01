/** Scene geometry shared by the 3D line and its static drawing. Units are scene units. */

export type Point3 = readonly [x: number, y: number, z: number];

export const BUILDING = { width: 2.4, depth: 2.2, height: 2.8 } as const;
export const TRACK = { from: -3, to: 3 } as const;
export const RAIL_Z = 1.9;

/** Where each example finding sits on the office. */
export const FINDING_ANCHORS: Record<number, Point3> = {
  1: [-0.7, 0.55, BUILDING.depth / 2],
  2: [BUILDING.width / 2, 1.5, 0.35],
  3: [0.55, BUILDING.height + 0.25, -0.35],
};

/** Front windows (z = depth/2) and side windows (x = width/2), as centres. */
export const FRONT_WINDOWS: readonly (readonly [number, number])[] = [-0.75, 0, 0.75].flatMap((x) =>
  [1.2, 1.9, 2.5].map((y) => [x, y] as const),
);
export const SIDE_WINDOWS: readonly (readonly [number, number])[] = [-0.5, 0.45].flatMap((z) =>
  [1.2, 1.9, 2.5].map((y) => [z, y] as const),
);
export const WINDOW = { width: 0.42, height: 0.38 } as const;

/**
 * Isometric projection matching the 3D camera at (7, 6, 7): x runs right-down,
 * z runs left-down, y runs up. Returns SVG coordinates for a given scale.
 */
export function isometric([x, y, z]: Point3, scale: number, origin: readonly [number, number]) {
  const cos = Math.cos(Math.PI / 6);
  return [
    origin[0] + (x - z) * cos * scale,
    origin[1] + (x + z) * 0.5 * scale - y * scale,
  ] as const;
}
