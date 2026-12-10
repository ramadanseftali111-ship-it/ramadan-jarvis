import { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { AnimatePresence } from "motion/react";
import { toast } from "sonner";
import { AvatarController } from "@/avatar/controller";
import type { AvatarSnapshot, Gesture } from "@/avatar/controller";
import { IMAGE_RIG } from "@/avatar/rig";
import { apiGet, apiPatch, apiPost, apiPut, apiStream } from "@/lib/api";
import { errorMessage, formatDateTime, opsKeys } from "@/lib/ops";
import type { SystemStatus, Task, TaskCreate, TaskStatus, TaskUpdate } from "@/lib/ops";
import { Toaster } from "@/components/ui/sonner";
import { SECURITY_EVENT_LABEL, isActiveSession, isAdmin, securityKey, useLogout, useSession } from "@/lib/auth";
import type { SecurityFeed } from "@/lib/auth";
import LoginPanel from "@/holo/LoginPanel";
import HoloScene, { softwareRenderer, webglSupported } from "@/holo/HoloScene";
import { BootSequence, CommandBar, HoloPanel, TopHud } from "@/holo/Overlay";
import { PANEL_REGISTRY } from "@/holo/HoloPanels";
import { PANEL_LINES, parseCommand } from "@/holo/commands";
import type { PanelKind, TaskFilter, TaskOptions } from "@/holo/commands";
import { addMessage, clearConversation } from "@/holo/conversation";
import SettingsGear from "@/holo/SettingsGear";
import { activeModelKey, chatStatusKey, settingsKeys, useSettings } from "@/lib/settings";
import type { ActiveModel, ChatReply, ChatStatus, GreetingReply, SettingsBundle, VoiceSettings } from "@/lib/settings";
import { isAudible, speak, speakStream, stopSpeech, subscribeAudible } from "@/lib/speech";
import { promptPending } from "@/lib/assistant";
import type { AssistantResult } from "@/lib/assistant";
import { maskSecrets } from "@/lib/redact";
import { HUB_INTENT, hubKeys } from "@/lib/hub";
import type { OrchestrateReply } from "@/lib/hub";

// Ayar komutları ve sistem denetimi önce JARVIS'in yetkili ayar yöneticisine gider; hangi cümlenin ayar olduğuna sunucu karar verir
import { computeFraming, rigPxToWorld, worldToScreen } from "@/holo/framing";

type Slot = "L1" | "R1" | "L2" | "R2";
interface OpenPanel { id: string; kind: PanelKind; slot: Slot; autoCloseMs?: number; highlightId?: string; filter?: TaskFilter }
const SLOT_ORDER: Slot[] = ["L1", "R1", "L2", "R2"];
const SLOT_ANCHOR: Record<Slot, readonly [number, number]> = {
  L1: IMAGE_RIG.armL.shoulder, R1: IMAGE_RIG.armR.shoulder, L2: IMAGE_RIG.armL.hand, R2: IMAGE_RIG.armR.hand,
};
const SLOT_EDGE_Y: Record<Slot, number> = { L1: 24, R1: 24, L2: 64, R2: 64 };

function useMedia(query: string) {
  return useSyncExternalStore(
    (cb) => { const m = window.matchMedia(query); m.addEventListener("change", cb); return () => m.removeEventListener("change", cb); },
    () => window.matchMedia(query).matches,
  );
}

function useViewport() {
  return useSyncExternalStore(
    (cb) => { window.addEventListener("resize", cb); return () => window.removeEventListener("resize", cb); },
    () => `${window.innerWidth}x${window.innerHeight}`,
  );
}

const sleep = (ms: number) => new Promise((r) => window.setTimeout(r, ms));
const norm = (s: string) => s.toLocaleLowerCase("tr-TR").replace(/\s+/g, " ").trim();
const STATUS_DONE_LINE: Record<TaskStatus, string> = { in_progress: "başlattım", done: "tamamlandı olarak işaretledim", cancelled: "iptal ettim", todo: "yeniden açtım" };
const PRIORITY_WORD = { low: "düşük", medium: "orta", high: "yüksek" } as const;
const BOOT_MS = 1900;

function describeOptions(o: TaskOptions): string {
  const parts = [o.priority ? `öncelik ${PRIORITY_WORD[o.priority]}` : "", o.due === null ? "son tarih kaldırıldı" : o.due ? `son tarih ${o.due.split("-").reverse().join(".")}` : ""];
  return parts.filter(Boolean).join(", ");
}

/** Finds the task a spoken name refers to: exact title first, then "contains". */
function matchTasks(list: Task[], query: string): Task[] {
  const q = norm(query.replace(/^["'“”]|["'“”]$/g, ""));
  const exact = list.filter((t) => norm(t.title) === q);
  return exact.length ? exact : list.filter((t) => norm(t.title).includes(q));
}

export default function Workspace() {
  const controller = useMemo(() => new AvatarController(), []);
  const pointer = useMemo(() => ({ x: 0, y: 0 }), []);
  const queryClient = useQueryClient();
  const [snapshot, setSnapshot] = useState<AvatarSnapshot>(() => controller.snapshot());
  const [panels, setPanels] = useState<OpenPanel[]>([]);
  const navigate = useNavigate();
  const reducedMotion = useMedia("(prefers-reduced-motion: reduce)");
  // Ayarlar > Genel: the cached bundle decides the boot animation before the first frame (returning from /ayarlar)
  const [booting, setBooting] = useState(() => !reducedMotion && (queryClient.getQueryData<SettingsBundle>(settingsKeys.bundle)?.user.general.boot_animation ?? true));
  const mobile = useMedia("(max-width: 900px)");
  const viewport = useViewport();
  const webgl = useMemo(() => webglSupported(), []);
  const software = useMemo(() => softwareRenderer(), []);

  const session = useSession();
  const logout = useLogout();
  const signedIn = isActiveSession(session.data); // a forced password change keeps the app locked
  const mustChangePassword = !!session.data?.user.must_change_password;
  const authState = session.isPending ? "pending" : signedIn ? "in" : "out";
  const system = useQuery({ queryKey: opsKeys.system, queryFn: () => apiGet<SystemStatus>("/system/status"), refetchInterval: 15000, retry: false, enabled: signedIn });
  const admin = isAdmin(session.data);
  const secFeed = useQuery({ queryKey: securityKey, queryFn: () => apiGet<SecurityFeed>("/security/events?limit=30"), refetchInterval: 4000, retry: false, enabled: signedIn && admin });
  const seenIds = useRef<Set<string> | null>(null);
  const lastWarn = useRef(0);
  const [alerts, setAlerts] = useState(0);
  const sys = system.isError ? undefined : system.data;
  const settings = useSettings(signedIn);
  const prefs = settings.isError ? undefined : settings.data;
  const prefsRef = useRef(prefs);
  prefsRef.current = prefs;
  const startupDone = useRef(false);
  const chatStatus = useQuery({ queryKey: chatStatusKey, queryFn: () => apiGet<ChatStatus>("/chat/status"), enabled: signedIn, retry: false, refetchInterval: 30000 });
  const chat = chatStatus.isError ? undefined : chatStatus.data;
  // provider-verified model of the latest answer (polled + refreshed after every reply)
  const activeModel = useQuery({ queryKey: activeModelKey, queryFn: () => apiGet<ActiveModel>("/chat/model"), enabled: signedIn, retry: false, refetchInterval: 15000 });
  const chatRef = useRef(chat);
  chatRef.current = chat;
  const aiLabel = chat?.connected ? `${chat.provider_name} · ${chat.model}` : undefined;
  useEffect(() => { if (prefs && !prefs.user.general.boot_animation) setBooting(false); }, [prefs]);

  useEffect(() => controller.subscribe(setSnapshot), [controller]);
  useEffect(() => { if (!booting) return; const id = window.setTimeout(() => setBooting(false), BOOT_MS); return () => window.clearTimeout(id); }, [booting]);
  useEffect(() => { (window as unknown as { __jarvis?: AvatarController }).__jarvis = controller; }, [controller]);

  // pointer → head/eye follow + camera parallax
  useEffect(() => {
    const move = (e: PointerEvent) => {
      pointer.x = (e.clientX / window.innerWidth) * 2 - 1;
      pointer.y = -((e.clientY / window.innerHeight) * 2 - 1);
      controller.setPointer(pointer.x, pointer.y);
    };
    window.addEventListener("pointermove", move);
    return () => window.removeEventListener("pointermove", move);
  }, [controller, pointer]);

  // every JARVIS line is SPOKEN only (no reply text / subtitles on screen) and kept in the session's message log
  const voiceOffHinted = useRef(false);
  const say = useCallback((text: string, gesture?: Gesture) => {
    addMessage("jarvis", text);
    const p = prefsRef.current;
    if (p?.user.voice.voice_reply) {
      // Ayarlar > Ses + Konuşma Sistemi: natural/browser voice; lip-sync starts with the first sound
      let lip = false;
      const startLip = () => { if (!lip) { lip = true; void controller.speak(text, { gesture, rate: p.user.voice.rate }); } };
      speak(text, p.user.voice, p.user.conversation, startLip).catch((e: unknown) => { console.warn("speech failed", e); toast.error(`Ses üretilemedi: ${errorMessage(e)}`, { id: "tts-error" }); startLip(); });
      return;
    }
    if (p && !voiceOffHinted.current) { // replies are never shown as text, so say once how to hear them
      voiceOffHinted.current = true;
      toast.info("Sesli yanıt kapalı: JARVIS'in cevaplarını duymak için Ayarlar › Ses Ayarları'ndan açın.", { id: "voice-off" });
    }
    void controller.speak(text, { gesture });
  }, [controller]);

  // greeting per auth state — StrictMode's mount/unmount/mount clears the first timer, so exactly one fires.
  // Signed in: wait until the user's voice settings are loaded, otherwise the (voice-only) greeting would be silent.
  const prefsLoaded = !!prefs;
  const [micOn, setMicOn] = useState(false);
  const micArm = useRef<((ms: number) => void) | null>(null);
  useEffect(() => { setMicOn(signedIn && !!prefs?.user.voice.always_listen); }, [signedIn, prefs?.user.voice.always_listen]); // auto-listen on app open
  const toggleMic = useCallback((on: boolean) => {
    setMicOn(on);
    const v = prefsRef.current?.user.voice;
    if (v && v.always_listen !== on) {
      const body: VoiceSettings = { ...v, always_listen: on };
      apiPut<VoiceSettings>("/settings/voice", body).then(() => queryClient.invalidateQueries({ queryKey: settingsKeys.all })).catch((e: unknown) => toast.error(errorMessage(e)));
    }
    if (on) { stopSpeech(); controller.stopSpeaking(); }
  }, [controller, queryClient]);
  const speaking = useSyncExternalStore(subscribeAudible, isAudible); // real audio playback, not the lip-sync timer
  const wasSpeaking = useRef(false);
  useEffect(() => { // after JARVIS finishes talking, the user may answer for 6 s without saying "Jarvis"
    if (wasSpeaking.current && !speaking && micOn) micArm.current?.(6000);
    wasSpeaking.current = speaking;
  }, [speaking, micOn]);
  useEffect(() => {
    if (authState === "pending" || (authState === "in" && !prefsLoaded)) return;
    if (authState === "out") { setPanels([]); seenIds.current = null; setAlerts(0); clearConversation(); startupDone.current = false; stopSpeech(); }
    const line = authState === "in"
      ? `Merhaba ${session.data?.user.display_name ?? ""}.` // offline fallback only; normally /chat/greeting writes the line
      : "Merhaba. Devam etmek için lütfen kimliğini doğrula.";
    // signing in: JARVIS waves while greeting; signed out: the open-arms presenting pose as before
    const id = window.setTimeout(() => {
      if (authState !== "in") { say(line, "open"); return; }
      if (prefsRef.current?.user.general.greeting === false) return; // Ayarlar > Başlangıç: greeting off
      controller.play("wave");
      apiPost<GreetingReply>("/chat/greeting").then((g) => { say(g.text); void queryClient.invalidateQueries({ queryKey: activeModelKey }); }).catch(() => say(line));
    }, authState === "in" ? 500 : 1700);
    return () => window.clearTimeout(id);
  }, [authState, prefsLoaded, say, session.data?.user.display_name]);

  // live security watch (admins): flag new threat events the moment the 4 s poll sees them
  useEffect(() => {
    const data = secFeed.data;
    if (!data) return;
    if (!seenIds.current) { seenIds.current = new Set(data.events.map((e) => e.id)); return; }
    const seen = seenIds.current;
    const threats = new Set(data.threat_events);
    const fresh = data.events.filter((e) => !seen.has(e.id));
    fresh.forEach((e) => seen.add(e.id));
    const hits = fresh.filter((e) => threats.has(e.event));
    if (!hits.length) return;
    setAlerts((n) => n + hits.length);
    const sec = prefsRef.current?.system.security;
    if (sec?.security_toasts !== false) hits.slice(0, 3).forEach((e) => toast.warning(e.summary, { description: `${SECURITY_EVENT_LABEL[e.event] ?? e.event} · ${formatDateTime(e.timestamp)}` }));
    if (sec?.robot_security_warning !== false && Date.now() - lastWarn.current > 20000) {
      lastWarn.current = Date.now();
      controller.lookAt(0.6, 0.2, 2.5);
      controller.play("stop"); // warning: raised stop hand
      say(`Dikkat. ${hits.length} yeni güvenlik olayı algılandı.`);
    }
  }, [secFeed.data, say, controller]);

  const closePanel = useCallback((id: string) => setPanels((list) => list.filter((p) => p.id !== id)), []);
  const completePanel = useCallback((id: string) => setPanels((list) => list.map((p) => (p.id === id ? { ...p, autoCloseMs: 4500 } : p))), []);

  const panelsRef = useRef(panels);
  panelsRef.current = panels;
  const openPanel = useCallback((kind: PanelKind, opts: { autoCloseMs?: number; highlightId?: string; filter?: TaskFilter } = {}) => {
    const list = panelsRef.current;
    const existing = list.find((p) => p.kind === kind);
    let slot: Slot;
    let next: OpenPanel[];
    if (existing) {
      slot = existing.slot;
      next = list.map((p) => (p.id === existing.id ? { ...p, autoCloseMs: undefined, highlightId: undefined, filter: undefined, ...opts, id: `${kind}-${Date.now()}` } : p));
    } else {
      const used = new Set(list.map((p) => p.slot));
      const free = SLOT_ORDER.find((s) => !used.has(s));
      slot = free ?? list[0].slot;
      next = [...(free ? list : list.slice(1)), { id: `${kind}-${Date.now()}`, kind, slot, ...opts }];
    }
    panelsRef.current = next;
    setPanels(next);
    // the robot turns toward the panel and presents it with the matching hand
    const left = slot.startsWith("L");
    controller.lookAt(left ? -0.85 : 0.85, slot.endsWith("1") ? 0.25 : -0.35, 2.8);
    controller.setGesture(left ? "present-left" : "present-right", 2.6);
  }, [controller]);

  // Ayarlar > Başlangıç: JARVIS opens the chosen panel once per sign-in
  useEffect(() => {
    if (authState !== "in" || !prefs || startupDone.current) return;
    startupDone.current = true;
    const kind = prefs.user.general.startup_panel;
    if (kind === "none") return;
    const id = window.setTimeout(() => openPanel(kind), 1600);
    return () => window.clearTimeout(id);
  }, [authState, prefs, openPanel]);

  const openSettings = useCallback(() => {
    controller.play("nod");
    say("Ayarlar Merkezi'ni açıyorum.");
    window.setTimeout(() => navigate("/ayarlar"), 450);
  }, [controller, navigate, say]);

  const findTask = useCallback(async (query: string, statuses: TaskStatus[]) => {
    const list = await queryClient.fetchQuery({ queryKey: opsKeys.tasks, queryFn: () => apiGet<Task[]>("/tasks"), staleTime: 2000 });
    return matchTasks(list.filter((t) => statuses.includes(t.status)), query);
  }, [queryClient]);

  // one conversational entry point: JARVIS parses, works (robot "working"), opens the right panel, answers
  const runCommand = useCallback(async (typed: string) => {
    const masked = maskSecrets(typed); // a typed password/API key never leaves the browser
    const raw = masked.text;
    addMessage("user", raw);
    if (masked.count) toast.warning("Mesajındaki şifreyi/anahtarı gizledim; yapay zekâya gönderilmedi ve kaydedilmedi.");
    if (/^(ayarlar|ayarları aç|ayarlar merkezi|ayarlar merkezini aç)$/.test(norm(raw))) { openSettings(); return; }
    if (/^(uygulama merkezi|uygulamalar|ajan merkezi|ajan yönetim merkezi|onay merkezi)(ni aç|nı aç|ı aç| aç)?$/.test(norm(raw))) {
      controller.play("nod");
      say("Uygulama Merkezi'ni açıyorum.");
      window.setTimeout(() => navigate(/^onay/.test(norm(raw)) ? "/uygulamalar?tab=onay" : "/uygulamalar"), 450);
      return;
    }
    const lower = raw.toLocaleLowerCase("tr-TR");
    if (!/^görev/.test(lower)) {
      controller.setMood("thinking", 0.8);
      try {
        const res = await apiPost<AssistantResult>("/assistant/command", { message: raw });
        if (res.handled) {
          controller.setMood("idle");
          void queryClient.invalidateQueries({ queryKey: settingsKeys.all });
          void queryClient.invalidateQueries({ queryKey: activeModelKey });
          const failed = res.applied.some((a) => !a.ok || !a.verified);
          if (!res.pending) controller.play(failed ? "shrug" : "nod");
          say(res.reply, "explain-right");
          if (res.pending) promptPending(res.pending, queryClient, (r) => { controller.play(r.applied.every((a) => a.ok && a.verified) ? "nod" : "shrug"); say(r.reply, "explain-right"); });
          return;
        }
      } catch (error) { controller.setMood("idle"); say(`Ayar yöneticisine ulaşamadım: ${errorMessage(error)}`, "explain-right"); return; }
    }
    controller.setMood("thinking", 0.8);
    await sleep(420);
    const r = parseCommand(raw, sys?.today);
    const working = () => controller.setMood("working");
    const fail = (error: unknown, line: string) => { controller.setMood("idle"); toast.error(errorMessage(error)); say(line, "explain-right"); };
    if (r.kind === "create-task") {
      working();
      try {
        const body: TaskCreate = { title: r.title, description: "", priority: r.options.priority ?? "medium", due_date: r.options.due ?? null };
        const task = await apiPost<Task>("/tasks", body);
        await queryClient.invalidateQueries({ queryKey: opsKeys.all });
        openPanel("tasks", { highlightId: task.id, autoCloseMs: 9000 });
        controller.play("nod");
        const extra = describeOptions({ priority: r.options.priority, due: r.options.due ?? undefined });
        say(`Görevi kaydettim: ${r.title}${extra ? `, ${extra}` : ""}.${r.dateProblem ? ` ${r.dateProblem}` : ""} Panel birkaç saniye içinde kapanacak.`);
      } catch (error) { fail(error, "Görevi kaydedemedim. Sunucuya ulaşamıyorum."); }
    } else if (r.kind === "task-status" || r.kind === "update-task") {
      working();
      try {
        const statuses: TaskStatus[] = r.kind === "task-status" && r.status === "todo" ? ["done", "cancelled"] : ["todo", "in_progress"];
        const hits = await findTask(r.query, r.kind === "update-task" ? ["todo", "in_progress", "done"] : statuses);
        if (hits.length !== 1) {
          controller.setMood("idle");
          openPanel("tasks");
          say(hits.length ? `Birden fazla görev eşleşti: ${hits.slice(0, 3).map((t) => t.title).join(", ")}. Hangisi olduğunu biraz daha net söyler misin?` : `"${r.query}" adında açık bir görev bulamadım. Görev panosunu açtım.`, "explain-left");
          return;
        }
        const task = hits[0];
        if (r.kind === "task-status") {
          await apiPatch<Task>(`/tasks/${task.id}/status`, { status: r.status });
          await queryClient.invalidateQueries({ queryKey: opsKeys.all });
          openPanel("tasks", { highlightId: task.id, autoCloseMs: 7000 });
          controller.play(r.status === "done" ? "happy" : "nod"); // task completed → happy move
          say(`${task.title} görevini ${STATUS_DONE_LINE[r.status]}.`);
        } else {
          const o = r.options;
          if (o.priority === undefined && o.due === undefined) { controller.setMood("idle"); say(r.dateProblem ?? "Neyi değiştireceğimi anlayamadım. Örneğin: görev güncelle: rapor, yüksek öncelik, cuma.", "explain-right"); return; }
          const body: TaskUpdate = { ...(o.priority ? { priority: o.priority } : {}), ...(o.due ? { due_date: o.due } : {}), ...(o.due === null ? { clear_due_date: true } : {}) };
          await apiPatch<Task>(`/tasks/${task.id}`, body);
          await queryClient.invalidateQueries({ queryKey: opsKeys.all });
          openPanel("tasks", { highlightId: task.id, autoCloseMs: 7000 });
          controller.play("nod");
          say(`${task.title} güncellendi: ${describeOptions(o)}.`);
        }
      } catch (error) { fail(error, "Görevi güncelleyemedim. Sunucuya ulaşamıyorum."); }
    } else if (r.kind === "open") {
      openPanel(r.panel, r.filter ? { filter: r.filter } : {});
      say(r.reply);
    } else if (r.kind === "gesture") {
      controller.play(r.behavior); // busy limb → queued, plays right after the running move
      say(r.reply);
    } else if (r.kind === "close-all") {
      setPanels([]);
      say(r.reply, "open");
    } else if (r.kind === "unknown" && HUB_INTENT.test(raw)) {
      // business requests → main JARVIS dispatches expert agents and speaks their report
      working();
      try {
        const res = await apiPost<OrchestrateReply>("/hub/orchestrate", { message: raw, wait_seconds: 25 });
        void queryClient.invalidateQueries({ queryKey: hubKeys.all });
        void queryClient.invalidateQueries({ queryKey: activeModelKey });
        controller.setMood("idle");
        controller.play(res.tasks.some((t) => t.status === "failed") ? "shrug" : "nod");
        say(res.reply, "explain-right");
      } catch (error) { fail(error, "Uzman ajanlara ulaşamadım. Uygulama Merkezi'nden durumlarını kontrol edebilirsin."); }
    } else if (chatRef.current?.connected) {
      // free-form messages → real model on the default provider (memory + history are added server-side)
      working();
      try {
        const p = prefsRef.current;
        const voiceOn = !!p?.user.voice.voice_reply;
        const stream = voiceOn && p ? speakStream(p.user.voice, p.user.conversation, (chunk, i) => void controller.speak(chunk, { gesture: i === 0 ? "explain-right" : undefined, rate: p.user.voice.rate })) : null;
        let full = "";
        let res: ChatReply | null = null;
        try {
          await apiStream("/chat/stream", { message: raw }, (ev, data) => {
            if (ev === "delta") { const t = (data as { text: string }).text; full += t; stream?.push(t); }
            else if (ev === "done") { res = data as ChatReply; void queryClient.invalidateQueries({ queryKey: activeModelKey }); }
            else if (ev === "error") throw new Error((data as { detail: string }).detail);
          });
        } catch (e) { if (!full) { stopSpeech(); throw e; } }
        stream?.end();
        const reply = (res as ChatReply | null)?.reply ?? full;
        if (!stream) { controller.setMood("idle"); say(reply, "explain-right"); } else {
          addMessage("jarvis", reply);
          stream.done.catch((e: unknown) => { toast.error(`Ses üretilemedi: ${errorMessage(e)}`, { id: "tts-error" }); void controller.speak(reply, {}); });
        }
        if (!res) return;
        res = res as ChatReply;
        if (res.redacted) toast.warning("Mesajındaki şifre gizlendi; yapay zekâya açık hâliyle gönderilmedi.");
        if (res.memories_saved.length) toast.success(`Hafızaya kaydedildi: ${res.memories_saved.join(" · ")}`);
        void queryClient.invalidateQueries({ queryKey: settingsKeys.all });
      } catch (error) { fail(error, "Yapay zekâ sağlayıcısından yanıt alamadım. Ayarlar › Yapay Zekâ Sağlayıcıları bölümünden bağlantıyı kontrol edebilirsin."); }
    } else if (r.kind === "unknown" && chatRef.current?.reason) {
      say(`Bu komutu anlayamadım. Yapay zekâ sohbeti şu an bağlı değil: ${chatRef.current.reason}.`, "explain-right");
    } else {
      say(r.reply, r.kind === "say" ? r.gesture : "explain-right");
    }
  }, [controller, findTask, navigate, openPanel, openSettings, queryClient, say, sys?.today]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") setPanels([]); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  // connector beams from each panel to the robot (desktop)
  const beams = useMemo(() => {
    const [w, h] = viewport.split("x").map(Number);
    const f = computeFraming(w, h);
    const panelW = Math.min(26, (400 / w) * 100);
    const rightInset = (96 / w) * 100;
    return panels.map((p) => {
      const a = rigPxToWorld(SLOT_ANCHOR[p.slot]);
      const s = worldToScreen(a.x, a.y, f);
      const left = p.slot.startsWith("L");
      return { id: p.id, x1: left ? 2.5 + panelW : 100 - rightInset - panelW, y1: SLOT_EDGE_Y[p.slot], x2: s.x, y2: s.y };
    });
  }, [panels, viewport]);

  const visiblePanels = mobile ? panels.slice(-1) : panels;

  return (
    <div className="holo-root" data-testid="holo-workspace" data-avatar-mood={snapshot.mood} data-avatar-gesture={snapshot.gesture}>
      {webgl ? <HoloScene controller={controller} pointer={pointer} lowPower={mobile || software} /> : (
        <div className="holo-fallback" data-testid="webgl-fallback"><img src={IMAGE_RIG.original} alt="J.A.R.V.I.S." /><p>Bu tarayıcı WebGL desteklemiyor; animasyon devre dışı.</p></div>
      )}
      <TopHud aiLabel={aiLabel} activeModel={activeModel.isError ? undefined : activeModel.data} mood={snapshot.mood} apiOnline={session.isSuccess && (!signedIn || (!!sys && sys.database === "connected"))}
        user={session.data ? { name: session.data.user.display_name, role: session.data.user.role } : undefined}
        onLogout={() => logout.mutate()}
        alerts={alerts} onAlerts={() => { setAlerts(0); openPanel("security"); }} />

      <main className="holo-zones">
        {/* single fixed screen: robot + JARVIS-opened panels only (operations / archive become command panels later) */}
        <section className="zone zone-core" data-testid="zone-core">
          {!mobile && (
            <svg className="beam-layer" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden>
              {beams.map((b) => <line key={b.id} x1={b.x1} y1={b.y1} x2={b.x2} y2={b.y2} className="beam" />)}
            </svg>
          )}
          {!mobile && beams.map((b) => <span key={b.id} className="beam-node" style={{ left: `${b.x2}%`, top: `${b.y2}%` }} />)}
          {authState === "out" && <LoginPanel mustChange={mustChangePassword} onSuccess={() => undefined} />}
          <AnimatePresence>
            {visiblePanels.map((p) => {
              const entry = PANEL_REGISTRY[p.kind];
              const Body = entry.Body;
              return (
                <HoloPanel key={p.id} title={entry.title} eyebrow={entry.eyebrow} slot={mobile ? "M" : p.slot} autoCloseMs={p.autoCloseMs} idleMs={(prefs?.user.general.panel_idle_seconds ?? 30) * 1000} onClose={() => closePanel(p.id)} testId={`holo-panel-${p.kind}`}>
                  <Body highlightId={p.highlightId} filter={p.filter} onComplete={() => completePanel(p.id)} onOpenPanel={(k) => { openPanel(k); say(PANEL_LINES[k]); }} />
                </HoloPanel>
              );
            })}
          </AnimatePresence>
          {mobile && panels.length > 1 && (
            <div className="panel-chips" data-testid="mobile-panel-chips">
              {panels.slice(0, -1).map((p) => <button key={p.id} onClick={() => openPanel(p.kind)} data-testid={`mobile-panel-chip-${p.kind}`}>{PANEL_REGISTRY[p.kind].title}</button>)}
            </div>
          )}
        </section>

      </main>

      {signedIn && <SettingsGear rotate={prefs?.user.general.gear_rotation !== false && !reducedMotion} dimmed={!mobile && panels.some((p) => p.slot.startsWith("R"))} onOpen={openSettings} />}
      {booting && <BootSequence />}
      {signedIn && <CommandBar mood={snapshot.mood} micDeviceId={prefs?.user.voice.microphone_id || undefined} onSubmit={(t) => void runCommand(t)}
        onFocusChange={(f) => controller.setMood(f ? "listening" : "idle")} micOn={micOn} micPaused={speaking} onMicToggle={toggleMic} armRef={micArm}
        onListenChange={(on) => { if (!speaking) controller.setMood(on ? "listening" : "idle"); }} />}
      <Toaster richColors theme="dark" />
    </div>
  );
}
