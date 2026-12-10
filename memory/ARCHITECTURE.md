# RAMADAN J.A.R.V.I.S. — Multi-platform architecture (decided 2026-11-03)

## User decisions (binding)
- Shell: **Tauri 2** (Windows now; Android / iOS / tablet later from the same UI code).
- Phone ↔ PC: **cloud bridge** — the PC connects OUT to the cloud, no router ports opened; works from anywhere.
- Data: **cloud = primary copy (single account), PC = local copy** that works offline and syncs when online.
- Risky commands from phone: **re-authenticate on the phone (password / biometrics)** + audit log entry.
- Priority: finish the Windows desktop app first; mobile app is a LATER phase. Keep robot, UI, files, working features.
- Must stay light (low-end PCs), sync must be secure, no scope growth without approval.

## One code base, three runtimes
| Runtime | Backend | Data | Status |
|---|---|---|---|
| Cloud (Emergent deploy) | backend/ `JARVIS_MODE=cloud` | Mongo (cloud) | running (web preview) |
| Windows desktop | same backend `JARVIS_MODE=desktop` via desktop/core/jarvis_core.py | private mongod in %LOCALAPPDATA% | built + tested (this phase) |
| Android / iOS / tablet | none (client only) | talks to cloud API | later phase |

Same Pydantic models, same collections, same auth/RBAC/CSRF/audit. `GET /api/meta` → {mode, api_version, instance_id}
lets every client verify it talks to a compatible JARVIS (`API_VERSION` = 1, bump only on breaking changes).

## Built in this phase
- `backend/lib/config.py` mode switch; proxy headers trusted only in cloud; cookie flags configurable.
- `backend/lib/desktop.py` loopback Host allow-list (anti DNS-rebinding) + same-origin SPA serving.
- `backend/routers/meta.py` instance identity (`instance` collection, `_id: "self"`).
- Desktop first-run admin setup: `GET/POST /api/auth/setup` (desktop only, atomic, closes forever).
- desktop/ : Tauri 2 shell (no IPC commands, navigation locked to 127.0.0.1:<port>), PyInstaller core (36 MB),
  bundled mongod (0.25 GB cache), NSIS installer, GitHub Actions Windows build.

## Planned next steps (each needs user approval)
1. **Cloud bridge** — PC keeps an outbound WebSocket to the cloud; cloud relays phone commands; PC answers.
   Device pairing: one-time code shown on the PC → per-device token (sha256 stored, revocable), like agent enrollment.
2. **Account link** — desktop local admin linked to the cloud account (single sign-in across devices).
3. **Sync** — records carry `id` (uuid, already), `updated_at`, `origin_instance_id`, `version`; last-writer-wins
   per record + append-only audit; sync over HTTPS with the device token; audit events never overwritten.
4. **Step-up approval** — high/critical actions from a phone require fresh re-auth (password/biometric) within
   the approval TTL; recorded as `action.step_up_verified` in audit.
5. **Mobile app** — Tauri 2 mobile targets reusing the React UI (touch layout), talking only to the cloud API.
