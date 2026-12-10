# RAMADAN J.A.R.V.I.S. — Avatar & Holographic Workspace (Phase 1.5 prototype)

## Status of the character asset (verified)
- The original robot (`/avatar/original/robot-original-1024.jpg`, sha256 starts `9a66f28a7e0adec6`) is a **flat 1024×1024 JPEG**, head + shoulders only. It is NOT a 3D model: no mesh, skeleton, blendshapes or textures.
- Backups: `/app/assets_backup/robot-original-1024.jpg` (byte-identical), `jarvis-waist-up-master.png`, `outpaint-raw-848x1264.jpg`, `jarvis-mask-full.png`.
- `/avatar/jarvis-waist-up.jpg` (1365×2035): the original's 1024 px is pasted **pixel-for-pixel** at (170, -6) and blended into an AI outpaint, so face, eyes, head and armour are unchanged (mean abs diff in face region = 0.0). The torso below the upper chest, both arms, both hands and the side background are AI-generated to match.
- `/avatar/jarvis-mask.png` (half resolution): silhouette = procedural body shapes ∪ metal-pixel detection in head/hand regions.

## Architecture (frontend/src/avatar)
- `rig.ts` — `RigChannels` (renderer-agnostic animation contract), landmark config (px), `AVATAR_SOURCE` switch.
- `controller.ts` — `AvatarController`: blink scheduler (2.5–6 s, double blinks), head wander + pointer follow + `lookAt`, breathing (4.2 s), sway, gestures (`rest/open/explain-*/present-*`), moods (`idle/listening/thinking/speaking`), `speak(text)` (silent subtitled Turkish lip-sync), `poseOverride` (pose preview/tuning). Exposed as `window.__jarvis` for testing.
- `visemes.ts` — Turkish grapheme → 14 visemes (Oculus-style names), timed track (`VisemeKey {t, open, wide, round}`). A TTS engine can later supply its own timed track in the same shape.
- `imageRigShader.ts` + `ImageRigAvatar.tsx` — **2.5D WebGL renderer**: 300×450-segment mesh (180×270 on mobile/software GPUs); procedural depth field gives real Z; weighted deformer layers: head+neck (3D rotation around neck pivot), jaw, lips (spread/round), eyelids (fragment layer), mouth cavity, chest breathing, shoulders, upper arms, forearms (in-plane + lift toward viewer), wrists, hands (open palm spread). Not CSS.
- `GltfAvatar.tsx` — future real-3D renderer consuming the SAME channels (Mixamo/VRM/RPM bone aliases + ARKit/Oculus morph names). Activate via `AVATAR_SOURCE = { kind: "gltf", url: "/avatar/jarvis.glb" }`.

## Known limits of 2.5D
Individual finger articulation, real profile views (>~12° head turn), arms crossing the body and true occlusion are impossible from one image. These need the rigged model below.

## Required for real 3D (next phase, needs user approval)
- File: `.glb` (or VRM 1.0), ≤ 15 MB, ≤ 100k triangles, PBR textures ≤ 2K–4K.
- Skeleton: humanoid (Hips…Spine2, Neck, Head, LeftEye/RightEye, shoulders, upper/lower arms, hands + 15 finger bones per hand).
- Face: ARKit 52 blendshapes (eyeBlinkLeft/Right, jawOpen, mouthFunnel, mouthPucker, mouthStretch…) or 15 Oculus visemes (viseme_aa, viseme_E, viseme_I, viseme_O, viseme_U, viseme_PP, viseme_FF, viseme_DD, viseme_kk, viseme_CH, viseme_SS, viseme_nn, viseme_RR, viseme_TH, viseme_sil).
- Paths: (a) 3D artist in Blender / Character Creator 4 + Headshot from this exact portrait (most faithful; paid, ~1–3 weeks); (b) AI image-to-3D (Meshy / Tripo / Rodin) → auto-rig (AccuRig / Mixamo) → blendshapes (Faceit) — faster, lower face fidelity.

## Workspace (frontend/src/holo, pages/Workspace.tsx)
- `/` = holographic workspace; `/panel` = previous dashboard (kept so no Phase-1 feature is lost).
- One continuous vertical world: zone 0 Core (robot), zone 1 Operations (live counters + audit stream), zone 2 Archive (static feasibility report). Camera moves with scroll; DOM and WebGL share `framing.ts`.
- No fixed menus/cards: typed commands (`commands.ts`, keyword parser, no AI) open panels in 4 slots around the robot with light beams to shoulder/hand anchors; robot looks toward + presents the panel. Panels close on X, Esc, "panelleri kapat", or auto-close after task completion (create-task: 9 s; approvals: 4.5 s after last decision). Hover pauses auto-close.
- Mic button disabled (no microphone/camera/PC control in this phase).

## Behavior engine (Aşama 3 · steps A + C, revised 2026-11-05)
- `avatar/behaviors.ts`: keyframed clips in 4 phases (hazırlık → hareket with slight overshoot → tutma → bitiş): `wave` (3.4 s, armR, forearm out+up, 3 wrist swings, head looks/tilts toward the hand), `open-arms` (3.3 s), `shrug` (2.2 s, shoulders up 48 px, head roll 7°), `stop` (2.8 s, priority 3), `happy` (2.5 s, open hands + shoulder bounces), `nod` (1.5 s, two nods ~7°), `shake` (1.75 s, ±10°).
- Limits verified on screen (SAFE in controller.ts): head yaw ±0.21 / pitch ±0.14 / roll ±0.14, shoulder ±0.3, elbow ±0.65, raise ≤ 2 (×24 px), lift ≤ 0.78, wrist ±0.5, lean ±0.05, turn ±0.08.
- `play(name)` → "played" | "queued": clips claim only the parts they really move (head accents on arm clips are layered, not claimed, so nod/shake can play during a wave); same clip restarts; a clip blocked by a higher-priority one waits in a 1-slot queue (3 s) and plays when the limb frees up.
- Arms follow with a spring (critically damped at rest; stiffer with slight overshoot while a clip runs).
- Mood layers: listening head tilt ~6° + nods ~3°; speaking beats use the visible in-plane elbow swing, alternate hands at punctuation, head tilts ~5° at the end of a question.
- Triggers (Workspace.tsx): sign-in → wave; task created/updated → nod; task completed (by command) → happy; new security threat event → stop. Commands (commands.ts GESTURES, checked first): "el salla"/"selam"/"merhaba" → wave, "kollarını aç" → open-arms, "omuz silk"/"bilmiyorum" → shrug, "evet" → nod, "hayır" → shake, "dur" (whole command only; "durum" stays system status) → stop, "sevin"/"mutlu ol" → happy.
- Task completed via the panel's ✓ button does not trigger "happy" (panels have no controller access) — commands only.
- 2.5D limit: no overhead wave, no fingers, no upright palm in front of the chest.
