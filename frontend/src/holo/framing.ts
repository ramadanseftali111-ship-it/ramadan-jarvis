// Shared camera framing so the WebGL scene and the DOM overlay agree on where the robot is on screen.
import { IMAGE_RIG, IMAGE_RIG_WORLD_WIDTH } from "@/avatar/rig";

export const FOV = 30;
const TAN = Math.tan(((FOV / 2) * Math.PI) / 180);
// world Y of the robot's visual centre (between head top and fingertips)
const ROBOT_CENTER_Y = (0.5 - 1045 / IMAGE_RIG.size[1]) * IMAGE_RIG.worldHeight;

export interface Framing { z: number; vh: number; vw: number; baseY: number }

export function computeFraming(width: number, height: number): Framing {
  const aspect = width / Math.max(height, 1);
  const vh = Math.max(3.6, (IMAGE_RIG_WORLD_WIDTH * 1.12) / aspect);
  return { z: vh / (2 * TAN), vh, vw: vh * aspect, baseY: ROBOT_CENTER_Y };
}

/** World point on the robot plane (z = 0) → screen percentage, for scroll position 0. */
export function worldToScreen(x: number, y: number, f: Framing) {
  return { x: 50 + (x / f.vw) * 100, y: 50 - ((y - f.baseY) / f.vh) * 100 };
}

/** Source-image pixel → world point on the robot plane. */
export function rigPxToWorld(px: readonly [number, number]) {
  return {
    x: (px[0] / IMAGE_RIG.size[0] - 0.5) * IMAGE_RIG_WORLD_WIDTH,
    y: (0.5 - px[1] / IMAGE_RIG.size[1]) * IMAGE_RIG.worldHeight,
  };
}
