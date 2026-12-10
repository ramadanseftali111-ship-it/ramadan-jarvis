// Procedural animation brain for the avatar. Renderer-agnostic: update() writes RigChannels every frame.
import { restArm, restChannels } from "@/avatar/rig";
import type { ArmChannels, RigChannels } from "@/avatar/rig";
import { buildTurkishVisemeTrack, keyIndexAt } from "@/avatar/visemes";
import type { VisemeTrack } from "@/avatar/visemes";
import { BEHAVIORS } from "@/avatar/behaviors";
import type { BehaviorDef, BehaviorFrame, BehaviorName, BodyPart } from "@/avatar/behaviors";

export type AvatarMood = "idle" | "listening" | "thinking" | "speaking" | "working";
export type Gesture = "rest" | "open" | "explain-left" | "explain-right" | "present-left" | "present-right";

export interface SpeechState { text: string; spokenChars: number; active: boolean }
export interface AvatarSnapshot { mood: AvatarMood; gesture: Gesture; behavior: BehaviorName | null; speech: SpeechState }
type Listener = (snapshot: AvatarSnapshot) => void;

const damp = (current: number, target: number, lambda: number, dt: number) => current + (target - current) * (1 - Math.exp(-lambda * dt));
const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));
const smooth = (x: number) => (x <= 0 ? 0 : x >= 1 ? 1 : x * x * (3 - 2 * x));
const PUNCT = /[,.;:!?]/g;

// 2.5D-safe ranges: beyond these the single-image mesh would visibly stretch or tear.
// verified on screen 2026-11-03: arms wide (shoulder 0.3 + elbow 0.62) with shoulders up 48 px and head roll 0.14; head yaw 0.19 + pitch -0.14
const SAFE = { yaw: 0.21, pitch: 0.14, roll: 0.14, lean: 0.05, turn: 0.08, shoulder: 0.3, elbow: 0.65, lift: 0.78, wrist: 0.5, raise: 2 };

interface RunningBehavior { name: BehaviorName; def: BehaviorDef; start: number }

// Poses are written in "outward" terms; renderers mirror the sign per side.
const POSES: Record<Gesture, { L: ArmChannels; R: ArmChannels }> = {
  rest: { L: arm(0, 0, 0, 0, 0), R: arm(0, 0, 0, 0, 0) },
  open: { L: arm(0.05, 0.1, 0.4, 0.22, 1), R: arm(0.05, 0.1, 0.4, 0.22, 1) },
  "explain-left": { L: arm(0.03, 0.06, 0.44, 0.16, 0.75), R: arm(0, 0.02, 0.1, 0.04, 0.2) },
  "explain-right": { L: arm(0, 0.02, 0.1, 0.04, 0.2), R: arm(0.03, 0.06, 0.44, 0.16, 0.75) },
  "present-left": { L: arm(0.1, 0.16, 0.32, 0.3, 1), R: arm(0, 0, 0.06, 0, 0.1) },
  "present-right": { L: arm(0, 0, 0.06, 0, 0.1), R: arm(0.1, 0.16, 0.32, 0.3, 1) },
};

function arm(shoulder: number, elbow: number, lift: number, wrist: number, open: number): ArmChannels {
  return { shoulder, elbow, lift, wrist, open, raise: 0 };
}

export type PoseOverride = Partial<Omit<RigChannels, "armL" | "armR">> & { armL?: Partial<ArmChannels>; armR?: Partial<ArmChannels> };

export class AvatarController {
  channels: RigChannels = restChannels();
  /** Pose preview / tuning hook: when set, these values override the animated channels every frame. */
  poseOverride: PoseOverride | null = null;
  mood: AvatarMood = "idle";
  gesture: Gesture = "rest";
  private time = 0;
  private listeners = new Set<Listener>();
  // blink
  private nextBlink = 1.6;
  private blinkStart = -1;
  private doubleBlink = false;
  // look
  private pointer = { x: 0, y: 0 };
  private focus: { x: number; y: number; until: number } | null = null;
  // gesture
  private gestureUntil = 0;
  // speech
  private track: VisemeTrack | null = null;
  private speechStart = 0;
  private spokenChars = 0;
  private speechResolve: (() => void) | null = null;
  private moodUntil = 0;
  // behavior clips (never two on the same body part)
  private running: RunningBehavior[] = [];
  private queued: { name: BehaviorName; until: number } | null = null; // one waiting clip, dropped after 3 s
  private armVel = { L: restArm(), R: restArm() }; // spring velocities
  private head = { yaw: 0, pitch: 0, roll: 0 }; // damped base head pose; clip offsets are added on top
  private lean = 0;
  private turn = 0;

  subscribe(listener: Listener): () => void {
    this.listeners.add(listener);
    listener(this.snapshot());
    return () => { this.listeners.delete(listener); };
  }

  snapshot(): AvatarSnapshot {
    return {
      mood: this.mood,
      gesture: this.gesture,
      behavior: this.running[0]?.name ?? null,
      speech: { text: this.track?.text ?? "", spokenChars: this.spokenChars, active: !!this.track },
    };
  }

  private emit() {
    const snap = this.snapshot();
    this.listeners.forEach((l) => l(snap));
  }

  setMood(mood: AvatarMood, seconds = 0) {
    if (this.track && mood !== "speaking") return; // speech owns the mood until it ends
    this.mood = mood;
    this.moodUntil = seconds ? this.time + seconds : 0;
    this.emit();
  }

  setGesture(gesture: Gesture, seconds = 2.4) {
    this.gesture = gesture;
    this.gestureUntil = gesture === "rest" ? 0 : this.time + seconds;
    this.emit();
  }

  /** Plays a body-language clip. Clips that share a body part are replaced only by an equal or higher priority
   *  clip; otherwise the new one is refused (returns false) so two movements never fight over the same limb. */
  play(name: BehaviorName): "played" | "queued" {
    const def = BEHAVIORS[name];
    const clash = this.running.filter((r) => r.name !== name && r.def.parts.some((p) => def.parts.includes(p)));
    if (clash.some((r) => r.def.priority > def.priority)) { // a more important move owns the limb: wait for it
      this.queued = { name, until: this.time + 3 };
      return "queued";
    }
    // same clip again restarts it; equal/lower-priority clips on the same parts hand over smoothly
    this.running = [...this.running.filter((r) => r.name !== name && !clash.includes(r)), { name, def, start: this.time }];
    this.emit();
    return "played";
  }

  /** Normalised screen pointer (-1..1); the head and eyes follow it softly. */
  setPointer(x: number, y: number) {
    this.pointer.x = Math.max(-1, Math.min(1, x));
    this.pointer.y = Math.max(-1, Math.min(1, y));
  }

  /** Turn the head toward a point (e.g. a panel that just opened) for a few seconds. */
  lookAt(x: number, y: number, seconds = 2.5) {
    this.focus = { x, y, until: this.time + seconds };
  }

  /** Silent, subtitled speech with Turkish lip-sync. Resolves when the line is finished. */
  speak(text: string, opts: { gesture?: Gesture; rate?: number } = {}): Promise<void> {
    this.speechResolve?.();
    this.track = buildTurkishVisemeTrack(text, opts.rate ?? 1);
    this.speechStart = this.time;
    this.spokenChars = 0;
    this.mood = "speaking";
    if (opts.gesture) this.setGesture(opts.gesture, this.track.duration * 0.8);
    this.emit();
    return new Promise((resolve) => { this.speechResolve = resolve; });
  }

  stopSpeaking() {
    this.track = null;
    this.spokenChars = 0;
    this.mood = "idle";
    this.speechResolve?.();
    this.speechResolve = null;
    this.emit();
  }

  update(dt: number) {
    const step = Math.min(dt, 0.05);
    this.time += step;
    const t = this.time;
    const c = this.channels;
    let changed = false;

    if (this.moodUntil && t > this.moodUntil && this.mood !== "speaking") { this.mood = "idle"; this.moodUntil = 0; changed = true; }
    if (this.gestureUntil && t > this.gestureUntil) { this.gesture = "rest"; this.gestureUntil = 0; changed = true; }

    // ---- speech → mouth shapes ----
    let mouthOpen = 0, mouthWide = 0, mouthRound = 0, stress = 0;
    if (this.track) {
      const st = t - this.speechStart;
      if (st >= this.track.duration) {
        this.track = null;
        this.spokenChars = 0;
        this.mood = "idle";
        this.speechResolve?.();
        this.speechResolve = null;
        changed = true;
      } else {
        const i = keyIndexAt(this.track, st);
        const key = this.track.keys[i];
        const next = this.track.keys[Math.min(i + 1, this.track.keys.length - 1)];
        const span = Math.max(next.t - key.t, 0.001);
        const k = Math.min(1, (st - key.t) / span);
        // ease into the next shape during the last 40% of each key → natural coarticulation
        const blend = k < 0.6 ? 0 : (k - 0.6) / 0.4;
        mouthOpen = key.open + (next.open - key.open) * blend;
        mouthWide = key.wide + (next.wide - key.wide) * blend;
        mouthRound = key.round + (next.round - key.round) * blend;
        stress = key.stress * (1 - k);
        const chars = Math.min(this.track.text.length, key.charIndex + 1);
        if (chars !== this.spokenChars) { this.spokenChars = chars; changed = true; }
      }
    }
    const speaking = !!this.track;
    c.jaw = damp(c.jaw, mouthOpen * 0.85, 22, step);
    c.mouthWide = damp(c.mouthWide, mouthWide, 18, step);
    c.mouthRound = damp(c.mouthRound, mouthRound, 16, step);
    c.talkGlow = damp(c.talkGlow, speaking ? 0.35 + mouthOpen * 0.65 : 0, 10, step);

    // ---- blink: random 2.5–6 s, occasional double blink, faster when thinking ----
    if (this.blinkStart < 0 && t >= this.nextBlink) { this.blinkStart = t; }
    let blink = 0;
    if (this.blinkStart >= 0) {
      const p = (t - this.blinkStart) / 0.16; // 0.16 s blink
      blink = p < 0.42 ? p / 0.42 : p < 1 ? 1 - (p - 0.42) / 0.58 : 0;
      blink = Math.max(0, Math.min(1, blink));
      if (p >= 1) {
        this.blinkStart = -1;
        if (!this.doubleBlink && Math.random() < 0.18) { this.doubleBlink = true; this.nextBlink = t + 0.12; }
        else { this.doubleBlink = false; this.nextBlink = t + (this.mood === "thinking" ? 1.6 : 2.5) + Math.random() * 3.5; }
      }
    }
    c.blinkL = blink;
    c.blinkR = Math.max(0, blink - 0.04); // a tiny asymmetry reads as organic

    // ---- behavior clips: envelope-weighted frames, one owner per body part ----
    const before = this.running.length;
    this.running = this.running.filter((r) => t - r.start < r.def.duration);
    if (this.running.length !== before) changed = true;
    if (this.queued) {
      const q = this.queued;
      if (t > q.until) this.queued = null;
      else if (!this.running.some((r) => r.def.priority > BEHAVIORS[q.name].priority && r.def.parts.some((p) => BEHAVIORS[q.name].parts.includes(p)))) { this.queued = null; this.play(q.name); changed = true; }
    }
    const head = { yaw: 0, pitch: 0, roll: 0, still: 0 };
    const body = { lean: 0, turn: 0 };
    const armClip: Partial<Record<BodyPart, { frame: Partial<ArmChannels>; w: number }>> = {};
    for (const r of this.running) {
      const lt = t - r.start;
      const w = smooth(lt / r.def.fadeIn) * (1 - smooth((lt - (r.def.duration - r.def.fadeOut)) / r.def.fadeOut));
      const f: BehaviorFrame = r.def.frame(lt);
      if (f.head) { head.yaw += (f.head.yaw ?? 0) * w; head.pitch += (f.head.pitch ?? 0) * w; head.roll += (f.head.roll ?? 0) * w; head.still = Math.max(head.still, (f.head.still ?? 0) * w); }
      if (f.body) { body.lean += (f.body.lean ?? 0) * w; body.turn += (f.body.turn ?? 0) * w; }
      if (f.armL) armClip.armL = { frame: f.armL, w };
      if (f.armR) armClip.armR = { frame: f.armR, w };
    }

    // speech phrase → which hand carries the beat (alternates at every punctuation mark)
    let beatSide: "L" | "R" = "R";
    let question = 0;
    if (this.track) {
      const said = this.track.text.slice(0, this.spokenChars);
      beatSide = ((said.match(PUNCT)?.length ?? 0) % 2) ? "L" : "R";
      const left = this.track.duration - (t - this.speechStart);
      if (this.track.text.trim().endsWith("?") && left < 0.9) question = smooth(1 - left / 0.9);
    }

    // ---- head: idle wander + pointer + focus + mood layers, then clip offsets ----
    const wanderYaw = Math.sin(t * 0.31) * 0.035 + Math.sin(t * 0.137 + 1.7) * 0.025;
    const wanderPitch = Math.sin(t * 0.23 + 0.4) * 0.018 + Math.sin(t * 0.61) * 0.006;
    const wanderRoll = Math.sin(t * 0.19 + 2.1) * 0.012;
    if (this.focus && t > this.focus.until) this.focus = null;
    const lookX = this.focus ? this.focus.x : this.pointer.x * 0.55;
    const lookY = this.focus ? this.focus.y : this.pointer.y * 0.45;
    const calm = 1 - head.still;
    const listening = this.mood === "listening";
    let yaw = (wanderYaw * (listening ? 0.4 : 1) + lookX * 0.13) * calm;
    let pitch = (wanderPitch + lookY * 0.06) * calm;
    let roll = (wanderRoll - lookX * 0.015) * calm;
    if (this.mood === "thinking") { yaw += 0.07 * Math.sin(t * 0.5); pitch += 0.035; roll -= 0.02; }
    if (listening) { roll += 0.1 + Math.sin(t * 0.4) * 0.012; pitch -= Math.pow(Math.max(0, Math.sin(t * 1.96)), 12) * 0.05; } // attentive tilt + small "I hear you" nods
    if (this.mood === "working") { pitch += 0.05 + Math.sin(t * 1.7) * 0.01; yaw += Math.sin(t * 0.8) * 0.03; } // eyes down on the work
    if (speaking) { pitch -= stress * 0.028 + Math.sin(t * 2.3) * 0.006; yaw += Math.sin(t * 0.9) * 0.012 + (beatSide === "R" ? 0.015 : -0.015); roll += question * 0.09; }
    this.head.yaw = damp(this.head.yaw, yaw, 3.2, step);
    this.head.pitch = damp(this.head.pitch, pitch, 3.6, step);
    this.head.roll = damp(this.head.roll, roll, 3, step);
    c.headYaw = clamp(this.head.yaw + head.yaw, -SAFE.yaw, SAFE.yaw);
    c.headPitch = clamp(this.head.pitch + head.pitch, -SAFE.pitch, SAFE.pitch);
    c.headRoll = clamp(this.head.roll + head.roll, -SAFE.roll, SAFE.roll);
    c.gazeX = damp(c.gazeX, lookX, 8, step);
    c.gazeY = damp(c.gazeY, lookY, 8, step);

    // ---- body: breathing (~4.2 s, slower and deeper when listening), sway, lean, turn ----
    c.breath = Math.sin((t / (listening ? 5 : 4.2)) * Math.PI * 2) * (listening ? 1.15 : 1);
    c.sway = Math.sin(t * 0.27) * 0.004 + c.headYaw * 0.05;
    this.lean = damp(this.lean, listening ? 0.022 : this.mood === "working" ? 0.012 : 0, 1.6, step);
    this.turn = damp(this.turn, speaking && this.gesture === "rest" ? (beatSide === "R" ? 0.018 : -0.018) : 0, 1.4, step);
    c.lean = clamp(this.lean + body.lean, -SAFE.lean, SAFE.lean);
    c.turn = clamp(this.turn + body.turn, -SAFE.turn, SAFE.turn);

    // ---- arms: gesture pose + mood layer + speech beats, then clip targets ----
    const pose = POSES[this.gesture];
    const free = this.gesture === "rest";
    const base = { L: { ...pose.L }, R: { ...pose.R } };
    if (free && listening) { base.L = { ...base.L, lift: 0.08, open: 0.25 }; base.R = { ...base.R, lift: 0.08, open: 0.25 }; }
    if (free && this.mood === "thinking") base.R = { ...base.R, lift: 0.24, elbow: 0.04, wrist: 0.1, open: 0.2 };
    if (free && speaking) {
      const k = beatSide === "R" ? base.R : base.L;
      Object.assign(k, { shoulder: 0.05, elbow: 0.16 + stress * 0.14, lift: 0.12 + stress * 0.1, wrist: 0.12 + stress * 0.12, open: 0.65 }); // visible (in-plane) beat
    }
    const beat = speaking ? stress * 0.07 + Math.sin(t * 3.1) * 0.018 : 0;
    const idleL = Math.sin(t * 0.42) * 0.012;
    const idleR = Math.sin(t * 0.39 + 1.3) * 0.012;
    this.springArm(c.armL, this.armVel.L, this.blend(base.L, armClip.armL), free ? 0 : beat * (pose.L.lift > 0.2 ? 1 : 0.25), idleL, step, armClip.armL?.w ?? 0);
    this.springArm(c.armR, this.armVel.R, this.blend(base.R, armClip.armR), free ? 0 : beat * (pose.R.lift > 0.2 ? 1 : 0.25), idleR, step, armClip.armR?.w ?? 0);

    // ---- eye glow ----
    const glowTarget = this.mood === "thinking" ? 1.15 + Math.sin(t * 5) * 0.25 : this.mood === "working" ? 1.2 + Math.sin(t * 9) * 0.18 : this.mood === "listening" ? 1.25 : speaking ? 1.15 : 1;
    c.eyeGlow = damp(c.eyeGlow, glowTarget * (1 - blink * 0.85), 14, step);

    if (this.poseOverride) {
      const { armL, armR, ...rest } = this.poseOverride;
      Object.assign(c, rest);
      if (armL) Object.assign(c.armL, armL);
      if (armR) Object.assign(c.armR, armR);
    }
    if (changed) this.emit();
  }

  private blend(base: ArmChannels, clip?: { frame: Partial<ArmChannels>; w: number }): ArmChannels {
    if (!clip) return base;
    const out = { ...base };
    for (const key of Object.keys(clip.frame) as (keyof ArmChannels)[]) out[key] = base[key] + ((clip.frame[key] ?? base[key]) - base[key]) * clip.w;
    return out;
  }

  /** Spring follow: weighty and critically damped at rest; a running clip makes it stiffer with a slight
   *  overshoot, so moves arrive crisply and settle naturally instead of crawling toward the target. */
  private springArm(a: ArmChannels, v: ArmChannels, target: ArmChannels, beat: number, idle: number, dt: number, clipW: number) {
    const k = 22 + 150 * clipW;
    const c = 2 * (1 - 0.3 * clipW) * Math.sqrt(k);
    const goal: ArmChannels = { shoulder: target.shoulder + idle * 0.4, elbow: target.elbow + idle, lift: target.lift + beat,
      wrist: target.wrist + beat * 0.6, open: target.open, raise: target.raise };
    for (const key of Object.keys(goal) as (keyof ArmChannels)[]) {
      v[key] += ((goal[key] - a[key]) * k - v[key] * c) * dt;
      a[key] += v[key] * dt;
    }
    a.shoulder = clamp(a.shoulder, -SAFE.shoulder, SAFE.shoulder);
    a.elbow = clamp(a.elbow, -SAFE.elbow, SAFE.elbow);
    a.lift = clamp(a.lift, 0, SAFE.lift);
    a.wrist = clamp(a.wrist, -SAFE.wrist, SAFE.wrist);
    a.open = clamp(a.open, 0, 1);
    a.raise = clamp(a.raise, -0.2, SAFE.raise);
  }
}
