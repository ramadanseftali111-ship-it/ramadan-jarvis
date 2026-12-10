// Platform detail: A) connection settings  B) expert agent settings — /uygulamalar/:slug
import { useEffect, useState } from "react";
import { useLocation, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { ArrowLeft, ExternalLink, Play, RotateCcw } from "lucide-react";
import { Toaster } from "@/components/ui/sonner";
import { apiDelete, apiPatch, apiPost, apiPut } from "@/lib/api";
import { isAdmin, useSession } from "@/lib/auth";
import { errorMessage, formatDateTime } from "@/lib/ops";
import { AGENT_LABEL, agentBadge, CONN_CHIP, CONN_LABEL, hubKeys, METHOD_LABEL, RISK_LABEL, useActivity, useAgentMemory, useAgents, useEvents, useHubErrors, useHubTasks, usePlatform } from "@/lib/hub";
import type { AgentControl, AgentUpdate, AgentView, ConnectionTestResult, ConnectionUpdate, HubTask, HubTaskCreate, OAuthStart, OpDef, PlatformDetail as Detail } from "@/lib/hub";
import { Card, Chip, Empty, Notice, Row, Toggle } from "@/settings/ui";
import PlatformLogo from "@/hub/PlatformLogo";
import { LogList, TaskFeed } from "@/hub/HubWidgets";
import "@/settings/settings.css";
import "@/hub/hub.css";

const INPUT_HINT: Record<string, { key: string; placeholder: string }> = {
  "orders.lookup": { key: "query", placeholder: "Sipariş no veya müşteri adı" }, "content.draft": { key: "topic", placeholder: "Konu (ör. yeni sezon)" },
  "files.list": { key: "path", placeholder: "Klasör yolu" }, "files.read": { key: "path", placeholder: "Dosya yolu" }, "browser.open": { key: "url", placeholder: "https://…" },
  "app.open": { key: "app", placeholder: "İzinli uygulama adı" }, "order.cancel": { key: "order_id", placeholder: "Platform sipariş ID" },
  "order.refund": { key: "order_id", placeholder: "Sipariş ID, tutar (ör. 501, 120)" },
};
const EVERY = [15, 30, 60, 180, 360, 720, 1440];

function buildInput(op: string, raw: string): Record<string, unknown> {
  const h = INPUT_HINT[op];
  if (!h || !raw.trim()) return {};
  if (op === "order.refund") { const [id, amount] = raw.split(",").map((s) => s.trim()); return { order_id: id, amount: Number(amount) }; }
  return { [h.key]: raw.trim() };
}

function ConnectionSection({ p, admin }: { p: Detail; admin: boolean }) {
  const qc = useQueryClient();
  const [values, setValues] = useState<Record<string, string>>({});
  const [result, setResult] = useState<ConnectionTestResult | null>(null);
  const errors = useHubErrors(p.slug);
  const events = useEvents(p.slug, admin);
  useEffect(() => { setValues(Object.fromEntries(p.fields.filter((f) => !f.secret).map((f) => [f.key, p.config[f.key] ?? ""]))); }, [p.slug, p.fields, p.config]);
  const refresh = () => void qc.invalidateQueries({ queryKey: hubKeys.all });
  const save = useMutation({ mutationFn: (body: ConnectionUpdate) => apiPut<Detail>(`/hub/platforms/${p.slug}/connection`, body), onSuccess: () => { toast.success("Kaydedildi — şimdi bağlantıyı test edin"); refresh(); }, onError: (e) => toast.error(errorMessage(e)) });
  const test = useMutation({ mutationFn: () => apiPost<ConnectionTestResult>(`/hub/platforms/${p.slug}/test`), onSuccess: (r) => { setResult(r); r.ok ? toast.success(r.message) : toast.warning(r.message); refresh(); }, onError: (e) => toast.error(errorMessage(e)) });
  const cut = useMutation({ mutationFn: () => apiDelete<void>(`/hub/platforms/${p.slug}/connection`), onSuccess: () => { toast.success("Bağlantı kesildi, kimlik bilgileri silindi"); setResult(null); refresh(); }, onError: (e) => toast.error(errorMessage(e)) });
  const hook = useMutation({ mutationFn: () => apiPost<Detail>(`/hub/platforms/${p.slug}/webhook`), onSuccess: refresh, onError: (e) => toast.error(errorMessage(e)) });
  const oauth = useMutation({ mutationFn: () => apiPost<OAuthStart>(`/hub/platforms/${p.slug}/oauth/start`), onSuccess: (r) => { window.location.href = r.authorize_url; }, onError: (e) => toast.error(errorMessage(e)) });
  const internal = p.live_support === "internal" || !p.fields.length;

  return (
    <div className="sc-grid" id="baglanti">
      <Card title="A · Bağlantı ayarları" testId="hub-connection-card" aside={<Chip state={CONN_CHIP[p.status]} testId="hub-connection-status">{CONN_LABEL[p.status]}</Chip>}>
        {p.status_note && <Notice tone={p.status === "connected" ? "info" : "warn"} testId="hub-connection-note">{p.status_note}</Notice>}
        {internal ? <p className="sc-note">{p.live_note}</p> : (
          <form onSubmit={(e) => { e.preventDefault(); save.mutate({ values, clear: [] }); }}>
            {p.fields.map((f) => (
              <Row key={f.key} label={f.label + (f.required ? "" : " (isteğe bağlı)")} hint={f.secret ? (p.secret_masks[f.key] ? `Kayıtlı: ${p.secret_masks[f.key]} — değiştirmek için yazın` : "Şifreli kasada saklanır, geri gösterilmez") : undefined}>
                <input className="sc-input" type={f.secret ? "password" : "text"} autoComplete="off" disabled={!admin} placeholder={f.placeholder}
                  value={values[f.key] ?? ""} onChange={(e) => setValues((v) => ({ ...v, [f.key]: e.target.value }))} data-testid={`hub-field-${f.key}`} />
              </Row>
            ))}
            {p.methods.includes("browser") && (
              <Row label="Tarayıcı otomasyonuna izin ver" hint="Yalnızca platformun kullanım koşulları izin veriyorsa açın">
                <Toggle checked={p.browser_allowed} onChange={(v) => save.mutate({ values: {}, clear: [], browser_allowed: v })} disabled={!admin} testId="hub-browser-allowed" label="Tarayıcı otomasyonu" />
              </Row>
            )}
            {admin && (
              <div className="sc-actions" style={{ marginTop: 10 }}>
                <button className="sc-btn sc-btn-primary" type="submit" disabled={save.isPending} data-testid="hub-connection-save">Kaydet</button>
                <button className="sc-btn sc-btn-ghost" type="button" onClick={() => test.mutate()} disabled={test.isPending} data-testid="hub-connection-test">{test.isPending ? "Test ediliyor…" : "Bağlantıyı test et"}</button>
                {p.methods.includes("oauth") && <button className="sc-btn sc-btn-ghost" type="button" onClick={() => oauth.mutate()} disabled={!p.oauth_ready || oauth.isPending} data-testid="hub-oauth-start">OAuth ile bağlan</button>}
                <button className="sc-btn sc-btn-danger" type="button" onClick={() => cut.mutate()} disabled={cut.isPending} data-testid="hub-connection-disconnect">Bağlantıyı kes</button>
              </div>
            )}
          </form>
        )}
        {result && <div className="hc-reply" data-testid="hub-connection-result">{result.message}{result.granted_scopes.length ? ` · izinler: ${result.granted_scopes.join(", ")}` : ""}</div>}
      </Card>
      <Card title="Yöntemler ve izinler" testId="hub-methods-card">
        <div className="hc-methods">
          {p.method_states.map((m) => (
            <div key={m.method} className={`hc-method${m.available ? " is-on" : ""}`} data-testid={`hub-method-${m.method}`}><b>{METHOD_LABEL[m.method]}</b><small>{m.note}</small></div>
          ))}
        </div>
        <Row label="Verilen erişim izinleri" hint="Platformun bağlantı testinde bildirdiği izinler"><span className="hc-mono" data-testid="hub-granted-scopes">{p.granted_scopes.join(", ") || "—"}</span></Row>
        <Row label="Platform kısıtları"><span className="sc-note" style={{ maxWidth: 360 }}>{p.platform_limits || "—"}</span></Row>
        {p.methods.includes("webhook") && (
          <Row label="Webhook adresi" hint="Platform panelinde bu adresi sipariş / mesaj olaylarına ekleyin. İmza anahtarı zorunludur: anahtar girilmeden veya imza geçersizse olaylar reddedilir.">
            {p.webhook_url ? <code className="hc-code" data-testid="hub-webhook-url">{p.webhook_url}</code>
              : admin && <button className="sc-btn sc-btn-ghost" onClick={() => hook.mutate()} data-testid="hub-webhook-create">Adres oluştur</button>}
          </Row>
        )}
        {p.docs_url && <a className="sc-btn sc-btn-ghost" href={p.docs_url} target="_blank" rel="noreferrer" data-testid="hub-docs-link"><ExternalLink size={13} /> Platform belgeleri</a>}
      </Card>
      <Card title="Bağlantı hata kayıtları" testId="hub-connection-errors"><LogList items={errors.data ?? []} testId="hub-connection-error-list" empty="Hata kaydı yok." /></Card>
      {p.methods.includes("webhook") && admin && (
        <Card title="Gelen webhook olayları" testId="hub-webhook-events">
          {(events.data ?? []).length ? (events.data ?? []).map((e) => (
            <div key={e.id} className="hc-log"><time>{formatDateTime(e.received_at)}</time><i /><span><span className="hc-tag">{e.topic}</span> {e.verified ? "imza doğrulandı" : "imzasız"} · {e.task_ids.length} görev · {e.payload_preview.slice(0, 120)}</span></div>
          )) : <Empty>Henüz olay gelmedi.</Empty>}
        </Card>
      )}
    </div>
  );
}

function OpRow({ op, agent, admin }: { op: OpDef; agent: AgentView; admin: boolean }) {
  const qc = useQueryClient();
  const [raw, setRaw] = useState("");
  const allowed = agent.permissions[op.key] ?? false;
  const perm = useMutation({ mutationFn: (v: boolean) => apiPatch<AgentView>(`/hub/agents/${agent.slug}`, { permissions: { [op.key]: v } } satisfies AgentUpdate), onSuccess: () => void qc.invalidateQueries({ queryKey: hubKeys.all }), onError: (e) => toast.error(errorMessage(e)) });
  const run = useMutation({
    mutationFn: () => apiPost<HubTask>("/hub/tasks", { agent_slug: agent.slug, op: op.key, input: buildInput(op.key, raw) } satisfies HubTaskCreate),
    onSuccess: (t) => { toast.success(t.status === "awaiting_approval" ? "Onay Merkezi'ne gönderildi" : "Görev kuyruğa alındı"); void qc.invalidateQueries({ queryKey: hubKeys.all }); },
    onError: (e) => toast.error(errorMessage(e)),
  });
  const hint = INPUT_HINT[op.key];
  return (
    <div className="hc-op" data-testid={`hub-op-${op.key}`}>
      <div>
        <b>{op.name}</b> <span className="hc-tag">{op.kind === "read" ? "OKUMA" : op.kind === "draft" ? "TASLAK" : "YAZMA"}</span>{" "}
        {op.approval && <span className="hc-tag hc-tag-partial">ONAY · {RISK_LABEL[op.risk]}</span>} {!op.live && <span className="hc-tag hc-tag-none">BAĞLAYICI YOK</span>}{" "}
        {op.admin_only && <span className="hc-tag" data-testid={`hub-op-admin-only-${op.key}`}>YALNIZ YÖNETİCİ</span>}
        <small>{op.desc}</small>
        {hint && <input className="sc-input" style={{ marginTop: 6, maxWidth: 320 }} value={raw} onChange={(e) => setRaw(e.target.value)} placeholder={hint.placeholder} data-testid={`hub-op-input-${op.key}`} />}
      </div>
      <Toggle checked={allowed} onChange={(v) => perm.mutate(v)} disabled={!admin} testId={`hub-op-permission-${op.key}`} label={`${op.name} izni`} />
      <button className="sc-btn sc-btn-ghost" onClick={() => run.mutate()} disabled={run.isPending || !allowed || (op.admin_only && !admin)} data-testid={`hub-op-run-${op.key}`}><Play size={12} /> Çalıştır</button>
    </div>
  );
}

function AgentSection({ agent, admin }: { agent: AgentView; admin: boolean }) {
  const qc = useQueryClient();
  const [instr, setInstr] = useState(agent.instructions);
  useEffect(() => setInstr(agent.instructions), [agent.slug, agent.instructions]);
  const tasks = useHubTasks(agent.slug);
  const memory = useAgentMemory(agent.slug, admin);
  const activity = useActivity(agent.slug);
  const refresh = () => void qc.invalidateQueries({ queryKey: hubKeys.all });
  const patch = useMutation({ mutationFn: (b: AgentUpdate) => apiPatch<AgentView>(`/hub/agents/${agent.slug}`, b), onSuccess: () => { toast.success("Ajan ayarları kaydedildi"); refresh(); }, onError: (e) => toast.error(errorMessage(e)) });
  const ctl = useMutation({ mutationFn: (b: AgentControl) => apiPost<AgentView>(`/hub/agents/${agent.slug}/control`, b), onSuccess: (a) => { toast.success(`Ajan: ${AGENT_LABEL[a.state]}`); refresh(); }, onError: (e) => toast.error(errorMessage(e)) });
  const clear = useMutation({ mutationFn: () => apiDelete<void>(`/hub/agents/${agent.slug}/memory`), onSuccess: () => { toast.success("Hafıza temizlendi"); refresh(); }, onError: (e) => toast.error(errorMessage(e)) });
  const schedulable = agent.ops.filter((o) => o.schedulable && !o.approval);
  const standby = agent.data_mode === "none";
  return (
    <div className="sc-grid" id="ajan">
      <Card title={`B · ${agent.name}`} testId="hub-agent-card" aside={<Chip state={standby ? "off" : agent.state === "error" ? "error" : agent.state === "stopped" ? "warn" : "ok"} testId="hub-agent-state">{standby && agent.enabled ? "BEKLEMEDE" : AGENT_LABEL[agent.state].toUpperCase()}</Chip>}>
        {standby && <Notice tone="warn" testId="hub-agent-standby">Platform bağlı olmadığı için ajan beklemede; hiçbir görev çalıştırmaz. Bağlantı bilgilerini girip testi geçince devreye girer.</Notice>}
        <Row label="Ajan etkin" hint={agent.expertise}><Toggle checked={agent.enabled} onChange={(v) => patch.mutate({ enabled: v })} disabled={!admin} testId="hub-agent-enabled" label="Ajan etkin" /></Row>
        <Row label="Performans" hint={agent.stats.last_error ? `Son hata: ${agent.stats.last_error}` : undefined}>
          <span className="hc-mono" data-testid="hub-agent-perf">{agent.stats.tasks_total} görev · {agent.stats.succeeded} başarılı · {agent.stats.failed} hatalı · ort {(agent.stats.avg_ms / 1000).toFixed(1)} sn · son {formatDateTime(agent.stats.last_run_at)}</span>
        </Row>
        <Row label="Görev aktarabildiği ajanlar"><span className="hc-mono">{agent.handoff_to.join(", ") || "—"}</span></Row>
        {admin && (
          <div className="sc-actions">
            {agent.state === "stopped" ? <button className="sc-btn sc-btn-ghost" onClick={() => ctl.mutate({ action: "start" })} data-testid="hub-agent-start">Başlat</button>
              : <button className="sc-btn sc-btn-ghost" onClick={() => ctl.mutate({ action: "stop" })} data-testid="hub-agent-stop">Durdur</button>}
            <button className="sc-btn sc-btn-ghost" onClick={() => ctl.mutate({ action: "restart" })} data-testid="hub-agent-restart"><RotateCcw size={12} /> Yeniden başlat</button>
          </div>
        )}
      </Card>
      <Card title="Yapay zekâ talimatları" testId="hub-agent-instructions-card">
        <textarea className="sc-input hc-textarea" value={instr} onChange={(e) => setInstr(e.target.value)} disabled={!admin} data-testid="hub-agent-instructions" />
        {admin && <div className="sc-actions"><button className="sc-btn sc-btn-primary" onClick={() => patch.mutate({ instructions: instr })} disabled={instr === agent.instructions || patch.isPending} data-testid="hub-agent-instructions-save">Talimatı kaydet</button></div>}
      </Card>
      <Card title="Görevler ve erişim izinleri" wide testId="hub-agent-ops">{agent.ops.map((o) => <OpRow key={o.key} op={o} agent={agent} admin={admin} />)}</Card>
      <Card title="Çalışma sıklığı" testId="hub-agent-schedule">
        <Row label="Zamanlanmış çalışma" hint={agent.schedule.next_run_at ? `Sonraki: ${formatDateTime(agent.schedule.next_run_at)}` : "Kapalı"}>
          <Toggle checked={agent.schedule.enabled} onChange={(v) => patch.mutate({ schedule_enabled: v })} disabled={!admin} testId="hub-schedule-enabled" label="Zamanlama" />
        </Row>
        <Row label="Sıklık">
          <select className="sc-input" value={agent.schedule.every_minutes} disabled={!admin} onChange={(e) => patch.mutate({ every_minutes: Number(e.target.value) })} data-testid="hub-schedule-every">
            {EVERY.map((m) => <option key={m} value={m}>{m < 60 ? `${m} dakikada bir` : m === 1440 ? "Günde bir" : `${m / 60} saatte bir`}</option>)}
          </select>
        </Row>
        {schedulable.map((o) => (
          <Row key={o.key} label={o.name}>
            <Toggle checked={agent.schedule.ops.includes(o.key)} disabled={!admin} testId={`hub-schedule-op-${o.key}`} label={o.name}
              onChange={(v) => patch.mutate({ schedule_ops: v ? [...agent.schedule.ops, o.key] : agent.schedule.ops.filter((k) => k !== o.key) })} />
          </Row>
        ))}
      </Card>
      <Card title="Hafıza ve geçmiş" testId="hub-agent-memory" aside={admin && <button className="sc-btn sc-btn-ghost" onClick={() => clear.mutate()} data-testid="hub-agent-memory-clear">Temizle</button>}>
        {!admin ? <Notice testId="hub-agent-memory-admin-only">Ajan hafızası müşteri verisi içerebildiği için yalnızca yöneticiye açık.</Notice>
          : (memory.data ?? []).length ? (memory.data ?? []).map((m) => <div key={m.id} className="hc-log"><time>{formatDateTime(m.created_at)}</time><i /><span>{m.content}</span></div>) : <Empty>Hafıza boş.</Empty>}
      </Card>
      <Card title="Görev sonuçları" wide testId="hub-agent-tasks"><TaskFeed tasks={tasks.data ?? []} names={{ [agent.slug]: agent.name }} admin={admin} testId="hub-agent-task-feed" /></Card>
      <Card title="İşlem geçmişi" wide testId="hub-agent-activity"><LogList items={activity.data ?? []} testId="hub-agent-activity-list" empty="Henüz işlem yok." /></Card>
    </div>
  );
}

export default function PlatformDetail() {
  const { slug = "" } = useParams();
  const navigate = useNavigate();
  const location = useLocation();
  const [params] = useSearchParams();
  const session = useSession();
  const admin = isAdmin(session.data);
  const platform = usePlatform(slug);
  const agents = useAgents();
  const agent = agents.data?.find((a) => a.slug === slug);
  const p = platform.data;
  useEffect(() => {
    const o = params.get("oauth");
    if (o) ({ tamam: () => toast.success("OAuth tamamlandı — şimdi bağlantıyı test edin"), reddedildi: () => toast.warning("OAuth yetkilendirmesi reddedildi"), hata: () => toast.error("OAuth belirteç değişimi başarısız") } as Record<string, () => void>)[o]?.();
  }, [params]);
  useEffect(() => { if (p && location.hash) document.querySelector(location.hash)?.scrollIntoView({ behavior: "smooth", block: "start" }); }, [p, location.hash]);
  const badge = p ? agentBadge(p) : null;
  return (
    <div className="sc-root" data-accent="cyan" data-testid="platform-detail">
      <div className="sc-backdrop" aria-hidden><span className="sc-glow sc-glow-a" /><span className="sc-glow sc-glow-b" /><span className="sc-gridlines" /></div>
      <header className="sc-top">
        <button className="sc-back" onClick={() => navigate("/uygulamalar")} data-testid="platform-back-button"><ArrowLeft size={15} /> Uygulama Merkezi</button>
        <div className="sc-brand"><span className="sc-brand-glyph">J</span><div><strong>PLATFORM <em>DETAYI</em></strong><span>BAĞLANTI · UZMAN AJAN</span></div></div>
      </header>
      <div className="sc-body" style={{ gridTemplateColumns: "minmax(0, 1fr)" }}>
        <main className="sc-main">
          {platform.isError && <Notice tone="warn" testId="platform-load-error">Platform bulunamadı: {errorMessage(platform.error)}</Notice>}
          {p && (
            <div className="sc-section">
              <header className="hc-detail-head" style={{ ["--brand" as string]: p.color }}>
                <PlatformLogo icon={p.icon} color={p.color} name={p.name} size={62} />
                <div>
                  <h1 className="sc-section-head" style={{ padding: 0 }}><span style={{ color: "#f0f9ff", font: "600 28px 'Outfit Variable'" }} data-testid="platform-detail-name">{p.name}</span></h1>
                  <div className="hc-card-meta" style={{ marginTop: 6 }}>
                    <Chip state={CONN_CHIP[p.status]}>{CONN_LABEL[p.status]}</Chip>{badge && <Chip state={badge.tone}>{badge.label}</Chip>}
                    {p.methods.map((m) => <span key={m} className="hc-tag">{METHOD_LABEL[m]}</span>)}
                  </div>
                  <p className="sc-note" style={{ marginTop: 8, maxWidth: 900 }} data-testid="platform-live-note">{p.live_note}</p>
                </div>
              </header>
              <ConnectionSection p={p} admin={admin} />
              {agent ? <AgentSection agent={agent} admin={admin} /> : <Notice testId="platform-no-agent">Bu platformun uzman ajanı yok; bağlantı ileride eklentiler ve JARVIS tarafından kullanılabilir.</Notice>}
            </div>
          )}
        </main>
      </div>
      <Toaster richColors theme="dark" />
    </div>
  );
}
