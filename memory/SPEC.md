# RAMADAN J.A.R.V.I.S. — Living Spec

## Product
Turkish-language cinematic HUD control panel. Two layers:
1. **Static feasibility report** (`GET /api/report`) — sections, architecture, roadmap, risk matrix. Content is static by design.
2. **Phase 1 operations (REAL, MongoDB-backed)** — Tasks, Windows agent registry + heartbeat, safe-action approval queue, plugin/capability registry, append-only audit log, live system status.

Hard boundary for Phase 1 (user mandate): NO LLM, Firebase, microphone, camera, telephony, or real PC control. Approved actions are recorded only (`execution_status = "not_executed"`), never dispatched. Every external service is reported `not_connected`.

## Endpoints (all under /api)
- `GET /system/status` — counters computed from DB + external_services (all not_connected), computer_control_enabled=false
- Tasks: `POST /tasks` (201; title, description, priority low|medium|high, due_date YYYY-MM-DD|null), `GET /tasks?status=`, `GET /tasks/{id}`, `PATCH /tasks/{id}/status`, `PATCH /tasks/{id}` (TaskUpdate: title?, priority?, due_date?, clear_due_date) → audit `task.updated`
- Agents: `POST /agents/register` (header `X-Enrollment-Key` = one-time code from admin `POST /agents/enrollments`; the old shared AGENT_ENROLLMENT_KEY is no longer accepted; returns one-time `agent_token`, only sha256 stored), `POST /agents/{id}/heartbeat` (header `X-Agent-Token`), `GET /agents`, `GET /agents/{id}`. Status: online if heartbeat ≤ AGENT_OFFLINE_SECONDS (90), else offline; never_seen before first beat.
- Actions: `POST /actions` (agent must exist; risk derived from kind: fs.read low, browser.navigate medium, fs.write/process.* high, fs.delete critical; TTL ACTION_APPROVAL_TTL_MINUTES=15), `GET /actions?status=`, `GET /actions/{id}`, `POST /actions/{id}/decision` (approved|rejected; high/critical approval requires `confirm_target` == target else 400; non-pending → 409). Stale pending auto-expire on read.
- Plugins: `POST /plugins` (slug unique → 409), `GET /plugins`, `GET/PATCH/DELETE /plugins/{id}` (PATCH body `{enabled}`), `POST /plugins/{id}/capabilities`, `DELETE /plugins/{id}/capabilities/{key}`, `GET /capabilities`. High/critical capabilities forced requires_approval=true.
- Audit: `GET /audit?entity_type=&entity_id=&limit=` — every mutation writes an event; no update/delete API.

## Collections
`tasks`, `agents` (token_hash never returned), `actions`, `plugins` (capabilities embedded), `audit_events`. Indexes in backend/lib/db.py.

## Frontend
**`/` = holographic workspace (pages/Workspace.tsx)** — animated 2.5D WebGL robot + command bar + dynamic panels; full details in memory/AVATAR.md. Commands: "görev ekle: X", "görevleri aç", "onay bekleyenleri göster", "ajanlar", "eklentiler", "denetim", "sistem durumu", "konuşma demosu", "panelleri kapat", "rapor". Debug: `window.__jarvis` (AvatarController; `poseOverride`, `speak`).
**`/panel` = previous dashboard (Home.tsx)**, kept for full plugin/capability forms. Sidebar group "OPERASYON · CANLI VERİ": Görevler, Windows Ajanları, Onay Merkezi, Eklentiler, Denetim Kaydı (components/ops/*). Overview system-status card, topbar date/API status and footer sync time are live from `/system/status`. Voice button disabled ("BAĞLI DEĞİL"); export downloads report JSON. TS mirrors of Pydantic models in `frontend/src/lib/ops.ts`.

## Auth (Phase 2)
- Users collection `users` (Argon2id `password_hash`), roles `admin` | `operator`. First admin seeded from backend/.env (ADMIN_USERNAME / ADMIN_PASSWORD) if no admin exists. Credentials: memory/test_credentials.md.
- Endpoints: POST /api/auth/login, POST /api/auth/logout, GET /api/auth/me, POST /api/auth/password; admin: GET/POST /api/users, PATCH /api/users/{id} {disabled}.
- Server-side sessions (`sessions`, sha256 token hash, TTL): cookie `jarvis_session` HttpOnly+Secure+SameSite=Strict, idle 30 min (SESSION_IDLE_MINUTES), absolute 8 h (SESSION_MAX_HOURS). CSRF: cookie `jarvis_csrf` must be echoed in `X-CSRF-Token` on every unsafe method (frontend lib/api.ts does it).
- Origin policy: CORS_ORIGINS allow-list (+ same-origin); middleware rejects any /api request with a foreign Origin (403).
- Brute force (`login_attempts`, TTL 1 h): 5 failures/username or 20/IP in 15 min → 429.
- Authorization: all data routes need a session (router-level `require_user`); admin-only: action decisions, every plugin mutation, agent enrollments/revoke/rotate, users, /api/status. Operators: read + tasks + propose actions.
- Agents: per-machine one-time enrollment codes (`agent_enrollments`, 24 h, single use) replace the shared key; per-agent token (sha256) revocable (POST /api/agents/{id}/revoke) and rotatable (POST /api/agents/{id}/rotate-token).
- Audit events added: auth.login_succeeded/failed/locked, auth.logout, auth.session_expired, auth.password_changed, authz.denied, security.csrf_rejected, security.origin_rejected, security.agent_enrollment_rejected, security.agent_auth_failed, user.created/disabled/enabled, agent.enrollment_created/revoked/token_rotated.
- Live security feed (admin): GET /api/security/events → counts_24h (active_sessions = not expired AND seen within the idle window) + newest security events + threat_events; UI polls every 4 s, toasts new threats, HUD badge `N GÜVENLİK OLAYI` (opens panel), robot warns (throttled 20 s). Panel command: 'güvenlik olayları'.
- Account panel ('şifre değiştir'): change own password (POST /api/auth/password, ≥12 chars, other sessions revoked); admins list/create/disable users.
- Logout clears the local session first (polling stops) and then calls POST /api/auth/logout.
- HUD phase badge: `AŞAMA 2 · GÜVENLİK` (testid hud-phase). Deferred suggestions and roadmap rules: memory/ROADMAP_NOTES.md.
- UI: signed-out `/` shows the holographic login panel next to the robot (command bar hidden); HUD shows user + role + ÇIKIŞ; `/panel` requires a session.

## Desktop (Windows) — Electron shell, the one actually built and shipped (desktop/electron/README.md)
- `desktop/electron/`: Electron 33.2.1 window on the configured JARVIS server + NSIS per-user installer (desktop + Start menu shortcuts, uninstaller `Kaldir.exe`). Built on Linux by `scripts/build-win.sh` → `dist/JARVIS-Setup-<v>.exe` + candidate `releases/<v>/{release.json,.sha256}`; never publishes. Optional Authenticode signing via `CODESIGN_PFX`/`CODESIGN_PFX_PASSWORD` (`scripts/sign-file.sh`, osslsigncode, DigiCert timestamp).
- Publish gate: `scripts/publish-release.sh <v>` copies the candidate to root `release.json` only if `releases/<v>/SECURITY.md` starts with `Durum: DOĞRULANDI` and the exe still matches its SHA-256.
- API (public, read-only): `GET /api/desktop/version` (published manifest), `GET /api/desktop/releases/{version}` (published versions only; newer candidates 404), `GET /api/desktop/download`.
- App: menu Güncellemeleri Kontrol Et (SHA-256 + host allow-listed download, `/S /UPDATE`), Sunucu Adresi, Hakkında window (official SHA-256 of this version from the server, copy, "Dosyayı doğrula…" hashes a local installer and compares). Published: 1.0.0 (unsigned). Candidate: 1.0.1 (unsigned, awaiting VirusTotal). GitHub: private archive repo only; updates keep coming from the JARVIS server.

## Desktop (Windows) — Tauri 2 scaffold, not shipped (see memory/ARCHITECTURE.md, desktop/README.md)
- Same backend in `JARVIS_MODE=desktop`, started by `desktop/core/jarvis_core.py` (PyInstaller → `jarvis-core.exe`) with a private mongod (`--wiredTigerCacheSizeGB 0.25`), bound to 127.0.0.1 on a free port chosen by the shell; data in `%LOCALAPPDATA%\com.ramadan.jarvis\{db,logs,backups}`.
- The core also serves `frontend/dist` (same origin → relative /api calls unchanged). Host header must be 127.0.0.1/localhost (TrustedHost); X-Forwarded-* ignored (`JARVIS_TRUST_PROXY=false`).
- Public `GET /api/meta` → {app, version, api_version (1), mode cloud|desktop, instance_id, platform, server_time}; shell polls it for readiness.
- First-run: `GET /api/auth/setup` → {needs_setup, mode}; `POST /api/auth/setup` {username, display_name, password≥12} creates the first admin + signs in — desktop only, only while no admin exists, atomic via `instance.setup_done`; cloud always 409. UI: LoginPanel shows `setup-panel` instead of `login-panel`.
- Shell (`desktop/src-tauri/src/main.rs`): boot screen (`desktop/splash`), navigation locked to the core URL, no IPC commands, single instance; on exit sends `shutdown` on the core's stdin (core stops uvicorn then mongod), force-kill after 10 s; core also exits if the shell PID disappears; mongod is in a kill-on-close job object on Windows.
- Build: `desktop/scripts/build-windows.ps1` or GitHub Actions `.github/workflows/desktop-windows.yml` → NSIS installer (per-user, Turkish/English). Tests: `backend/tests/test_desktop_core.py`.

## Aşama 3 — Tasarım ve arayüz (built 2026-11-03; only compile checks run, test round deferred to final phase by user)
- Interaction model: the user talks only to JARVIS (command bar; mic still disabled). JARVIS opens the right panel itself and panels close themselves: after the job (`autoCloseMs`) or after 30 s without attention (`PANEL_IDLE_MS`, hover/focus pauses). Esc / "panelleri kapat" clears all.
- Robot moods: idle, listening (command bar focused), thinking (parsing), working (API call running, new), speaking. `MoodIndicator` (testid mood-indicator, data-mood) above the command bar + HUD label; `working` = head looks down, fast eye-glow pulse, amber orb.
- Message area: `MessageDock` (testid message-dock) shows "SEN · <command>" + JARVIS's live line, tagged "YEREL KOMUT · YAPAY ZEKÂ BAĞLI DEĞİL". Session-only history in `holo/conversation.ts`, panel "konuşma geçmişi" (kind conversation). Cleared on sign-out. No AI.
- Task commands (holo/commands.ts, dates resolved with server `today` from /system/status): "görev ekle: X, yüksek öncelik, yarın" (also "öncelik düşük", "son tarih cuma", "15.11", "3 gün sonra", "haftaya"); "X görevini başlat|tamamla|iptal et|yeniden aç"; "görev güncelle: X, öncelik yüksek, son tarih yok"; "X görevinin önceliğini yüksek yap"; "X görevinin son tarihini yarın yap"; filters "bugünkü görevler", "geciken görevler", "yüksek öncelikli görevler". Name matching: exact title, else contains; 0 or >1 hits → JARVIS asks and opens the board.
- Task board panel: groups SÜRÜYOR / YAPILACAK / SON TAMAMLANAN, priority bar + tag, due chip (Bugün / Yarın / N gün kaldı / N gün gecikti), late counter, sorted by due date then priority.
- Management: "yönetim" → Yönetim Merkezi tiles (approvals, agents, plugins, security 24 h*, users*, audit; *admin only) → tap opens that panel via JARVIS.
- Boot sequence overlay (1.9 s, skipped with reduced motion). HUD phase badge "AŞAMA 3 · ARAYÜZ".

## Settings Center (Ayarlar Merkezi) — /ayarlar/:category
Entry: animated 3D gear (holo/SettingsGear.tsx, own R3F canvas) right of the robot on the main screen (mobile: top-right), or the text command "ayarlar". Hidden while a right-slot panel is open. Page: pages/Settings.tsx, sections in src/settings/*. Types mirrored in frontend/src/lib/settings.ts ↔ backend/models/settings.py.

Categories and what is REAL vs. honestly labelled "not connected":
- A Genel (per user, `user_settings`): display name (PATCH /settings/profile), language (tr only), accent (Settings Center only), boot animation, greeting, subtitles, gear rotation, panel idle seconds, startup panel — all applied in Workspace.tsx.
- B Yapay Zekâ Sağlayıcıları / C Model Yönetimi / D API (admin writes, `ai_providers` + `system_settings.ai_default`): built-in RouteLLM (slug ramadan-jarvis-routellm, https://routellm.abacus.ai/v1/chat/completions, model route-llm), OpenAI, Emergent universal key (EMERGENT_LLM_KEY). Custom OpenAI-compatible providers CRUD. Keys Fernet-encrypted (SETTINGS_ENCRYPTION_KEY), only `key_mask` returned, never logged/audited. POST /ai/providers/{id}/test sends one real tiny chat request. Built-ins cannot be deleted. Jarvis chat is NOT wired to a model yet (user decision).
- D Hafıza: `memory_entries` CRUD per user + /memory/search (entries + tasks) + /memory/overview. Conversation history is session-only (labelled). AI doesn't use memory yet (labelled).
- E Ajanlar: `ai_agents` profiles CRUD (runtime: not_connected) + /ai-agents/machines real Windows-agent status & action stats.
- F İnternet: permission toggles (`system_settings.internet`), every service shown "BAĞLANTI YOK"; capability registry list.
- G Bilgisayar / L Güvenlik: `system_settings.permissions` — ENFORCED in POST /actions (fs.read/write/delete, process.*, browser.navigate → 403 + audit `security.permission_blocked`); desktop/mouse have no executor (labelled). Security prefs (toasts, robot warning) applied in Workspace; read-only runtime policies; password change.
- H Ses: mic list via getUserMedia/enumerateDevices; voice reply = browser speechSynthesis tr-TR (real, no external service) with rate/volume/voice; voice input "BAĞLI DEĞİL".
- I Otomasyon: `automations` (daily/weekly/monthly(1-28)/once, timezone) → when due a real task is added (`automation_runs` history). Triggered by platform cron `.emergent/crons.yml` (*/15, POST /api/cron/automations, Bearer WEBHOOK_CRON_SECRET, idempotent via `cron_runs`) and lazily on GET /system/status + GET /automations. Atomic claim on next_run_at.
- J Entegrasyonlar: external services status, AI provider status, plugin registry add/enable/delete.
- K APK: upload (admin, ≤150 MB, .apk validated: AndroidManifest.xml + .dex) into GridFS bucket `apk_files`; manifest parsed (package, versionName/Code, minSdk) by lib/apk.py; download, label/notes, delete; device_status always not_connected.


## Phase 4 — real chat, long-term memory, natural voice, hardware/storage (category ids in /ayarlar/:id)
Categories now: genel, yapay-zeka (provider cards + Etkin switch + test), model (default provider/model + real chat test), api, uzun-hafiza, hafiza, konusma, ses, donanim, depolama, ajanlar, internet, bilgisayar, otomasyon, entegrasyonlar, apk, guvenlik.
- Provider consistency: chip shows DEVRE DIŞI when enabled=false (even if last test ok); default can only be an enabled provider with a key and a listed model (400); disabling or clearing the key of the default provider → 409. lib/llm.complete() is the single call path for tests AND chat.
- Chat: POST /api/chat (routers/chat.py) on system ai_default. Workspace sends "unknown"/"say" commands there when GET /chat/status.connected; task/panel/gesture commands stay local. HUD + dock show "YAPAY ZEKÂ · provider · model". /system/status llm service row is dynamic.
- Memory: `chat_messages` (persistent per user, archive in uzun-hafiza with search/delete/clear). Each reply gets: memory entries (keyword hits first, up to 25), last N turns (conversation.history_turns), keyword-matched older messages. Model marks durable facts with [[HATIRLA: …]] → stored as memory_entries source="auto" (or only on explicit "hatırla" when auto_memory off). GET /chat/recall?q= previews what would be recalled.
- Voice: POST /api/tts (OpenAI tts-1/tts-1-hd via EMERGENT_LLM_KEY, in-process LRU cache) → audio/mpeg. Female: nova, shimmer, coral, sage; male: onyx, echo, ash, fable. lib/speech.ts: sentence chunks, pause_ms between sentences, prefetch next sentence when continuous_voice; browser engine supports pitch. Lip-sync/subtitles start with the first sound. Settings `voice` + `conversation` sections in user_settings.
- Hardware/storage: GET /api/machine/hardware, /api/machine/storage (psutil; cgroup CPU/memory limits; nvidia-smi if present; disks from psutil; Mongo dbStats). These describe the JARVIS server machine; the browser card shows navigator/WebGL facts. Windows PC data requires the desktop app (not yet).

## Phase 5 — JARVIS manages + audits itself (routers/assistant.py, lib/diagnostics.py, settings category "denetim")
- POST /api/assistant/command {message}: diagnostic questions ("Sistemde çalışmayan bir şey var mı?") → real diagnostics; otherwise keyword gate (setting noun + verb) → Emergent gemini-3-flash turns the sentence into whitelisted ops (JSON) → server validates each op (pydantic ranges/enums). Levels: personal (voice.*, conversation.*, general.*) applied immediately + re-read from DB (verified); system (ai.default, ai.provider_enabled, automation.enabled, permissions.*, internet.*, security.*) → PendingAction (admin only, except automation.enabled); critical (memory.clear_all, chat.clear_history, ai.provider_clear_key) → always PendingAction; refused in chat: passwords, API keys, user accounts. Ops are applied through the same route functions the Settings Center uses (same validation/audit). Audit actor "jarvis:<username>".
- Pending: `assistant_pending` (15 min TTL), GET /assistant/pending, POST /assistant/pending/{id}/confirm|cancel (owner only; role re-checked on confirm; 409 if already resolved, 410 expired). Frontend: sonner toast with Onayla/İptal (lib/assistant.ts promptPending) + list in Ayarlar › Sistem Denetimi.
- Diagnostics: POST /assistant/diagnostics, GET /assistant/diagnostics/latest (`diagnostic_runs`). Real checks: every provider LLM call (parallel), key decryption, default model, memory write→recall→delete, TTS synthesis, hardware/storage/Mongo ping, automation overdue/unscheduled, permission map, chat setting; static NOT_IMPLEMENTED rows; browser playback = untestable. Statuses: ok/failing/connection_error/not_configured/not_implemented/untestable. Safe auto-repairs: stale provider status → error, process overdue automations, reschedule, TTS failure → personal engine=browser. Broken default model → pending switch to a working provider.
- Workspace: settings/diagnostic sentences go to /assistant/command before parseCommand (except lines starting with "görev"); not handled → normal flow / chat.

## Fix pack 2026-11-06 (security + chat-command fixes; see AUDIT_REPORT_2026-11-06.md)
- Diagnostics: POST /assistant/diagnostics and GET /diagnostics/latest are admin-only; atomic global cooldown (DIAG_COOLDOWN_SECONDS, default 60, lock doc `instance._id=diagnostics_lock`) → 429; chat diag question during cooldown returns the last summary. Diagnostic trigger needs a subject (sistem/jarvis/kendin…) + a problem word and no code words ("Kodumda hata var mı?" no longer runs it). Self-heal pendings only for admins.
- /machine/hardware and /machine/storage: admin-only (UI shows a notice to operators).
- Automations: PUT / PATCH enabled / POST run / DELETE only by creator (`created_by`) or admin (403 + audit authz.denied); manual run is audited.
- Secrets: lib/redact.py (server) + src/lib/redact.ts (browser) mask passwords/API keys as `[GİZLENDİ]`. The browser masks before sending; /chat masks the message, history sent to the model, the reply and auto-memory facts; ChatReply.redacted = count. /assistant/command refuses password-change sentences locally (no LLM) and refuses masked keys.
- Password policy: UserPublic.must_change_password. Login with a password < 12 chars sets the flag; require_user then returns 403 on every data route (only /auth/me, /auth/password, /auth/logout work); UI shows `force-password-panel`; changing the password clears the flag (new ≠ current). Owner password is not stored in memory files.
- Chat setting commands: server-only keyword gate on stems (izn/izin, erişim, araştırma, bildirim, dosya, fare, klavye, internet, web, yavaş, konuş…); the client no longer pre-filters (every non-"görev" line goes to /assistant/command first). Non-admins never get a pending they could not apply; confirm re-checks role (403). Out-of-range values are refused with the real limit ("izin verilen aralık 0.5–2"), the LLM is told not to clamp and the server cross-checks the numbers the user said. apply_op never raises (missing provider/automation → failed change).
- UI: desktop reply dock moves above the open suggestion chips; phone HUD (≤600 px) shows the API state as a dot, hides role (and name ≤400 px) so ÇIKIŞ always fits.

## UI + voice pack 2026-11-06
- Main screen is voice-only: MessageDock / subtitles removed (no reply text ever; voice off → one info toast). `voice.voice_reply` default is now True. Conversation history panel (typed "konuşma geçmişi") still lists the session.
- Quick-action chips (SUGGESTIONS) removed; MoodIndicator (BEKLEMEDE…) stays; typed commands unchanged.
- Microphone: src/lib/voiceInput.ts — browser Web Speech API (SpeechRecognition / webkitSpeechRecognition, tr-TR, interim text shown in the input, final text → runCommand). getUserMedia first on the saved `voice.microphone_id` (falls back to default) for the real permission prompt; every failure shows its real Turkish reason (permission / no device / busy / iframe / no-speech / network / unsupported browser). Starting the mic stops JARVIS speaking (barge-in). Works in desktop Chrome/Edge; not in Firefox/Safari/WebView2.
- Speech text ≠ screen text: speech.ts `toSpeech()` turns "J.A.R.V.I.S." into "Jarvis" (keeps the sentence end) and ALL-CAPS words ≥4 letters into normal words ("RAMADAN" → "Ramadan"). Greeting waits until the user's voice settings are loaded.
- Settings Center: page never scrolls; header + category menu fixed, only `.sc-main` scrolls; scrollbars hidden (nav scrolls internally only on short windows).
- Settings gear: fixed bottom-right (desktop right 34 / bottom 18; ≤900 px right 8 / bottom 104 above the command bar).
- Display names of both admin accounts set to "RAMADAN" (usernames unchanged). Diagnostics: "Sesli komut (mikrofon)" is now an `untestable` (browser-verified) check instead of not_implemented.

## Uygulama Merkezi + Uzman Ajanlar (2026-11-06) — /uygulamalar, /uygulamalar/:slug
Owner decisions: an agent whose platform is NOT connected stays fully on standby (enqueue → 409 "Ajan beklemede…"); NO sample/test data anywhere.
Approvals only from the Onay Merkezi panel (admin). Two runtimes: cloud worker + Windows desktop agent, JARVIS picks automatically.
- Code: backend/lib/hub/{catalog.py (platforms, fields, agents, ops), connectors.py (API connector, live connectors, OAuth manager, Playwright browser worker),
  engine.py (agent registry/manager, connection manager, Fernet credential vault, permission manager, queue + dedupe, worker, scheduler, env router, activity/error log, memory, health),
  handlers.py (what each op really does, inter-agent request/handoff/propose), orchestrator.py (main JARVIS planner: AI JSON plan → rules fallback, spoken report)}; routers/hub.py; models/hub.py ↔ frontend/src/lib/hub.ts.
- Platforms (21 cards / 18 agents): instagram, facebook, tiktok, youtube, whatsapp, meta_ads, tiktok_ads, google_ads, shopify, woocommerce, trendyol, hepsiburada, custom_site,
  cargo, einvoice, payments, crm (internal), windows_pc (desktop) + cards without agent: google_sheets, notion, rest_api.
- REAL live connectors: Shopify (orders/products/customers/cancel), WooCommerce (orders/products/customers/cancel/refund), Trendyol (orders), Hepsiburada (OMS open orders),
  Meta Graph (IG/FB posts+comments, Messenger/IG/WhatsApp send reply, Meta Ads insights), YouTube Data API, Stripe (balance/charges read), custom site (HTTP/REST orders endpoint + browser inspect),
  generic REST test, Windows agent ops. NOT built (honestly labelled "BAĞLAYICI YOK", ops refused): TikTok/TikTok Ads/Google Ads data, cargo carrier API, e-invoice integrator, ad budget write.
- Connection status: test_mode (=Bağlı değil) → configured (saved, needs test) → connected | error | needs_user (CAPTCHA/MFA, never bypassed). Saving credentials always requires a new test.
  Secrets: Fernet (SETTINGS_ENCRYPTION_KEY) in hub_connections.creds_enc, only masks returned, scrubbed from errors, never logged.
- Tasks (hub_tasks): queued → running → succeeded/failed; awaiting_approval for approval ops; cancelled/rejected. active_key unique partial index = central dedupe (same agent+op+input can't run twice).
  environment cloud|desktop; progress %, started/finished, duration; parent_id for handoffs; run_id for JARVIS runs. Worker: asyncio loop in server lifespan, 4 parallel, 150 s timeout per task, isolated errors,
  restart recovery (max 3 attempts). Scheduler every 30 s per agent (schedule.enabled, every_minutes 15–1440, non-approval ops). Approvals 24 h TTL.
- Inter-agent: ctx.request (sync, child task + request/response log), ctx.handoff (queued child), ctx.propose (approval-gated write). Example chain: IG/WA webhook message → inbox.check →
  CRM customer.answer_order_question → orders.lookup on each connected e-commerce agent → AI draft → messages.reply approval on the source agent.
- Env router: windows_pc ops → desktop; panel.read → desktop if a Windows agent is online (user's sessions) else cloud browser; cloud browser NeedsUser + desktop online → task re-queued to desktop (logged handoff).
- Webhooks (public): POST /api/hub/webhooks/{slug}/{token} (secret URL + HMAC: Shopify X-Shopify-Hmac-Sha256, Woo X-WC-Webhook-Signature, Meta X-Hub-Signature-256, custom X-Jarvis-Signature); GET for Meta hub.challenge.
  Order event → orders.check + cargo shipments.prepare; message → inbox.check. OAuth: POST /hub/platforms/{slug}/oauth/start (needs client_id+secret) → GET /api/hub/oauth/callback (one-time state, 10 min).
- Windows agent: desktop/agent/jarvis_agent.py (register with one-time enrollment code, allow-dir, allow-app, run). Protocol: POST /api/hub/desktop/{agent_id}/claim | /tasks/{id}/progress | /tasks/{id}/result (X-Agent-Token).
  Online = claimed within AGENT_OFFLINE_SECONDS. Files only inside allowed dirs (≤200 KB), app.open only allow-listed + approved; panel reading in a visible JARVIS browser profile, waits 2 min for the user on CAPTCHA/MFA.
- Endpoints (session): GET /hub/platforms, /hub/platforms/{slug}, PUT|DELETE /hub/platforms/{slug}/connection, POST /test, /webhook, /oauth/start; GET /hub/agents, PATCH /hub/agents/{slug}, POST /control {stop|start|restart},
  GET|DELETE /memory; GET|POST /hub/tasks, POST /hub/tasks/{id}/cancel; GET /hub/approvals, POST /hub/approvals/{id}/decision; GET /hub/activity, /hub/errors, /hub/handoffs, /hub/events, /hub/health, /hub/environments, /hub/runs;
  POST /hub/orchestrate {message, wait_seconds}. Admin-only: every connection/agent mutation, approvals, cancel, write tasks.
- UI: Workspace sends business sentences (HUB_INTENT regex, unknown commands only) to /hub/orchestrate and speaks the report; "uygulama merkezi" / "onay merkezi" navigate. Settings nav has an "Uygulama Merkezi" link.
- Capabilities registered: expert_agents, app_connections, desktop_agent. Cloud browser needs Playwright Chromium (installed in preview; if missing in production the site check falls back to HTTP and panel reading reports it).

## App Hub security hardening (2026-11-06, phase 1 of audit fixes)
- SSRF: backend/lib/hub/netguard.py — http(s) only, no userinfo, internal names blocked (localhost, single-label, *.local/.internal/.svc…, metadata.*),
  every DNS answer must be ipaddress.is_global (+ CGNAT, 192.0.0/24, 198.18/15, fd00:ec2::/32, IPv4-mapped/6to4 unwrapped). connectors.call pins the vetted IP
  (Host header + TLS SNI kept → cert still verified, DNS-rebinding safe), follows ≤5 redirects manually re-validating each hop, trust_env=False.
  Playwright: layer 1 guard_browser() aborts requests page.route sees (initial + sub-resources) to non-public hosts; layer 2 netguard.GuardProxy —
  every Chromium launch is forced through this local proxy (loopback included), which vets + pins every connection (redirect hops Chromium follows itself,
  WebSockets, prefetch), so Chromium never resolves DNS. (2026-11-06 live audit: page.route alone did NOT see redirect hops → fixed.) URL fields are also validated on save (400).
  HUB_NETGUARD_TEST_ALLOW="host:port,…" is ONLY for the local audit harness and is honoured only while a pytest test runs (PYTEST_CURRENT_TEST) — the served app ignores it (fail-closed; boot logs an error if set).
  GET /api/hub/security-check (admin): netguard_test_allow_env/effective, browser_engine, per-platform webhook state (ready | blocked = URL without secret | not_configured).
- Windows agent (desktop/agent/jarvis_agent.py): own NetGuard copy (parity test). browser.open = approval + allow-site + every DNS answer public + every redirect hop public AND allow-listed,
  then opened in a separate JARVIS Chromium window behind the agent GuardProxy (never the default browser; no Playwright → refused). panel.read also behind GuardProxy.
  Files: device/raw (\\?\, \\.\), NUL and ADS paths refused; symlinks/junctions resolved; listing uses lstat (link targets not revealed). Windows self-test: desktop/agent/windows_selftest.py, plan memory/WINDOWS_AGENT_TEST_PLAN.md.
- Tests: backend/tests/conftest.py pytest_sessionfinish (controller only) deletes ONLY records created during the session AND test-named (tscheck-/op<hex8>/secop/liveop/ghost users, TEST-PC/tscheck- agents …); ramazan/ramadan/ADMIN_USERNAME are never touched.
  Live audit: test_reports/security_verify_live.py (public URL; same cleanup).
- Webhooks: signature mandatory (catalog.WEBHOOK_SECRET_KEYS: Shopify/Woo/custom/REST webhook_secret; Meta app_secret|client_secret; WhatsApp app_secret field added).
  No secret → 401, bad/missing signature → 401. Then lib/hub/webhook_guard.py: per-platform event id (Shopify X-Shopify-Webhook-Id, Woo X-WC-Webhook-Delivery-ID, custom/REST X-Jarvis-Event-Id) and event time
  (Shopify X-Shopify-Triggered-At ≤48 h, Woo signed body date_modified_gmt ≤72 h, Meta signed entry.time / message timestamp ≤36 h, custom/REST X-Jarvis-Timestamp ≤5 min; future >5 min refused);
  missing id/time → 400, old/future → 401. Custom/REST signature = HMAC-SHA256(secret, "<ts>.<event id>.<body>") hex in X-Jarvis-Signature (body-only signatures no longer accepted).
  Replays: `hub_webhook_seen` unique keys slug:body:<sha256> + slug:id:<event id>, expires_at TTL 7 days (> every age limit) — duplicates return 202 {duplicate:true} and are NOT processed
  (2xx on purpose: an error makes Shopify/Meta retry and eventually drop the subscription). Webhook URL hidden from operators.
- Windows: browser.open is approval-gated + admin-only; server validates the URL is public; agent opens only approved tasks and hosts in `allow-site` list, never internal hosts.
- Least privilege (catalog.ADMIN_ONLY_OPS + every write op → OpDef.admin_only): customers.read, orders.lookup, inbox.check, customer.answer_order_question, panel.read,
  files.list, files.read, browser.open, app.open. Operators: 403 on those (direct + via JARVIS orchestration, whose planner only offers allowed ops);
  task results stripped to summary+metrics (admin-only op summaries hidden), other users' task inputs hidden, approval summary/payload hidden,
  sensitive activity messages hidden; /hub/handoffs, /hub/events, /hub/agents/{slug}/memory, /hub/runs admin-only; platform detail hides config, secret masks, webhook URL.
- Tests: backend/tests/test_hub_security.py (43). Audit harness: .emergent/scripts/adhoc/hub_audit.py = 143 original + 30 security checks (173).

## Live model tracking (2026-11-07)
- lib/llm.complete_ex / stream_complete(meta=) capture the PROVIDER-reported model (OpenAI-compatible `model`, LiteLLM raw `.model`);
  every request → `model_usage` (requested_model, served_model|None, verified, source chat|greeting|hub|model-check|assistant|test, task; TTL 90 d).
- GET /api/chat/model → ActiveModel; HUD badge `hud-active-model` replaces "AŞAMA 3 · ARAYÜZ" (MODEL · <served> | MODEL BİLGİSİ DOĞRULANAMADI).
- "Hangi modeli kullanıyorsun?" (lib/model_tracker.is_model_question) answered in /assistant/command and /chat* from a fresh verified probe, never by the model.
- Persona rule in build_system: JARVIS identity independent of model; never self-identifies as GPT/Claude/Gemini.

## Windows desktop app (2026-12-10) — desktop/electron/
- Electron 33 shell + NSIS installer built on Linux (scripts/build-win.sh) → dist/JARVIS-Setup-<v>.exe; icon assets/icon.ico (7 sizes) embedded via resedit.
- Updates: GET /api/desktop/version (public, desktop/electron/release.json), GET /api/desktop/download; app verifies host allow-list + size + SHA-256, installs with /S /UPDATE.
- Tests: desktop/electron/tests/updater.test.js (node --test), backend/tests/test_desktop_release.py.
