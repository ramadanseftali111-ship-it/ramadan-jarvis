// Behavior library: keyframed body-language clips in four phases — anticipation (hazırlık), action (hareket),
// hold (tutma), settle (bitiş). Values stay inside the limits verified on screen (see SAFE in controller.ts).
// Each clip CLAIMS the body parts it really moves; head accents (a look, a tilt) on arm clips are layered,
// not claimed, so a nod can still play during a wave. Conflicting clips are queued by the controller.
import type { ArmChannels } from "@/avatar/rig";

export type BehaviorName = "wave" | "open-arms" | "nod" | "shake" | "shrug" | "stop" | "happy";
export type BodyPart = "head" | "armL" | "armR" | "body";

export interface BehaviorFrame {
  head?: { yaw?: number; pitch?: number; roll?: number; still?: number }; // additive rad; still 0..1 calms wander
  armL?: Partial<ArmChannels>; // absolute arm targets, blended over the base pose by the clip envelope
  armR?: Partial<ArmChannels>;
  body?: { lean?: number; turn?: number }; // additive rad
}

export interface BehaviorDef {
  label: string;
  duration: number; // s
  fadeIn: number; // envelope (only blends from/to the base pose; the keys themselves carry the motion)
  fadeOut: number;
  priority: number;
  parts: BodyPart[];
  frame: (t: number) => BehaviorFrame;
}

type Pose = Record<string, number>;
type Key = [time: number, pose: Pose, ease?: "inout" | "back"];

const inout = (x: number) => (x < 0.5 ? 2 * x * x : 1 - (-2 * x + 2) ** 2 / 2);
const back = (x: number) => { const c = 1.45; return 1 + (c + 1) * (x - 1) ** 3 + c * (x - 1) ** 2; }; // slight overshoot

/** Interpolates keyed poses; a key's ease shapes the segment that ENDS at that key. */
function track(keys: Key[], t: number): Pose {
  if (t <= keys[0][0]) return keys[0][1];
  for (let i = 1; i < keys.length; i++) {
    const [t1, p1, e] = keys[i];
    if (t <= t1) {
      const [t0, p0] = keys[i - 1];
      const x = (t - t0) / (t1 - t0);
      const k = e === "back" ? back(x) : inout(x);
      const out: Pose = {};
      for (const name of new Set([...Object.keys(p0), ...Object.keys(p1)])) out[name] = (p0[name] ?? 0) + ((p1[name] ?? 0) - (p0[name] ?? 0)) * k;
      return out;
    }
  }
  return keys[keys.length - 1][1];
}

const arm = (p: Pose): Partial<ArmChannels> => ({ shoulder: p.sh ?? 0, elbow: p.el ?? 0, lift: p.li ?? 0, wrist: p.wr ?? 0, open: p.op ?? 0, raise: p.ra ?? 0 });
const REST: Pose = { sh: 0, el: 0, li: 0.04, wr: 0, op: 0.15, ra: 0 };

// ---------- clips ----------
const WAVE: Key[] = [
  [0, REST], [0.28, { ...REST, el: -0.04, ra: 0.1 }], // hazırlık: small dip and breath in
  [0.8, { sh: 0.24, el: 0.6, li: 0.5, wr: 0.28, op: 1, ra: 0.45 }, "back"], // hareket: forearm out + up
  [2.7, { sh: 0.24, el: 0.6, li: 0.5, wr: 0.28, op: 1, ra: 0.45 }], // tutma: wrist waves (added below)
  [3.4, REST], // bitiş
];
const OPEN: Key[] = [
  [0, { ...REST }], [0.32, { ...REST, sh: -0.03, li: 0.12, op: 0.4 }], // gather in
  [1.0, { sh: 0.27, el: 0.46, li: 0.34, wr: 0.34, op: 1, ra: 0.3 }, "back"], // spread
  [2.4, { sh: 0.27, el: 0.46, li: 0.34, wr: 0.34, op: 1, ra: 0.3 }],
  [3.3, REST],
];
const SHRUG: Key[] = [
  [0, REST], [0.2, { ...REST, ra: -0.15, el: 0.05 }], // tiny sink
  [0.55, { sh: 0.1, el: 0.4, li: 0.28, wr: 0.42, op: 1, ra: 2 }, "back"], // shoulders up, palms out
  [1.25, { sh: 0.1, el: 0.4, li: 0.28, wr: 0.42, op: 1, ra: 1.9 }],
  [2.2, REST],
];
const STOP_R: Key[] = [
  [0, REST], [0.22, { ...REST, el: -0.03 }],
  [0.7, { sh: 0.13, el: 0.42, li: 0.76, wr: -0.22, op: 1, ra: 0.4 }, "back"],
  [2.0, { sh: 0.13, el: 0.42, li: 0.76, wr: -0.22, op: 1, ra: 0.4 }],
  [2.8, REST],
];
const HAPPY: Key[] = [
  [0, REST], [0.25, { ...REST, ra: -0.1 }],
  [0.65, { sh: 0.14, el: 0.34, li: 0.34, wr: 0.3, op: 1, ra: 0.9 }, "back"],
  [0.95, { sh: 0.14, el: 0.34, li: 0.34, wr: 0.3, op: 1, ra: 0.35 }], // little bounce
  [1.25, { sh: 0.14, el: 0.34, li: 0.34, wr: 0.3, op: 1, ra: 0.85 }],
  [1.75, { sh: 0.14, el: 0.34, li: 0.34, wr: 0.3, op: 1, ra: 0.4 }],
  [2.5, REST],
];
const NOD: Key[] = [[0, { p: 0 }], [0.16, { p: 0.03 }], [0.45, { p: -0.13 }, "back"], [0.72, { p: 0.0 }], [0.98, { p: -0.09 }], [1.5, { p: 0 }]];
const SHAKE: Key[] = [[0, { y: 0 }], [0.14, { y: -0.02 }], [0.42, { y: 0.17 }], [0.78, { y: -0.17 }], [1.1, { y: 0.12 }], [1.38, { y: -0.06 }], [1.75, { y: 0 }]];
const holdEnv = (t: number, a: number, b: number) => Math.min(1, Math.max(0, (t - a) / 0.25)) * Math.min(1, Math.max(0, (b - t) / 0.3));

export const BEHAVIORS: Record<BehaviorName, BehaviorDef> = {
  wave: {
    label: "El sallama", duration: 3.4, fadeIn: 0.12, fadeOut: 0.2, priority: 2, parts: ["armR"],
    frame: (t) => {
      const p = track(WAVE, t);
      const swing = Math.sin((t - 0.8) * Math.PI * 2 * 1.7) * holdEnv(t, 0.8, 2.7);
      const up = holdEnv(t, 0.4, 3.1);
      return { armR: arm({ ...p, wr: p.wr + swing * 0.4, el: p.el + swing * 0.05 }), head: { yaw: 0.07 * up, roll: 0.08 * up, pitch: 0.02 * up, still: 0.7 * up }, body: { turn: 0.04 * up } };
    },
  },
  "open-arms": {
    label: "Kolları açma", duration: 3.3, fadeIn: 0.12, fadeOut: 0.2, priority: 2, parts: ["armL", "armR", "body"],
    frame: (t) => { const p = track(OPEN, t); const up = holdEnv(t, 0.5, 2.9); return { armL: arm(p), armR: arm(p), head: { pitch: 0.06 * up, still: 0.7 * up }, body: { lean: -0.025 * up } }; },
  },
  shrug: {
    label: "Omuz silkme", duration: 2.2, fadeIn: 0.1, fadeOut: 0.2, priority: 2, parts: ["armL", "armR", "body"],
    frame: (t) => { const p = track(SHRUG, t); const up = holdEnv(t, 0.3, 1.8); return { armL: arm(p), armR: arm(p), head: { roll: 0.12 * up, pitch: 0.02 * up, still: 0.8 * up }, body: { lean: -0.015 * up } }; },
  },
  stop: {
    label: "Dur eli", duration: 2.8, fadeIn: 0.12, fadeOut: 0.2, priority: 3, parts: ["armR", "body"],
    frame: (t) => { const p = track(STOP_R, t); const up = holdEnv(t, 0.3, 2.4); return { armR: arm(p), head: { pitch: -0.02 * up, still: 1 * up }, body: { lean: -0.03 * up } }; },
  },
  happy: {
    label: "Mutlu", duration: 2.5, fadeIn: 0.12, fadeOut: 0.2, priority: 2, parts: ["armL", "armR", "body"],
    frame: (t) => { const p = track(HAPPY, t); const up = holdEnv(t, 0.4, 2.1); return { armL: arm(p), armR: arm(p), head: { roll: 0.06 * Math.sin(t * 5.5) * up, pitch: 0.04 * up, still: 0.6 * up }, body: { lean: -0.012 * up } }; },
  },
  nod: {
    label: "Evet", duration: 1.5, fadeIn: 0.05, fadeOut: 0.1, priority: 1, parts: ["head"],
    frame: (t) => ({ head: { pitch: track(NOD, t).p, still: 0.9 } }),
  },
  shake: {
    label: "Hayır", duration: 1.75, fadeIn: 0.05, fadeOut: 0.1, priority: 1, parts: ["head"],
    frame: (t) => { const y = track(SHAKE, t).y; return { head: { yaw: y, roll: -y * 0.12, still: 0.95 } }; },
  },
};
