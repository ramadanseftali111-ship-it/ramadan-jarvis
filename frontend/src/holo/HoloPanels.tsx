// Compact holographic panel bodies. Each reads/writes the real Phase-1 API through lib/ops.
import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Check, CirclePlay, Plus, Power, X } from "lucide-react";
import { apiGet, apiPatch, apiPost } from "@/lib/api";
import {
  ACTION_KIND_LABEL, AGENT_STATUS_LABEL, PRIORITY_LABEL, RISK_LABEL, TASK_STATUS_LABEL, formatDateTime, opsKeys, useOpsMutation,
} from "@/lib/ops";
import type { AgentView, AuditEvent, Plugin, PluginCreate, SafeAction, SystemStatus, Task, TaskStatus, ActionDecision } from "@/lib/ops";
import type { PanelKind, TaskFilter } from "@/holo/commands";
import { useConversation } from "@/holo/conversation";
import { SECURITY_EVENT_LABEL, isAdmin, securityKey, useSession, usersKey } from "@/lib/auth";
import type { AgentTokenRotated, EnrollmentCode, EnrollmentCreate, PasswordChange, Role, SecurityCounts, SecurityFeed, UserCreate, UserDisabledUpdate, UserPublic } from "@/lib/auth";

export interface PanelBodyProps { highlightId?: string; filter?: TaskFilter; onComplete: () => void; onOpenPanel?: (kind: PanelKind) => void }

function Empty({ text, testId }: { text: string; testId: string }) {
  return <div className="hp-empty" data-testid={testId}>{text}</div>;
}
function Offline({ show }: { show: boolean }) {
  return show ? <div className="hp-offline" data-testid="holo-panel-offline">Canlı veriye ulaşılamadı</div> : null;
}

const PRIORITY_RANK: Record<string, number> = { high: 0, medium: 1, low: 2 };
const FILTER_TITLE: Record<TaskFilter, string> = { all: "Tüm açık görevler", today: "Bugün son tarihli", overdue: "Süresi geçmiş", high: "Yüksek öncelikli" };

/** Due chip text/state from the SERVER date (system status `today`), never the browser clock. */
export function dueInfo(due: string | null, today: string | undefined): { label: string; tone: "late" | "today" | "soon" | "later" } | null {
  if (!due) return null;
  if (!today) return { label: due.split("-").reverse().join("."), tone: "later" };
  const days = Math.round((Date.parse(`${due}T00:00:00Z`) - Date.parse(`${today}T00:00:00Z`)) / 86_400_000);
  if (days < 0) return { label: `${-days} gün gecikti`, tone: "late" };
  if (days === 0) return { label: "Bugün", tone: "today" };
  if (days === 1) return { label: "Yarın", tone: "soon" };
  return { label: days < 7 ? `${days} gün kaldı` : due.split("-").reverse().join("."), tone: days < 7 ? "soon" : "later" };
}

function TaskRow({ t, today, highlightId, busy, onStatus }: { t: Task; today?: string; highlightId?: string; busy: boolean; onStatus: (id: string, status: TaskStatus) => void }) {
  const due = dueInfo(t.due_date, today);
  return (
    <div className={`hp-row hp-task prio-${t.priority} ${t.id === highlightId ? "hp-row-new" : ""}`} data-testid={`hp-task-${t.id}`}>
      <span className="prio-bar" aria-hidden />
      <div className="min-w-0 flex-1">
        <div className="hp-row-title" data-testid="hp-task-title">{t.title}</div>
        <div className="hp-meta flex items-center gap-1.5">
          <span data-testid="hp-task-status">{TASK_STATUS_LABEL[t.status]}</span> ·
          <span className={`prio-tag prio-tag-${t.priority}`} data-testid="hp-task-priority">{PRIORITY_LABEL[t.priority]}</span>
          {due && <span className={`due-chip due-${due.tone}`} data-testid="hp-task-due">{due.label}</span>}
        </div>
      </div>
      {t.status === "todo" && <button className="hp-btn" disabled={busy} onClick={() => onStatus(t.id, "in_progress")} aria-label="Başlat" data-testid="hp-task-start-button"><CirclePlay size={13} /></button>}
      {(t.status === "todo" || t.status === "in_progress") && <button className="hp-btn" disabled={busy} onClick={() => onStatus(t.id, "done")} aria-label="Tamamla" data-testid="hp-task-complete-button"><Check size={13} /></button>}
    </div>
  );
}

function TasksBody({ highlightId, filter = "all" }: PanelBodyProps) {
  const tasks = useQuery({ queryKey: opsKeys.tasks, queryFn: () => apiGet<Task[]>("/tasks") });
  const sys = useQuery({ queryKey: opsKeys.system, queryFn: () => apiGet<SystemStatus>("/system/status") });
  const today = sys.data?.today;
  const update = useOpsMutation(({ id, status }: { id: string; status: TaskStatus }) => apiPatch<Task>(`/tasks/${id}/status`, { status }), "Görev güncellendi");
  const list = tasks.isError ? [] : tasks.data ?? [];
  const sort = (a: Task, b: Task) => (a.due_date ?? "9999").localeCompare(b.due_date ?? "9999") || PRIORITY_RANK[a.priority] - PRIORITY_RANK[b.priority];
  const open = list.filter((t) => t.status === "todo" || t.status === "in_progress").filter((t) =>
    filter === "today" ? t.due_date === today : filter === "overdue" ? !!today && !!t.due_date && t.due_date < today : filter === "high" ? t.priority === "high" : true).sort(sort);
  const late = list.filter((t) => (t.status === "todo" || t.status === "in_progress") && !!today && !!t.due_date && t.due_date < today).length;
  const doneRecent = filter === "all" ? list.filter((t) => t.status === "done").slice(0, 2) : [];
  const groups: [string, Task[]][] = [["SÜRÜYOR", open.filter((t) => t.status === "in_progress")], ["YAPILACAK", open.filter((t) => t.status === "todo")], ["SON TAMAMLANAN", doneRecent]];
  const onStatus = (id: string, status: TaskStatus) => update.mutate({ id, status });
  return (
    <>
      <div className="hp-meta mb-2 flex items-center justify-between" data-testid="hp-task-filter"><span>{FILTER_TITLE[filter]}</span>{late > 0 && <span className="due-chip due-late" data-testid="hp-task-late-count">{late} geciken</span>}</div>
      <Offline show={tasks.isError} />
      <div className="hp-list" data-testid="hp-task-list">
        {open.length === 0 && doneRecent.length === 0 ? <Empty text={filter === "all" ? "Açık görev yok. \"Görev ekle: …\" demen yeterli." : "Bu filtrede görev yok."} testId="hp-task-empty" /> :
          groups.filter(([, g]) => g.length).map(([label, g]) => (
            <div key={label} className="hp-group" data-testid={`hp-task-group-${label.toLocaleLowerCase("tr-TR").replace(/\s+/g, "-")}`}>
              <div className="hp-group-head">{label} <b>{g.length}</b></div>
              {g.slice(0, 6).map((t) => <TaskRow key={t.id} t={t} today={today} highlightId={highlightId} busy={update.isPending} onStatus={onStatus} />)}
            </div>
          ))}
      </div>
      <div className="hp-foot">{list.filter((t) => t.status === "todo" || t.status === "in_progress").length} açık · {list.filter((t) => t.status === "done").length} tamamlandı · örn. "rapor görevini tamamla"</div>
    </>
  );
}

function ConversationBody() {
  const messages = useConversation();
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => { end.current?.scrollIntoView({ block: "end" }); }, [messages.length]);
  return (
    <>
      <div className="hp-meta mb-2" data-testid="hp-conversation-ai-status">BU OTURUMUN KONUŞMASI · kalıcı arşiv: Ayarlar › Uzun Süreli Hafıza</div>
      <div className="hp-list hp-chat" data-testid="hp-conversation-list">
        {messages.length === 0 ? <Empty text="Henüz konuşma yok." testId="hp-conversation-empty" /> : messages.slice(-30).map((m) => (
          <div key={m.id} className={`chat-msg chat-${m.from}`} data-testid={`hp-chat-${m.from}`}>
            <span className="chat-who">{m.from === "user" ? "SEN" : "JARVIS"} · {new Date(m.at).toLocaleTimeString("tr-TR", { hour: "2-digit", minute: "2-digit" })}</span>
            <p>{m.text}</p>
          </div>
        ))}
        <div ref={end} />
      </div>
    </>
  );
}

function AdminBody({ onOpenPanel }: PanelBodyProps) {
  const session = useSession();
  const admin = isAdmin(session.data);
  const sys = useQuery({ queryKey: opsKeys.system, queryFn: () => apiGet<SystemStatus>("/system/status") });
  const users = useQuery({ queryKey: usersKey, queryFn: () => apiGet<UserPublic[]>("/users"), enabled: admin });
  const feed = useQuery({ queryKey: securityKey, queryFn: () => apiGet<SecurityFeed>("/security/events?limit=30"), enabled: admin });
  const s = sys.data;
  const c = feed.data?.counts_24h;
  const threats = c ? c.failed_logins + c.lockouts + c.denied + c.csrf_rejected + c.origin_rejected + c.agent_rejected : undefined;
  const tiles: { kind: PanelKind; label: string; value: string; warn?: boolean; adminOnly?: boolean }[] = [
    { kind: "approvals", label: "Onay bekleyen", value: s ? String(s.actions_pending) : "—", warn: !!s?.actions_pending },
    { kind: "agents", label: "Çevrimiçi ajan", value: s ? `${s.agents_online}/${s.agents_total}` : "—" },
    { kind: "plugins", label: "Etkin eklenti", value: s ? `${s.plugins_enabled}/${s.plugins_total}` : "—" },
    { kind: "security", label: "Güvenlik · 24 sa", value: threats === undefined ? "—" : String(threats), warn: !!threats, adminOnly: true },
    { kind: "account", label: "Kullanıcılar", value: users.data ? String(users.data.length) : "—", adminOnly: true },
    { kind: "audit", label: "Denetim kaydı", value: s ? String(s.audit_total) : "—" },
  ];
  return (
    <>
      <div className="admin-grid" data-testid="hp-admin-grid">
        {tiles.filter((t) => admin || !t.adminOnly).map((t) => (
          <button key={t.kind} className={`admin-tile ${t.warn ? "admin-tile-warn" : ""}`} onClick={() => onOpenPanel?.(t.kind)} data-testid={`hp-admin-tile-${t.kind}`}>
            <strong>{t.value}</strong><span>{t.label}</span>
          </button>
        ))}
      </div>
      <div className="hp-foot">Bir kutuya dokun ya da söyle: JARVIS ilgili paneli açar.</div>
    </>
  );
}

function PendingRow({ action, busy, canDecide, onDecide }: { action: SafeAction; busy: boolean; canDecide: boolean; onDecide: (body: ActionDecision & { id: string }) => void }) {
  const [confirm, setConfirm] = useState("");
  const ok = !action.requires_target_confirmation || confirm.trim() === action.target;
  const decide = (decision: ActionDecision["decision"]) => onDecide({ id: action.id, decision, confirm_target: confirm, note: "" });
  if (!canDecide) return (
    <div className="hp-row hp-row-col" data-testid={`hp-action-${action.id}`}>
      <div className="hp-row-title">{ACTION_KIND_LABEL[action.kind]} <span className={`hp-risk risk-${action.risk}`}>{RISK_LABEL[action.risk]}</span></div>
      <div className="hp-meta mono">{action.target}</div>
      <div className="hp-foot" data-testid="hp-action-admin-only">Onay/ret yalnızca yönetici yetkisiyle yapılabilir.</div>
    </div>
  );
  return (
    <div className="hp-row hp-row-col" data-testid={`hp-action-${action.id}`}>
      <div className="hp-row-title">{ACTION_KIND_LABEL[action.kind]} <span className={`hp-risk risk-${action.risk}`}>{RISK_LABEL[action.risk]}</span></div>
      <div className="hp-meta mono">{action.target}</div>
      {action.requires_target_confirmation && <input className="hp-input" value={confirm} onChange={(e) => setConfirm(e.target.value)} placeholder="Hedefi birebir yazın" aria-label="Hedef onayı" data-testid="hp-action-confirm-input" />}
      <div className="flex gap-2">
        <button className="hp-btn hp-btn-primary" disabled={busy || !ok} onClick={() => decide("approved")} data-testid="hp-action-approve-button"><Check size={13} /> Onayla</button>
        <button className="hp-btn hp-btn-danger" disabled={busy} onClick={() => decide("rejected")} data-testid="hp-action-reject-button"><X size={13} /> Reddet</button>
      </div>
    </div>
  );
}

function ApprovalsBody({ onComplete }: PanelBodyProps) {
  const actions = useQuery({ queryKey: opsKeys.actions, queryFn: () => apiGet<SafeAction[]>("/actions") });
  const admin = isAdmin(useSession().data);
  const decidedHere = useRef(false);
  const decide = useOpsMutation(({ id, ...body }: ActionDecision & { id: string }) => apiPost<SafeAction>(`/actions/${id}/decision`, body), "Karar denetim kaydına yazıldı", () => { decidedHere.current = true; });
  const pending = (actions.isError ? [] : actions.data ?? []).filter((a) => a.status === "pending_approval");
  useEffect(() => { if (decidedHere.current && actions.isSuccess && pending.length === 0) { decidedHere.current = false; onComplete(); } }, [pending.length, actions.isSuccess, onComplete]);
  return (
    <>
      <Offline show={actions.isError} />
      <div className="hp-list" data-testid="hp-approval-list">
        {pending.length === 0 ? <Empty text="Onay bekleyen eylem yok." testId="hp-approval-empty" /> : pending.map((a) => <PendingRow key={a.id} action={a} busy={decide.isPending} canDecide={admin} onDecide={(v) => decide.mutate(v)} />)}
      </div>
      <div className="hp-foot">Onaylanan eylemler bu fazda bilgisayara GÖNDERİLMEZ.</div>
    </>
  );
}

function AgentsBody(_: PanelBodyProps) {
  const agents = useQuery({ queryKey: opsKeys.agents, queryFn: () => apiGet<AgentView[]>("/agents"), refetchInterval: 15000 });
  const admin = isAdmin(useSession().data);
  const [secret, setSecret] = useState<{ label: string; value: string } | null>(null);
  const enroll = useOpsMutation((body: EnrollmentCreate) => apiPost<EnrollmentCode>("/agents/enrollments", body), "Tek kullanımlık kayıt kodu oluşturuldu");
  const revoke = useOpsMutation((id: string) => apiPost<AgentView>(`/agents/${id}/revoke`), "Ajan kimliği iptal edildi");
  const rotate = useOpsMutation((id: string) => apiPost<AgentTokenRotated>(`/agents/${id}/rotate-token`), "Ajan anahtarı yenilendi");
  const list = agents.isError ? [] : agents.data ?? [];
  return (
    <>
      {admin && (
        <div className="hp-inline-form">
          <button className="hp-btn" disabled={enroll.isPending} onClick={() => enroll.mutate({ label: "Windows PC" }, { onSuccess: (r) => setSecret({ label: "Kayıt kodu (24 saat, tek kullanım)", value: r.code }) })} data-testid="hp-agent-enroll-button">Kayıt kodu oluştur</button>
        </div>
      )}
      {secret && <div className="hp-row hp-row-col" data-testid="hp-agent-secret"><span className="hp-meta">{secret.label} · yalnızca şimdi gösteriliyor</span><code className="mono text-[11px] break-all text-cyan-200" data-testid="hp-agent-secret-value">{secret.value}</code></div>}
      <Offline show={agents.isError} />
      <div className="hp-list" data-testid="hp-agent-list">
        {list.length === 0 ? <Empty text="Kayıtlı Windows ajanı yok. Ajan yazılımı sonraki fazda." testId="hp-agent-empty" /> : list.map((a) => (
          <div className="hp-row" key={a.id} data-testid={`hp-agent-${a.id}`}>
            <span className={`hp-dot dot-${a.status}`} />
            <div className="min-w-0 flex-1">
              <div className="hp-row-title">{a.name}</div>
              <div className="hp-meta">{a.revoked ? "İPTAL EDİLDİ" : AGENT_STATUS_LABEL[a.status]} · son sinyal {formatDateTime(a.last_heartbeat_at)}</div>
            </div>
            {admin && !a.revoked && <button className="hp-btn" disabled={rotate.isPending} onClick={() => rotate.mutate(a.id, { onSuccess: (r) => setSecret({ label: `${a.name} için yeni ajan anahtarı`, value: r.agent_token }) })} data-testid="hp-agent-rotate-button">Anahtar yenile</button>}
            {admin && !a.revoked && <button className="hp-btn hp-btn-danger" disabled={revoke.isPending} onClick={() => revoke.mutate(a.id)} data-testid="hp-agent-revoke-button">İptal et</button>}
          </div>
        ))}
      </div>
      <div className="hp-foot">Bilgisayar kontrolü: KAPALI</div>
    </>
  );
}

const EMPTY_PLUGIN: PluginCreate = { slug: "", name: "", version: "0.1.0", description: "", category: "general", capabilities: [] };
function PluginsBody(_: PanelBodyProps) {
  const admin = isAdmin(useSession().data);
  const [form, setForm] = useState(EMPTY_PLUGIN);
  const plugins = useQuery({ queryKey: opsKeys.plugins, queryFn: () => apiGet<Plugin[]>("/plugins") });
  const create = useOpsMutation((body: PluginCreate) => apiPost<Plugin>("/plugins", body), "Eklenti kaydedildi", () => setForm(EMPTY_PLUGIN));
  const toggle = useOpsMutation(({ id, enabled }: { id: string; enabled: boolean }) => apiPatch<Plugin>(`/plugins/${id}`, { enabled }), "Eklenti güncellendi");
  const list = plugins.isError ? [] : plugins.data ?? [];
  const valid = /^[a-z0-9][a-z0-9_.-]{1,63}$/.test(form.slug) && !!form.name.trim();
  return (
    <>
      {!admin && <div className="hp-foot" data-testid="hp-plugin-admin-only">Eklenti yönetimi yalnızca yönetici yetkisiyle yapılabilir.</div>}
      {admin && <form className="hp-inline-form" onSubmit={(e) => { e.preventDefault(); if (valid) create.mutate({ ...form, name: form.name.trim() }); }}>
        <input className="hp-input mono" value={form.slug} onChange={(e) => setForm({ ...form, slug: e.target.value.toLowerCase() })} placeholder="slug" aria-label="Eklenti slug" data-testid="hp-plugin-slug-input" />
        <input className="hp-input" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="Eklenti adı" aria-label="Eklenti adı" data-testid="hp-plugin-name-input" />
        <button className="hp-btn hp-btn-primary" disabled={!valid || create.isPending} data-testid="hp-plugin-add-button"><Plus size={13} /></button>
      </form>}
      <Offline show={plugins.isError} />
      <div className="hp-list" data-testid="hp-plugin-list">
        {list.length === 0 ? <Empty text="Kayıtlı eklenti yok." testId="hp-plugin-empty" /> : list.map((p) => (
          <div className="hp-row" key={p.id} data-testid={`hp-plugin-${p.slug}`}>
            <div className="min-w-0 flex-1">
              <div className="hp-row-title">{p.name}</div>
              <div className="hp-meta">{p.capabilities.length} yetenek · servis bağlı değil</div>
            </div>
            <button className={`hp-btn ${p.enabled ? "hp-btn-on" : ""}`} disabled={!admin || toggle.isPending} onClick={() => toggle.mutate({ id: p.id, enabled: !p.enabled })} data-testid="hp-plugin-toggle-button"><Power size={13} /> {p.enabled ? "Etkin" : "Kapalı"}</button>
          </div>
        ))}
      </div>
    </>
  );
}

function AuditBody(_: PanelBodyProps) {
  const audit = useQuery({ queryKey: opsKeys.audit("all"), queryFn: () => apiGet<AuditEvent[]>("/audit?limit=200") });
  const list = (audit.isError ? [] : audit.data ?? []).slice(0, 10);
  return (
    <>
      <Offline show={audit.isError} />
      <div className="hp-list hp-timeline" data-testid="hp-audit-list">
        {list.length === 0 ? <Empty text="Henüz denetim kaydı yok." testId="hp-audit-empty" /> : list.map((e) => (
          <div className="hp-tl-item" key={e.id} data-testid={`hp-audit-${e.id}`}>
            <span className="hp-meta mono">{formatDateTime(e.timestamp)}</span>
            <span className="hp-row-title !text-[12px]">{e.summary}</span>
          </div>
        ))}
      </div>
    </>
  );
}

function SystemBody(_: PanelBodyProps) {
  const sys = useQuery({ queryKey: opsKeys.system, queryFn: () => apiGet<SystemStatus>("/system/status") });
  const s = sys.isError ? undefined : sys.data;
  const rows: [string, string][] = s ? [
    ["Veritabanı", s.database === "connected" ? "BAĞLI" : "HATA"],
    ["Açık görev", `${s.tasks_open} / ${s.tasks_total}`],
    ["Çevrimiçi ajan", `${s.agents_online} / ${s.agents_total}`],
    ["Onay bekleyen", String(s.actions_pending)],
    ["Etkin eklenti", `${s.plugins_enabled} / ${s.plugins_total}`],
    ["Bilgisayar kontrolü", s.computer_control_enabled ? "AÇIK" : "KAPALI"],
  ] : [];
  return (
    <>
      <Offline show={sys.isError} />
      <div className="hp-grid" data-testid="hp-system-grid">
        {rows.map(([k, v]) => <div key={k} className="hp-stat"><span className="hp-meta">{k}</span><strong data-testid="hp-system-value">{v}</strong></div>)}
      </div>
      {s && <div className="hp-foot">{s.external_services.filter((x) => x.state === "not_connected").map((x) => x.name.split(" (")[0]).join(" · ")}: BAĞLI DEĞİL{s.external_services.filter((x) => x.state === "connected").map((x) => ` · ${x.name}: ${x.note}`).join("")}</div>}
    </>
  );
}

const THREAT_LABELS: [keyof SecurityCounts, string][] = [
  ["failed_logins", "Hatalı giriş"], ["lockouts", "Kilitlenme"], ["denied", "Yetkisiz işlem"],
  ["origin_rejected", "Yabancı kaynak"], ["csrf_rejected", "CSRF reddi"], ["agent_rejected", "Ajan reddi"],
];

function SecurityBody(_: PanelBodyProps) {
  const admin = isAdmin(useSession().data);
  const feed = useQuery({ queryKey: securityKey, queryFn: () => apiGet<SecurityFeed>("/security/events?limit=30"), refetchInterval: 4000, enabled: admin });
  const openedAt = useRef(Date.now());
  if (!admin) return <Empty text="Güvenlik olaylarını yalnızca yönetici görebilir." testId="hp-security-admin-only" />;
  const data = feed.isError ? undefined : feed.data;
  const threats = new Set(data?.threat_events ?? []);
  return (
    <>
      <Offline show={feed.isError} />
      <div className="hp-grid hp-grid-3" data-testid="hp-security-counts">
        {THREAT_LABELS.map(([k, label]) => {
          const v = data?.counts_24h[k] ?? 0;
          return <div key={k} className={`hp-stat ${v > 0 ? "hp-stat-alert" : ""}`} data-testid={`hp-security-count-${k}`}><span className="hp-meta">{label}</span><strong>{data ? v : "—"}</strong></div>;
        })}
      </div>
      <div className="hp-foot !mt-2">Son 24 saat · aktif oturum {data?.counts_24h.active_sessions ?? "—"} · 4 sn'de bir yenilenir</div>
      <div className="hp-list hp-timeline mt-2" data-testid="hp-security-list">
        {data && data.events.length === 0 && <Empty text="Henüz güvenlik olayı yok." testId="hp-security-empty" />}
        {data?.events.map((e) => {
          const threat = threats.has(e.event);
          const fresh = new Date(e.timestamp).getTime() > openedAt.current;
          return (
            <div className={`hp-tl-item ${threat ? "hp-threat" : ""} ${fresh ? "hp-fresh" : ""}`} key={e.id} data-testid={`hp-security-event-${e.id}`}>
              <span className="hp-meta mono"><span className={threat ? "text-rose-300" : "text-cyan-300"} data-testid="hp-security-event-type">{SECURITY_EVENT_LABEL[e.event] ?? e.event}</span> · {formatDateTime(e.timestamp)} · {e.actor}{typeof e.details.ip === "string" ? ` · ${e.details.ip}` : ""}</span>
              <span className="hp-row-title !text-[12px] !whitespace-normal">{e.summary}</span>
            </div>
          );
        })}
      </div>
    </>
  );
}

const EMPTY_USER: UserCreate = { username: "", display_name: "", password: "", role: "operator" };

function AccountBody({ onComplete }: PanelBodyProps) {
  const session = useSession().data;
  const admin = isAdmin(session);
  const [pw, setPw] = useState({ current: "", next: "", confirm: "" });
  const [form, setForm] = useState<UserCreate>(EMPTY_USER);
  const users = useQuery({ queryKey: usersKey, queryFn: () => apiGet<UserPublic[]>("/users"), enabled: admin });
  const change = useOpsMutation((body: PasswordChange) => apiPost<void>("/auth/password", body), "Şifre değiştirildi; diğer cihazlardaki oturumlar kapatıldı", () => { setPw({ current: "", next: "", confirm: "" }); onComplete(); });
  const create = useOpsMutation((body: UserCreate) => apiPost<UserPublic>("/users", body), "Kullanıcı oluşturuldu", () => setForm(EMPTY_USER));
  const toggle = useOpsMutation(({ id, disabled }: { id: string } & UserDisabledUpdate) => apiPatch<UserPublic>(`/users/${id}`, { disabled }), "Kullanıcı güncellendi");
  const pwProblem = !pw.next ? "" : pw.next.length < 12 ? "Yeni şifre en az 12 karakter olmalı" : pw.next !== pw.confirm ? "Yeni şifreler eşleşmiyor" : pw.next === pw.current ? "Yeni şifre eskisiyle aynı olamaz" : "";
  const canChange = !!pw.current && !!pw.next && !pwProblem && !change.isPending;
  const userValid = /^[a-z0-9_.-]{3,32}$/.test(form.username) && form.password.length >= 12;
  return (
    <>
      <div className="hp-eyebrow mb-2">ŞİFRE DEĞİŞTİR · {session?.user.username}</div>
      <form className="flex flex-col gap-2" onSubmit={(e) => { e.preventDefault(); if (canChange) change.mutate({ current_password: pw.current, new_password: pw.next }); }} data-testid="hp-password-form">
        <input className="hp-input" type="password" autoComplete="current-password" placeholder="Mevcut şifre" aria-label="Mevcut şifre" value={pw.current} onChange={(e) => setPw({ ...pw, current: e.target.value })} data-testid="hp-password-current-input" />
        <input className="hp-input" type="password" autoComplete="new-password" placeholder="Yeni şifre (en az 12 karakter)" aria-label="Yeni şifre" value={pw.next} onChange={(e) => setPw({ ...pw, next: e.target.value })} data-testid="hp-password-new-input" />
        <input className="hp-input" type="password" autoComplete="new-password" placeholder="Yeni şifre (tekrar)" aria-label="Yeni şifre tekrar" value={pw.confirm} onChange={(e) => setPw({ ...pw, confirm: e.target.value })} data-testid="hp-password-confirm-input" />
        {pwProblem && <div className="hp-offline" data-testid="hp-password-problem">{pwProblem}</div>}
        <button className="hp-btn hp-btn-primary" disabled={!canChange} data-testid="hp-password-submit-button">Şifreyi değiştir</button>
      </form>
      {admin && (
        <>
          <div className="hp-eyebrow mt-4 mb-2">KULLANICILAR</div>
          <div className="hp-list" data-testid="hp-user-list">
            {(users.data ?? []).map((u) => (
              <div className="hp-row" key={u.id} data-testid={`hp-user-${u.username}`}>
                <span className={`hp-dot ${u.disabled ? "" : "dot-online"}`} />
                <div className="min-w-0 flex-1">
                  <div className="hp-row-title">{u.display_name} <span className="hp-meta mono">@{u.username}</span></div>
                  <div className="hp-meta">{u.role === "admin" ? "YÖNETİCİ" : "OPERATÖR"} · {u.disabled ? "DEVRE DIŞI" : "AKTİF"}</div>
                </div>
                {u.id !== session?.user.id && <button className={`hp-btn ${u.disabled ? "" : "hp-btn-danger"}`} disabled={toggle.isPending} onClick={() => toggle.mutate({ id: u.id, disabled: !u.disabled })} data-testid="hp-user-toggle-button">{u.disabled ? "Etkinleştir" : "Devre dışı"}</button>}
              </div>
            ))}
          </div>
          <form className="hp-user-form" onSubmit={(e) => { e.preventDefault(); if (userValid) create.mutate({ ...form, display_name: form.display_name.trim() }); }} data-testid="hp-user-create-form">
            <input className="hp-input mono" placeholder="kullanıcı adı" aria-label="Kullanıcı adı" value={form.username} onChange={(e) => setForm({ ...form, username: e.target.value.toLowerCase() })} data-testid="hp-user-username-input" />
            <input className="hp-input" placeholder="Görünen ad" aria-label="Görünen ad" value={form.display_name} onChange={(e) => setForm({ ...form, display_name: e.target.value })} data-testid="hp-user-display-input" />
            <input className="hp-input" type="password" autoComplete="new-password" placeholder="Şifre (12+)" aria-label="Kullanıcı şifresi" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} data-testid="hp-user-password-input" />
            <select className="hp-input" aria-label="Rol" value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value as Role })} data-testid="hp-user-role-select">
              <option value="operator">Operatör</option><option value="admin">Yönetici</option>
            </select>
            <button className="hp-btn hp-btn-primary" disabled={!userValid || create.isPending} data-testid="hp-user-create-button"><Plus size={13} /> Ekle</button>
          </form>
        </>
      )}
    </>
  );
}

export const PANEL_REGISTRY: Record<PanelKind, { title: string; eyebrow: string; Body: (props: PanelBodyProps) => React.ReactNode }> = {
  tasks: { title: "Görev Panosu", eyebrow: "ÖNCELİK · SON TARİH · CANLI", Body: TasksBody },
  approvals: { title: "Onay Merkezi", eyebrow: "GÜVENLİ EYLEMLER", Body: ApprovalsBody },
  agents: { title: "Windows Ajanları", eyebrow: "KAYIT · KALP ATIŞI", Body: AgentsBody },
  plugins: { title: "Eklentiler", eyebrow: "KAYIT DEFTERİ", Body: PluginsBody },
  audit: { title: "Denetim Kaydı", eyebrow: "DEĞİŞTİRİLEMEZ İZ", Body: AuditBody },
  system: { title: "Sistem Durumu", eyebrow: "CANLI SAYAÇLAR", Body: SystemBody },
  security: { title: "Güvenlik Olayları", eyebrow: "CANLI İZLEME · YÖNETİCİ", Body: SecurityBody },
  account: { title: "Hesap ve Kullanıcılar", eyebrow: "ŞİFRE · YETKİLER", Body: AccountBody },
  conversation: { title: "Konuşma Geçmişi", eyebrow: "MESAJ ALANI · YEREL", Body: ConversationBody },
  admin: { title: "Yönetim Merkezi", eyebrow: "SİSTEM · ERİŞİM · GÜVENLİK", Body: AdminBody },
};
