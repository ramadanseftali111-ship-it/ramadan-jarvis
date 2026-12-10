// 2.5D "image rig" material: the portrait is a dense GPU mesh. Each body part is a weighted deformer layer
// (Live2D-style): head + neck, jaw, lips, eyelids, chest (breathing), shoulders, upper arms, forearms, wrists, hands.
// A procedural depth field gives every vertex a real Z, so head turns and forearm lifts produce true parallax.
import * as THREE from "three";
import { IMAGE_RIG, IMAGE_RIG_WORLD_WIDTH } from "@/avatar/rig";

const v2 = (p: readonly [number, number]) => `vec2(${p[0].toFixed(1)}, ${p[1].toFixed(1)})`;
const R = IMAGE_RIG;

const COMMON = /* glsl */ `
uniform vec2 uImg;
uniform vec2 uWorld;
uniform sampler2D uMask;
const vec2 HEAD_C = ${v2(R.head.center)};
const vec2 HEAD_R = ${v2(R.head.radius)};
const vec2 PIVOT = ${v2(R.head.pivot)};
const vec2 NOSE = ${v2(R.head.nose)};
const vec2 EYE_L = ${v2(R.eyes.left)};
const vec2 EYE_RR = ${v2(R.eyes.right)};
const vec2 EYE_SIZE = ${v2(R.eyes.radius)};
const vec2 MOUTH = ${v2(R.mouth.center)};
const float MOUTH_HW = ${R.mouth.halfWidth.toFixed(1)};
const float CHIN_Y = ${R.mouth.chin.toFixed(1)};
const vec2 NECK_T = ${v2(R.neck.top)};
const vec2 NECK_B = ${v2(R.neck.base)};
const float NECK_RAD = ${R.neck.radius.toFixed(1)};
const vec2 TORSO_C = ${v2(R.torso.center)};
const vec2 TORSO_R = ${v2(R.torso.radius)};
const vec2 CHEST = ${v2(R.torso.chest)};
const vec2 SH_L = ${v2(R.armL.shoulder)};
const vec2 EL_L = ${v2(R.armL.elbow)};
const vec2 WR_L = ${v2(R.armL.wrist)};
const vec2 HA_L = ${v2(R.armL.hand)};
const vec2 SH_R = ${v2(R.armR.shoulder)};
const vec2 EL_R = ${v2(R.armR.elbow)};
const vec2 WR_R = ${v2(R.armR.wrist)};
const vec2 HA_R = ${v2(R.armR.hand)};

float ell(vec2 p, vec2 c, vec2 r) { vec2 d = (p - c) / r; return dot(d, d); }
float softEll(vec2 p, vec2 c, vec2 r, float f) { return 1.0 - smoothstep(1.0, 1.0 + f, ell(p, c, r)); }
float segDist(vec2 p, vec2 a, vec2 b) { vec2 pa = p - a, ba = b - a; float h = clamp(dot(pa, ba) / dot(ba, ba), 0.0, 1.0); return length(pa - ba * h); }
float softCap(vec2 p, vec2 a, vec2 b, float r, float f) { return 1.0 - smoothstep(r, r + f, segDist(p, a, b)); }
float bump(vec2 p, vec2 c, vec2 r) { float e = ell(p, c, r); return e < 1.0 ? sqrt(1.0 - e) : 0.0; }
float capBump(vec2 p, vec2 a, vec2 b, float r) { float d = segDist(p, a, b) / r; return d < 1.0 ? sqrt(1.0 - d * d) : 0.0; }
vec2 uvOf(vec2 px) { return vec2(px.x / uImg.x, 1.0 - px.y / uImg.y); }
`;

const VERTEX = /* glsl */ `
${COMMON}
uniform float uDepth;
uniform vec3 uHead;
uniform float uBreath;
uniform float uSway;
uniform float uJaw;
uniform float uWide;
uniform float uRound;
uniform vec4 uArmL;
uniform vec4 uArmR;
uniform vec2 uOpen;
uniform vec2 uRaise; // shoulder raise L, R (0..1)
uniform vec2 uBody;  // lean (rotX), turn (rotY) of the upper body
varying vec2 vUv;
varying vec2 vPx;
varying float vBody;

vec3 W(vec2 px) { return vec3((px.x / uImg.x - 0.5) * uWorld.x, (0.5 - px.y / uImg.y) * uWorld.y, 0.0); }
mat3 rotX(float a) { float c = cos(a), s = sin(a); return mat3(1.0, 0.0, 0.0, 0.0, c, s, 0.0, -s, c); }
mat3 rotY(float a) { float c = cos(a), s = sin(a); return mat3(c, 0.0, -s, 0.0, 1.0, 0.0, s, 0.0, c); }
mat3 rotZ(float a) { float c = cos(a), s = sin(a); return mat3(c, s, 0.0, -s, c, 0.0, 0.0, 0.0, 1.0); }
vec3 around(vec3 p, vec3 pivot, mat3 r) { return pivot + r * (p - pivot); }

float depthAt(vec2 p) {
  float head = bump(p, HEAD_C, HEAD_R);
  float d = head * 0.95 + bump(p, NOSE, vec2(42.0, 85.0)) * 0.22 * step(0.01, head);
  d = max(d, capBump(p, NECK_T, NECK_B, NECK_RAD) * 0.55);
  d = max(d, bump(p, TORSO_C, TORSO_R) * 0.7 + bump(p, CHEST, vec2(300.0, 230.0)) * 0.12);
  d = max(d, capBump(p, SH_L, EL_L, 105.0) * 0.62);
  d = max(d, capBump(p, EL_L, WR_L, 82.0) * 0.6);
  d = max(d, bump(p, HA_L, vec2(100.0, 150.0)) * 0.62);
  d = max(d, capBump(p, SH_R, EL_R, 105.0) * 0.62);
  d = max(d, capBump(p, EL_R, WR_R, 82.0) * 0.6);
  d = max(d, bump(p, HA_R, vec2(100.0, 150.0)) * 0.62);
  return d;
}

// One arm = shoulder → elbow → wrist chain. side = -1 for the screen-left arm, +1 for the screen-right arm.
vec3 armChain(vec3 pos, vec2 p, vec2 sh, vec2 el, vec2 wr, vec2 ha, vec4 a, float open, float raise, float side) {
  float upper = softCap(p, sh, el, 118.0, 40.0);
  float hand = softEll(p, ha, vec2(118.0, 175.0), 0.5) * smoothstep(wr.y - 70.0, wr.y + 20.0, p.y);
  float fore = max(softCap(p, el, wr, 96.0, 36.0) * smoothstep(el.y - 40.0, el.y + 30.0, p.y), hand);
  float whole = max(upper, fore);
  float zArm = 0.6 * uDepth;
  vec3 S = W(sh); S.z = zArm;
  vec3 E = W(el); E.z = zArm;
  vec3 Wr = W(wr); Wr.z = zArm;
  vec3 H = W(ha); H.z = zArm;
  // hand: open palm spreads fingers slightly, wrist turns outward
  pos.x = H.x + (pos.x - H.x) * (1.0 + 0.07 * open * hand);
  pos.y = H.y + (pos.y - H.y) * (1.0 - 0.03 * open * hand);
  pos = around(pos, Wr, rotZ(side * a.w * hand));
  // forearm: lift toward the viewer, then swing outward
  pos = around(pos, E, rotZ(side * a.y * fore) * rotX(-a.z * fore));
  // whole arm from the shoulder
  pos = around(pos, S, rotZ(side * a.x * whole));
  pos.z += whole * 0.03; // arms sit in front of the torso layer
  pos.y += uBreath * 0.006 * whole;
  // shoulder raise (shrug): armour cap + whole arm ride up, fading out well before the neck
  float cap = softEll(p, sh, vec2(200.0, 170.0), 1.0) * smoothstep(150.0, 260.0, abs(p.x - NECK_B.x));
  pos.y += raise * 24.0 * (uWorld.y / uImg.y) * max(whole, cap);
  return pos;
}

void main() {
  vUv = uv;
  vec2 p = vec2(uv.x * uImg.x, (1.0 - uv.y) * uImg.y);
  vPx = p;
  float d = depthAt(p) * smoothstep(0.05, 0.5, texture2D(uMask, uv).r);
  vBody = smoothstep(0.02, 0.14, d);
  vec3 pos = W(p);
  pos.z = d * uDepth;
  float pxW = uWorld.y / uImg.y;

  // jaw layer: everything between the lip line and the chin drops while speaking
  float jawX = 1.0 - smoothstep(110.0, 150.0, abs(p.x - MOUTH.x));
  float jawY = smoothstep(MOUTH.y - 2.0, MOUTH.y + 6.0, p.y) * (1.0 - smoothstep(CHIN_Y + 10.0, CHIN_Y + 60.0, p.y));
  pos.y -= uJaw * 34.0 * pxW * jawX * jawY;
  // lips layer: spread / round
  float lips = softEll(p, MOUTH, vec2(95.0, 48.0), 0.6);
  vec3 M = W(MOUTH);
  pos.x = M.x + (pos.x - M.x) * (1.0 + (uWide * 0.1 - uRound * 0.14) * lips);
  pos.z += uRound * 0.012 * lips;

  // chest + shoulders breathing layer
  float chest = softEll(p, CHEST, vec2(420.0, 380.0), 0.8);
  pos.y += uBreath * 0.0055 * chest;
  pos.z += uBreath * 0.006 * chest;

  // head + neck layer, rotated in 3D around the neck pivot
  float headM = softEll(p, HEAD_C, HEAD_R * 1.07, 0.35);
  float neckM = softCap(p, NECK_T, NECK_B, NECK_RAD, 30.0) * (1.0 - smoothstep(NECK_T.y, NECK_B.y, p.y));
  float hw = max(headM, neckM * 0.8);
  pos.y += uBreath * 0.004 * hw;
  vec3 P = W(PIVOT); P.z = 0.25 * uDepth;
  pos = around(pos, P, rotY(uHead.x * hw) * rotX(-uHead.y * hw) * rotZ(uHead.z * hw));

  // arm layers
  pos = armChain(pos, p, SH_L, EL_L, WR_L, HA_L, uArmL, uOpen.x, uRaise.x, -1.0);
  pos = armChain(pos, p, SH_R, EL_R, WR_R, HA_R, uArmR, uOpen.y, uRaise.y, 1.0);

  // whole upper body sway around the hips
  // whole upper body: sway (in-plane), lean toward/away from the viewer, small turn — all around the hips
  vec3 HIPS = W(vec2(682.0, 2035.0)); HIPS.z = 0.3 * uDepth;
  pos = around(pos, HIPS, rotZ(uSway * vBody) * rotY(uBody.y * vBody) * rotX(uBody.x * vBody));

  gl_Position = projectionMatrix * modelViewMatrix * vec4(pos, 1.0);
}
`;

const FRAGMENT = /* glsl */ `
${COMMON}
uniform sampler2D uMap;
uniform float uTime;
uniform float uBlinkL;
uniform float uBlinkR;
uniform float uEyeGlow;
uniform float uJaw;
uniform float uWide;
uniform float uRound;
uniform float uTalk;
uniform float uReveal;
varying vec2 vUv;
varying vec2 vPx;
varying float vBody;

vec3 eyeGlow(vec3 col, vec2 p, vec2 c) {
  vec2 de = (p - c) / EYE_SIZE;
  return col + vec3(0.15, 0.55, 1.0) * exp(-dot(de, de) * 2.2) * (uEyeGlow - 1.0) * 0.8;
}

// eyelid layer: the metal plate above the eye slides down over the glowing iris
vec3 eyelid(vec3 col, vec2 p, vec2 c, float blink) {
  vec2 d = (p - c) / (EYE_SIZE * vec2(1.25, 1.6));
  float inside = 1.0 - smoothstep(0.75, 1.0, dot(d, d));
  float line = -1.0 + 2.2 * blink;
  float cover = 1.0 - smoothstep(line - 0.08, line + 0.08, d.y);
  float on = smoothstep(0.01, 0.06, blink);
  vec3 lid = texture2D(uMap, uvOf(p - vec2(0.0, EYE_SIZE.y * 2.3))).rgb * 0.82;
  col = mix(col, lid, inside * cover * on);
  float lash = exp(-pow((d.y - line) * 9.0, 2.0)) * inside * on;
  return col * (1.0 - 0.55 * lash);
}

void main() {
  vec3 col = texture2D(uMap, vUv).rgb;
  col = eyeGlow(col, vPx, EYE_L);
  col = eyeGlow(col, vPx, EYE_RR);
  col = eyelid(col, vPx, EYE_L, uBlinkL);
  col = eyelid(col, vPx, EYE_RR, uBlinkR);

  // mouth cavity layer: the thin band at the lip line is what the jaw stretches open
  vec2 md = (vPx - (MOUTH + vec2(0.0, 2.0))) / vec2(MOUTH_HW * (0.92 + 0.12 * uWide - 0.3 * uRound), 5.5);
  float cav = (1.0 - smoothstep(0.55, 1.0, dot(md, md))) * smoothstep(0.03, 0.2, uJaw);
  vec3 inner = vec3(0.01, 0.02, 0.045) + vec3(0.0, 0.45, 0.85) * uTalk * 0.35 * exp(-dot(md, md) * 1.5);
  col = mix(col, inner, cav * 0.94);

  // holographic integration: soft frame, background dimmed toward the scene's navy
  float frame = smoothstep(0.0, 0.2, min(vUv.x, 1.0 - vUv.x)) * smoothstep(0.0, 0.08, 1.0 - vUv.y) * smoothstep(0.0, 0.16, vUv.y);
  vec2 rc = (vUv - vec2(0.5, 0.56)) * vec2(1.0, 0.7);
  float radial = 1.0 - smoothstep(0.22, 0.6, length(rc));
  float body = smoothstep(0.12, 0.7, texture2D(uMask, vUv).r);
  float alpha = frame * mix(mix(0.04, 0.34, radial), 1.0, body);
  col = mix(col * vec3(0.32, 0.45, 0.78), col, body);

  // scan light travelling up the body + fine scanlines
  float band = exp(-pow((fract(uTime * 0.065) * 1.3 - 0.15 - vUv.y) * 55.0, 2.0));
  col += vec3(0.1, 0.6, 1.0) * band * 0.14 * body;
  col *= 0.975 + 0.025 * sin(vPx.y * 1.7);

  // materialise from the head down on first load
  float front = uReveal * 1.25;
  float shown = 1.0 - smoothstep(front - 0.06, front, 1.0 - vUv.y);
  float edge = exp(-pow((1.0 - vUv.y - front + 0.03) * 40.0, 2.0)) * step(uReveal, 0.999);
  col += vec3(0.2, 0.8, 1.0) * edge * 0.9;
  alpha *= shown;
  if (alpha < 0.004) discard;
  gl_FragColor = vec4(col, alpha);
  #include <tonemapping_fragment>
  #include <colorspace_fragment>
}
`;

export function createImageRigMaterial(map: THREE.Texture, mask: THREE.Texture): THREE.ShaderMaterial {
  return new THREE.ShaderMaterial({
    vertexShader: VERTEX,
    fragmentShader: FRAGMENT,
    transparent: true,
    depthWrite: true,
    uniforms: {
      uMap: { value: map },
      uMask: { value: mask },
      uImg: { value: new THREE.Vector2(R.size[0], R.size[1]) },
      uWorld: { value: new THREE.Vector2(IMAGE_RIG_WORLD_WIDTH, R.worldHeight) },
      uDepth: { value: 0.42 },
      uTime: { value: 0 },
      uHead: { value: new THREE.Vector3() },
      uBreath: { value: 0 },
      uSway: { value: 0 },
      uJaw: { value: 0 },
      uWide: { value: 0 },
      uRound: { value: 0 },
      uArmL: { value: new THREE.Vector4() },
      uArmR: { value: new THREE.Vector4() },
      uOpen: { value: new THREE.Vector2() },
      uRaise: { value: new THREE.Vector2() },
      uBody: { value: new THREE.Vector2() },
      uBlinkL: { value: 0 },
      uBlinkR: { value: 0 },
      uEyeGlow: { value: 1 },
      uTalk: { value: 0 },
      uReveal: { value: 0 },
    },
  });
}
