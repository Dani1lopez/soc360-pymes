import type { StationId } from "./landing-content";

/** Length of the hero's inspection, in milliseconds. It plays once, then rests. */
export const RUN_MS = 12_000;

/** Where the scan plane crosses each finding, as a fraction of the sweep. */
export const FINDING_SWEEP_POINTS: Record<number, number> = { 1: 0.3, 2: 0.62, 3: 0.48 };

export type InspectionFrame = {
  station: StationId;
  /** How much of the office is drawn, 0..1 (the inventory phase builds it). */
  build: number;
  /** Position of the scan plane along the track, 0..1. */
  sweep: number;
  /** Finding ids already crossed by the scan plane. */
  revealed: number[];
  /** Whether the "Revisado" stamp shows on the sheet. */
  stamped: boolean;
  /** Whether the run has ended and the scene rests on the inspected sheet. */
  finished: boolean;
};

const easeInOut = (x: number) => (x < 0.5 ? 4 * x * x * x : 1 - (-2 * x + 2) ** 3 / 2);
const clamp01 = (x: number) => Math.min(1, Math.max(0, x));

/**
 * The inspection is one timeline: inventory builds the office (0-2 s), the
 * gantry sweeps it (2-6 s), findings hold (6-9 s) and the report stamps the
 * sheet (9-12 s). It plays once: past the end it holds the final frame. The
 * same function drives the 3D scene and the sheet, so the two never disagree.
 */
export function inspectionFrameAt(elapsedMs: number): InspectionFrame {
  const clamped = Math.min(Math.max(elapsedMs, 0), RUN_MS);
  const t = clamped / 1000;
  const build = easeInOut(clamp01(t / 1.6));
  const sweep = t < 2 ? 0 : t < 6 ? easeInOut((t - 2) / 4) : 1;
  const revealed = Object.entries(FINDING_SWEEP_POINTS)
    .filter(([, point]) => t >= 2 && sweep >= point)
    .map(([id]) => Number(id))
    .sort((a, b) => a - b);
  const station: StationId = t < 2 ? "inventory" : t < 6 ? "scan" : t < 9 ? "findings" : "report";
  return { station, build, sweep, revealed, stamped: t >= 9, finished: clamped >= RUN_MS };
}

/** The resting frame used without motion: everything inspected and stamped. */
export const STATIC_FRAME: InspectionFrame = {
  station: "report",
  build: 1,
  sweep: 1,
  revealed: [1, 2, 3],
  stamped: true,
  finished: true,
};
