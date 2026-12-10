# RAMADAN J.A.R.V.I.S. — Roadmap notes

Rule from the user: keep the user's 14-phase roadmap unchanged; never start the next phase without explicit approval.
The full 14-phase text is NOT stored in this repo — ask the user before assuming phase numbers.

## Current work: Aşama 3 — Tasarım ve arayüz: built 2026-11-03 (compile checks only; user deferred all test rounds, EXE build and device tests to the final phase). Awaiting user approval.

Final phase (user's order): full system scan report (done / missing / to test) → test round → EXE packaging → real device tests.

## Windows masaüstü dönüşümü (Tauri 2, multi-platform-ready) — built + tested 2026-11-03, awaiting user approval
Next candidates (need approval): cloud bridge + device pairing, account link, sync, step-up approval, mobile app (see memory/ARCHITECTURE.md). Aşama 3 design scope (proposed earlier) is still awaiting approval.

## Aşama 2 — Güvenlik ve temel sistem (completed)
Closed on 2026-11-03: full backend suite 19/19, typecheck clean, public-URL curl smoke + browser flow clean.

## Deferred suggestions (NOT approved, do NOT build until the user assigns them)
Proposed at the end of Aşama 2; user asked to park them under their related phases:
| Suggestion | Related area / phase | Notes |
|---|---|---|
| IP Engelleme (block an IP from the security panel) | Security hardening (later security phase) | Needs blocklist collection + middleware check + audit event |
| Oturum Listesi (active sessions, remote sign-out) | Security hardening (later security phase) | `sessions` collection already stores ip + user_agent |
| Yapay Zekâ Mesaj Paneli (free-form AI answers) | AI / LLM phase | Emergent LLM key; GPT-5.x or Claude |
| Türkçe Ses (TTS + real lip-sync) | Voice phase | ElevenLabs multilingual; visemes.ts already accepts a timed track |

Other earlier pending items (also awaiting approval): true 3D avatar (keep 2.5D as fallback), live animation settings panel, Windows PC control agent, Firebase e-commerce, microphone/camera.
