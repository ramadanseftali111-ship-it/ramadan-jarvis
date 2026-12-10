// Uygulama Bağlantıları ve Uzman Ajan Yönetim Merkezi — /uygulamalar (tabs via ?tab=)
import { useMemo, useState } from "react";
import type { FormEvent } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { motion } from "motion/react";
import { toast } from "sonner";
import { Activity, ArrowLeft, Bot, CheckCheck, LayoutGrid, ListChecks, Send, Server } from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { Toaster } from "@/components/ui/sonner";
import { apiPost } from "@/lib/api";
import { isAdmin, useSession } from "@/lib/auth";
import { errorMessage, formatDateTime } from "@/lib/ops";
import { AGENT_LABEL, agentBadge, CATEGORIES, CONN_CHIP, CONN_LABEL, hubKeys, useActivity, useAgents, useApprovals, useEnvironments, useHandoffs, useHubErrors, useHubHealth, useHubTasks, usePlatforms } from "@/lib/hub";
import type { AgentControl, AgentView, OrchestrateReply, PlatformCard } from "@/lib/hub";
import { Card, Chip, Empty, Notice, SectionHead, Stat } from "@/settings/ui";
import PlatformLogo from "@/hub/PlatformLogo";
import { ApprovalList, HandoffList, LogList, TaskFeed } from "@/hub/HubWidgets";
import "@/settings/settings.css";
import "@/hub/hub.css";

interface Tab { id: string; code: string; label: string; hint: string; icon: LucideIcon }
const TABS: Tab[] = [
  { id: "uygulamalar", code: "1", label: "Uygulama Merkezi", hint: "Platformlar · bağlantılar", icon: LayoutGrid },
  { id: "ajanlar", code: "2", label: "Ajan Yönetim Merkezi", hint: "Durum · performans", icon: Bot },
  { id: "gorevler", code: "3", label: "Görev Kuyruğu", hint: "İlerleme · sonuçlar", icon: ListChecks },
  { id: "onay", code: "4", label: "Onay Merkezi", hint: "Para · bütçe · iade", icon: CheckCheck },
  { id: "ortamlar", code: "5", label: "Çalışma Ortamları", hint: "Bulut · Windows", icon: Server },
  { id: "kayitlar", code: "6", label: "Kayıtlar", hint: "İşlem · hata · devir", icon: Activity },
];
const LIVE_TAG = { real: ["CANLI BAĞLAYICI", "hc-tag-real"], partial: ["KISMİ CANLI", "hc-tag-partial"], none: ["BAĞLAYICI YOK", "hc-tag-none"], internal: ["DAHİLİ", "hc-tag-real"] } as const;

function PlatformTile({ p, i }: { p: PlatformCard; i: number }) {
  const navigate = useNavigate();
  const badge = agentBadge(p);
  const open = (hash: string) => navigate(`/uygulamalar/${p.slug}${hash}`);
  return (
    <div className="hc-card" role="button" tabIndex={0} style={{ ["--brand" as string]: p.color, animationDelay: `${i * 30}ms` }} onClick={() => open("")}
      onKeyDown={(e) => { if (e.key === "Enter") open(""); }} data-testid={`platform-card-${p.slug}`}>
      <div className="hc-card-top">
        <PlatformLogo icon={p.icon} color={p.color} name={p.name} />
        <div><h3 data-testid={`platform-name-${p.slug}`}>{p.name}</h3><small>{p.auth}</small></div>
      </div>
      <div className="hc-card-meta">
        <Chip state={CONN_CHIP[p.status]} testId={`platform-status-${p.slug}`}>{CONN_LABEL[p.status]}</Chip>
        <Chip state={badge.tone} testId={`platform-agent-${p.slug}`}>{badge.label}</Chip>
        <span className={`hc-tag ${LIVE_TAG[p.live_support][1]}`}>{LIVE_TAG[p.live_support][0]}</span>
      </div>
      <p className="hc-card-note">{p.status === "connected" ? p.status_note || p.live_note : p.live_note}</p>
      <div className="hc-card-actions">
        <button className="sc-btn sc-btn-primary" onClick={(e) => { e.stopPropagation(); open("#baglanti"); }} data-testid={`platform-connect-${p.slug}`}>
          {p.status === "connected" ? "Bağlantı" : "Bağlan"}
        </button>
        <button className="sc-btn sc-btn-ghost" onClick={(e) => { e.stopPropagation(); open("#ajan"); }} data-testid={`platform-settings-${p.slug}`}>Ayarlar</button>
      </div>
    </div>
  );
}

function AppsTab({ admin }: { admin: boolean }) {
  const platforms = usePlatforms();
  const health = useHubHealth();
  const qc = useQueryClient();
  const [msg, setMsg] = useState("");
  const ask = useMutation({
    mutationFn: (message: string) => apiPost<OrchestrateReply>("/hub/orchestrate", { message, wait_seconds: 25 }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: hubKeys.all }),
    onError: (e) => toast.error(errorMessage(e)),
  });
  const submit = (e: FormEvent) => { e.preventDefault(); if (msg.trim()) ask.mutate(msg.trim()); };
  const h = health.data;
  return (
    <>
      <SectionHead code="1" title="Uygulama Merkezi" desc="Her platform kendi uzman ajanıyla çalışır. Bağlantı bilgisi girilip test edilmeyen platformların ajanları beklemede kalır; sahte veri ya da sahte bağlantı kullanılmaz." />
      <div className="hc-hero">
        <Card title="JARVIS'e görev ver" testId="hub-orchestrate-card" aside={<Chip state="info">ANA YÖNETİCİ</Chip>}>
          <form className="hc-ask" onSubmit={submit}>
            <input className="sc-input" value={msg} onChange={(e) => setMsg(e.target.value)} placeholder="ör. Siparişleri kontrol et ve kargo bekleyenleri söyle" data-testid="hub-orchestrate-input" />
            <button className="sc-btn sc-btn-primary" type="submit" disabled={ask.isPending || !msg.trim()} data-testid="hub-orchestrate-submit"><Send size={14} /> {ask.isPending ? "Ajanlar çalışıyor…" : "Gönder"}</button>
          </form>
          {ask.data && <div className="hc-reply" data-testid="hub-orchestrate-reply">{ask.data.reply}{ask.data.run && <small className="hc-mono" style={{ display: "block", marginTop: 6 }}>plan: {ask.data.run.planner === "ai" ? "yapay zekâ" : "kurallar"} · {ask.data.run.plan.map((s) => `${s.agent_slug}/${s.op}`).join(", ")}</small>}</div>}
        </Card>
        <Card title="Sistem sağlığı" testId="hub-health-card" aside={<Chip state={h?.worker_alive ? "ok" : "error"} testId="hub-worker-status">{h?.worker_alive ? "İŞÇİ ÇALIŞIYOR" : "İŞÇİ YOK"}</Chip>}>
          <div className="hc-statgrid">
            <Stat label="Canlı bağlantı" value={h?.connections_live ?? "–"} testId="hub-stat-live" tone="ok" />
            <Stat label="Bağlı değil" value={h?.connections_test ?? "–"} testId="hub-stat-off" tone="off" />
            <Stat label="Onay bekleyen" value={h?.awaiting_approval ?? "–"} testId="hub-stat-approvals" tone="warn" />
            <Stat label="Kuyrukta" value={h?.queue_depth ?? "–"} testId="hub-stat-queue" />
            <Stat label="Çalışıyor" value={h?.running ?? "–"} testId="hub-stat-running" />
            <Stat label="24 sa hata" value={h?.failed_24h ?? "–"} testId="hub-stat-failed" tone={h?.failed_24h ? "warn" : undefined} />
          </div>
          <small className="hc-mono">Bulut tarayıcı: {h?.browser_engine === "ready" ? "hazır" : "kurulu değil (HTTP denetimi kullanılır)"}</small>
        </Card>
      </div>
      {!admin && <Notice tone="warn">Bağlantı ve ajan ayarlarını yalnızca yönetici değiştirebilir.</Notice>}
      {platforms.isPending && <div className="sc-skeleton"><span /><span /></div>}
      {CATEGORIES.map((c) => {
        const list = (platforms.data ?? []).filter((p) => p.category === c.id);
        if (!list.length) return null;
        return (
          <section key={c.id} className="hc-cat" data-testid={`hub-category-${c.id}`}>
            <header className="hc-cat-head"><h2>{c.name}</h2><span>{list.filter((p) => p.status === "connected").length}/{list.length} BAĞLI</span></header>
            <div className="hc-cards">{list.map((p, i) => <PlatformTile key={p.slug} p={p} i={i} />)}</div>
          </section>
        );
      })}
    </>
  );
}

function AgentsTab({ admin }: { admin: boolean }) {
  const agents = useAgents();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const ctl = useMutation({
    mutationFn: ({ slug, body }: { slug: string; body: AgentControl }) => apiPost<AgentView>(`/hub/agents/${slug}/control`, body),
    onSuccess: (a) => { toast.success(`${a.name}: ${AGENT_LABEL[a.state]}`); void qc.invalidateQueries({ queryKey: hubKeys.all }); },
    onError: (e) => toast.error(errorMessage(e)),
  });
  return (
    <>
      <SectionHead code="2" title="Ajan Yönetim Merkezi" desc="Ajanlar birbirinden bağımsız çalışır; biri hata verirse diğerleri devam eder. Platformu bağlı olmayan ajan beklemede kalır." />
      <Card title={`Uzman ajanlar (${agents.data?.length ?? 0})`} wide testId="hub-agents-card">
        <div className="hc-table">
          {(agents.data ?? []).map((a) => {
            const standby = a.data_mode === "none";
            const rate = a.stats.tasks_total ? Math.round((a.stats.succeeded / a.stats.tasks_total) * 100) : null;
            return (
              <div key={a.slug} className="hc-trow" data-testid={`hub-agent-row-${a.slug}`}>
                <div className="hc-name"><div><b>{a.name}</b><small>{a.expertise}</small></div></div>
                <Chip state={standby ? "off" : a.state === "error" ? "error" : a.state === "running" ? "info" : a.state === "stopped" || a.state === "disabled" ? "warn" : "ok"} testId={`hub-agent-state-${a.slug}`}>
                  {standby && a.enabled ? "BEKLEMEDE" : AGENT_LABEL[a.state].toUpperCase()}
                </Chip>
                <span className="hc-mono">{a.data_mode === "live" ? "canlı veri" : a.data_mode === "internal" ? "dahili" : "bağlı değil"}</span>
                <span className="hc-mono" data-testid={`hub-agent-stats-${a.slug}`}>{a.stats.tasks_total} görev · {rate == null ? "–" : `%${rate} başarı`} · ort {(a.stats.avg_ms / 1000).toFixed(1)} sn{a.queued ? ` · ${a.queued} sırada` : ""}{a.pending_approvals ? ` · ${a.pending_approvals} onay` : ""}</span>
                <div className="sc-actions">
                  {admin && (a.state === "stopped"
                    ? <button className="sc-btn sc-btn-ghost" onClick={() => ctl.mutate({ slug: a.slug, body: { action: "start" } })} data-testid={`hub-agent-start-${a.slug}`}>Başlat</button>
                    : <button className="sc-btn sc-btn-ghost" onClick={() => ctl.mutate({ slug: a.slug, body: { action: "stop" } })} data-testid={`hub-agent-stop-${a.slug}`}>Durdur</button>)}
                  <button className="sc-btn sc-btn-ghost" onClick={() => navigate(`/uygulamalar/${a.platform_slug}#ajan`)} data-testid={`hub-agent-open-${a.slug}`}>Aç</button>
                </div>
              </div>
            );
          })}
        </div>
      </Card>
    </>
  );
}

function EnvironmentsTab({ admin }: { admin: boolean }) {
  const envs = useEnvironments();
  const [code, setCode] = useState<{ code: string; expires_at: string } | null>(null);
  const enroll = useMutation({
    mutationFn: () => apiPost<{ code: string; expires_at: string }>("/agents/enrollments", { label: "Windows ajanı (Uygulama Merkezi)" }),
    onSuccess: setCode, onError: (e) => toast.error(errorMessage(e)),
  });
  const origin = window.location.origin;
  return (
    <>
      <SectionHead code="5" title="Çalışma Ortamları" desc="JARVIS görevin türüne göre ortamı kendisi seçer: API varsa bulut; masaüstü işleri ve açık oturum gerektiren paneller Windows ajanında. Bulut tarayıcı giriş/CAPTCHA duvarına takılırsa görev Windows ajanına devredilir; CAPTCHA/MFA asla atlatılmaz." />
      <div className="sc-grid">
        {(envs.data ?? []).map((e) => (
          <Card key={e.id} title={e.name} testId={`hub-env-${e.id}`} aside={<span className={`hc-env-dot${e.online ? " is-on" : ""}`} data-testid={`hub-env-online-${e.id}`} />}>
            <div className="hc-env">
              <span className="hc-mono">{e.online ? "ÇEVRİMİÇİ" : "ÇEVRİMDIŞI"} · {e.note}</span>
              <div className="hc-statgrid">
                <Stat label="Sırada" value={e.counts.queued} testId={`hub-env-${e.id}-queued`} />
                <Stat label="Çalışıyor" value={e.counts.running} testId={`hub-env-${e.id}-running`} />
                <Stat label="Hata" value={e.counts.failed} testId={`hub-env-${e.id}-failed`} tone={e.counts.failed ? "warn" : undefined} />
              </div>
              {e.last_error && <small className="hc-task-body is-error">Son hata: {e.last_error}</small>}
            </div>
          </Card>
        ))}
        <Card title="Windows ajanını kur" wide testId="hub-desktop-setup">
          <p className="sc-note">Bilgisayarınızda (Python 3.11+) çalışan ajan yalnızca dışarıya HTTPS bağlantısı açar, izin verdiğiniz klasörler ve uygulamalarla sınırlıdır. Dosya: <b>desktop/agent/jarvis_agent.py</b></p>
          {admin ? <button className="sc-btn sc-btn-primary" onClick={() => enroll.mutate()} disabled={enroll.isPending} data-testid="hub-desktop-enroll-button">Tek kullanımlık kayıt kodu oluştur</button>
            : <Notice tone="warn">Kayıt kodunu yönetici oluşturur.</Notice>}
          {code && (
            <code className="hc-code" data-testid="hub-desktop-commands">{`pip install httpx playwright && python -m playwright install chromium
python jarvis_agent.py register --server ${origin} --code=${code.code} --name "Ev PC"
python jarvis_agent.py allow-dir "C:\\Users\\<siz>\\Documents"
python jarvis_agent.py run`}{`\n# kod ${formatDateTime(code.expires_at)} tarihine kadar, tek kullanımlık`}</code>
          )}
        </Card>
      </div>
    </>
  );
}

export default function AppCenter() {
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const session = useSession();
  const admin = isAdmin(session.data);
  const tab = TABS.find((t) => t.id === params.get("tab")) ?? TABS[0];
  const agents = useAgents();
  const names = useMemo(() => Object.fromEntries((agents.data ?? []).map((a) => [a.slug, a.name])), [agents.data]);
  const tasks = useHubTasks();
  const approvals = useApprovals();
  const activity = useActivity();
  const errors = useHubErrors();
  const handoffs = useHandoffs(admin);
  const pending = approvals.data?.length ?? 0;

  return (
    <div className="sc-root" data-accent="cyan" data-testid="app-center">
      <div className="sc-backdrop" aria-hidden><span className="sc-glow sc-glow-a" /><span className="sc-glow sc-glow-b" /><span className="sc-gridlines" /></div>
      <header className="sc-top">
        <button className="sc-back" onClick={() => navigate("/")} data-testid="hub-back-button"><ArrowLeft size={15} /> Ana ekrana dön</button>
        <div className="sc-brand"><span className="sc-brand-glyph">J</span><div><strong>UYGULAMA <em>MERKEZİ</em></strong><span>RAMADAN J.A.R.V.I.S. · UZMAN AJANLAR</span></div></div>
        <div className="sc-top-user" data-testid="hub-user">{session.data ? `${session.data.user.display_name} · ${admin ? "YÖNETİCİ" : "OPERATÖR"}` : ""}</div>
      </header>
      <div className="sc-body">
        <nav className="sc-nav" aria-label="Uygulama merkezi bölümleri" data-testid="hub-nav">
          {TABS.map((t, i) => {
            const Icon = t.icon;
            return (
              <motion.button key={t.id} className={`sc-nav-item${t.id === tab.id ? " is-active" : ""}`} onClick={() => setParams({ tab: t.id })}
                initial={{ opacity: 0, x: -14 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: 0.03 * i, duration: 0.35 }} data-testid={`hub-nav-${t.id}`}>
                <span className="sc-nav-code">{t.code}</span><Icon size={16} />
                <span className="sc-nav-text"><b>{t.label}{t.id === "onay" && pending ? ` (${pending})` : ""}</b><small>{t.hint}</small></span>
              </motion.button>
            );
          })}
          <button className="sc-nav-item" onClick={() => navigate("/ayarlar")} data-testid="hub-nav-settings"><span className="sc-nav-code">⚙</span><span className="sc-nav-text"><b>Ayarlar Merkezi</b><small>Model · ses · güvenlik</small></span></button>
        </nav>
        <main className="sc-main" data-testid={`hub-panel-${tab.id}`}>
          <motion.div key={tab.id} className="sc-section" initial={{ opacity: 0, y: 14 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.3 }}>
            {tab.id === "uygulamalar" && <AppsTab admin={admin} />}
            {tab.id === "ajanlar" && <AgentsTab admin={admin} />}
            {tab.id === "gorevler" && (<>
              <SectionHead code="3" title="Görev Kuyruğu" desc="Bütün ajan görevleri merkezi kuyruktan geçer. Aynı görev aynı anda iki kez çalışamaz; uzun görevler arka plan işçisinde ilerleme yüzdesiyle yürür." />
              <Card title="Son görevler" wide testId="hub-tasks-card"><TaskFeed tasks={tasks.data ?? []} names={names} admin={admin} testId="hub-task-feed" /></Card>
            </>)}
            {tab.id === "onay" && (<>
              <SectionHead code="4" title="Onay Merkezi" desc="Reklam bütçesi, kampanya yayını, fatura, para hareketi, iptal/iade, müşteriye bağlayıcı yanıt ve uygulama başlatma yalnızca buradan onayla uygulanır. Onaylar 24 saat geçerlidir." />
              <Card title={`Onay bekleyenler (${pending})`} wide testId="hub-approvals-card"><ApprovalList items={approvals.data ?? []} admin={admin} /></Card>
            </>)}
            {tab.id === "ortamlar" && <EnvironmentsTab admin={admin} />}
            {tab.id === "kayitlar" && (<>
              <SectionHead code="6" title="Kayıtlar" desc="İşlem geçmişi, hata kayıtları ve ajanlar arası görev aktarımları. Gizli bilgiler kayıtlara yazılmaz." />
              <div className="sc-grid">
                <Card title="İşlem kaydı" testId="hub-activity-card"><LogList items={activity.data ?? []} testId="hub-activity" empty="Henüz işlem yok." /></Card>
                <Card title="Hata kayıtları" testId="hub-errors-card"><LogList items={errors.data ?? []} testId="hub-errors" empty="Hata kaydı yok." /></Card>
                <Card title="Ajanlar arası iletişim" wide testId="hub-handoffs-card">{admin ? <HandoffList items={handoffs.data ?? []} names={names} /> : <Notice testId="hub-handoffs-admin-only">Ajanlar arası mesajlar müşteri verisi içerebildiği için yalnızca yöneticiye açık.</Notice>}</Card>
              </div>
            </>)}
            {!agents.data && agents.isError && <Empty>Ajanlar yüklenemedi.</Empty>}
          </motion.div>
        </main>
      </div>
      <Toaster richColors theme="dark" />
    </div>
  );
}
