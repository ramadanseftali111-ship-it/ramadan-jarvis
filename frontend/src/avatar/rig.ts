// Avatar rig definition shared by every renderer.
// The controller only writes RigChannels; a renderer (2.5D image rig today, GLB/VRM model later) reads them.

export interface ArmChannels {
  shoulder: number; // outward swing around the shoulder joint (rad, + = away from body)
  elbow: number; // outward swing of the forearm around the elbow (rad)
  lift: number; // forearm raised toward the viewer around the elbow (rad)
  wrist: number; // outward wrist rotation (rad)
  open: number; // 0 = relaxed hand, 1 = open palm (fingers spread)
  raise: number; // 0..1 shoulder raised (shrug); the whole arm rides up with it
}

export interface RigChannels {
  blinkL: number; // 0 open → 1 closed
  blinkR: number;
  headYaw: number; // rad, + = robot looks to screen right
  headPitch: number; // rad, + = looks up
  headRoll: number; // rad
  breath: number; // -1..1
  sway: number; // rad, whole upper body (in-plane)
  lean: number; // rad, + = upper body leans toward the viewer (listening), - = back
  turn: number; // rad, small body turn around the vertical axis (2.5D-safe: ±0.08)
  jaw: number; // 0..1 mouth opening
  mouthWide: number; // -1..1 (spread vs narrow)
  mouthRound: number; // 0..1 (o/u rounding)
  eyeGlow: number; // 0..1.5 emissive boost
  talkGlow: number; // 0..1 inner mouth light while speaking
  gazeX: number; // -1..1 eye target (used by 3D model eyes)
  gazeY: number;
  armL: ArmChannels; // arm on the SCREEN-left side
  armR: ArmChannels;
}

export const restArm = (): ArmChannels => ({ shoulder: 0, elbow: 0, lift: 0, wrist: 0, open: 0, raise: 0 });

export const restChannels = (): RigChannels => ({
  blinkL: 0,
  blinkR: 0,
  headYaw: 0,
  headPitch: 0,
  headRoll: 0,
  breath: 0,
  sway: 0,
  lean: 0,
  turn: 0,
  jaw: 0,
  mouthWide: 0,
  mouthRound: 0,
  eyeGlow: 1,
  talkGlow: 0,
  gazeX: 0,
  gazeY: 0,
  armL: restArm(),
  armR: restArm(),
});

type Px = readonly [number, number];

// Landmarks in source-image pixels (jarvis-waist-up.jpg, 1365×2035). The top 1024 px region is the untouched
// original portrait (pasted at x=170, y=-6); everything below the upper chest was outpainted to match it.
export const IMAGE_RIG = {
  image: "/avatar/jarvis-waist-up.jpg",
  mask: "/avatar/jarvis-mask.png", // silhouette (half resolution) separating the robot from its baked background
  original: "/avatar/original/robot-original-1024.jpg",
  size: [1365, 2035] as Px,
  worldHeight: 3.2,
  head: { center: [682, 350] as Px, radius: [195, 255] as Px, pivot: [682, 700] as Px, nose: [682, 452] as Px },
  eyes: { left: [605, 380] as Px, right: [757, 380] as Px, radius: [34, 17] as Px },
  mouth: { center: [685, 537] as Px, halfWidth: 58, chin: 600 },
  neck: { top: [682, 600] as Px, base: [682, 790] as Px, radius: 78 },
  torso: { center: [682, 1400] as Px, radius: [330, 780] as Px, chest: [682, 1060] as Px },
  armL: { shoulder: [320, 895] as Px, elbow: [228, 1285] as Px, wrist: [232, 1690] as Px, hand: [240, 1845] as Px },
  armR: { shoulder: [1045, 895] as Px, elbow: [1150, 1285] as Px, wrist: [1135, 1680] as Px, hand: [1115, 1840] as Px },
} as const;

export const IMAGE_RIG_WORLD_WIDTH = (IMAGE_RIG.worldHeight * IMAGE_RIG.size[0]) / IMAGE_RIG.size[1];

// Which renderer the stage mounts. Switch to { kind: "gltf", url: "/avatar/jarvis.glb" } once a rigged model exists.
export type AvatarSource = { kind: "image-rig" } | { kind: "gltf"; url: string };
export const AVATAR_SOURCE: AvatarSource = { kind: "image-rig" };
