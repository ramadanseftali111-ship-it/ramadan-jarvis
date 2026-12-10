import { useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { apiGet } from "@/lib/api";
import type { ArchitectureNode, ReportEnvelope, ReportSection } from "@/lib/report";
import { formatDateTime, opsKeys } from "@/lib/ops";
import type { SystemStatus } from "@/lib/ops";
import { Toaster } from "@/components/ui/sonner";
import TasksPanel from "@/components/ops/TasksPanel";
import AgentsPanel from "@/components/ops/AgentsPanel";
import ActionsPanel from "@/components/ops/ActionsPanel";
import PluginsPanel from "@/components/ops/PluginsPanel";
import AuditPanel from "@/components/ops/AuditPanel";
import {
  Activity,
  ArrowDownRight,
  ArrowUpRight,
  Bot,
  BrainCircuit,
  Check,
  ChevronRight,
  CircleAlert,
  Clock3,
  Code2,
  Database,
  ExternalLink,
  FileCode2,
  FlaskConical,
  Gauge,
  HardDrive,
  LayoutDashboard,
  ListTodo,
  ScrollText,
  ShieldAlert,
  Menu,
  Mic2,
  Network,
  PackageOpen,
  PanelLeftClose,
  PanelLeftOpen,
  Play,
  Search,
  ShieldCheck,
  Sparkles,
  Terminal,
  UserRound,
  X,
  Zap,
} from "lucide-react";

const JARVIS_IMAGE = "/avatar/original/robot-original-1024.jpg"; // same file (sha256 9a66f28a…), bundled so the desktop app works offline

const fetchReport = () => apiGet<ReportEnvelope>("/report");
const fetchSystem = () => apiGet<SystemStatus>("/system/status");

const OPS_PAGES = {
  "ops-tasks": TasksPanel,
  "ops-agents": AgentsPanel,
  "ops-actions": ActionsPanel,
  "ops-plugins": PluginsPanel,
  "ops-audit": AuditPanel,
} as const;
type OpsSlug = keyof typeof OPS_PAGES;
const isOpsSlug = (slug: string): slug is OpsSlug => slug in OPS_PAGES;

function formatToday(iso: string) {
  return new Intl.DateTimeFormat("tr-TR", { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" }).format(new Date(`${iso}T00:00:00Z`)).toLocaleUpperCase("tr-TR");
}

function downloadReport(report: ReportEnvelope) {
  const blob = new Blob([JSON.stringify(report, null, 2)], { type: "application/json" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = "ramadan-jarvis-fizibilite-raporu.json";
  link.click();
  URL.revokeObjectURL(url);
}

const fallbackReport: ReportEnvelope = {
  title: "RAMADAN J.A.R.V.I.S.",
  subtitle: "Kişisel yapay zekâ sistemi · teknik fizibilite komuta merkezi",
  generated_at: "2026-04-16T21:45:00Z",
  overall_score: 88,
  readiness: "Kademeli olarak uygulanabilir",
  sections: [],
  architecture_nodes: [],
  architecture_edges: [],
  risks: [],
  roadmap: [],
  services: [],
};

const sectionIcons: Record<string, typeof BrainCircuit> = {
  "ai-memory": BrainCircuit,
  plugins: PackageOpen,
  "windows-control": HardDrive,
  "self-improvement": Code2,
  ecommerce: Activity,
  "visual-interface": LayoutDashboard,
  architecture: Network,
  "project-management": FlaskConical,
};

const sectionColors: Record<string, string> = {
  "ai-memory": "cyan",
  plugins: "blue",
  "windows-control": "indigo",
  "self-improvement": "amber",
  ecommerce: "emerald",
  "visual-interface": "sky",
  architecture: "violet",
  "project-management": "teal",
};

function scoreColor(score: number) {
  if (score >= 90) return "text-emerald-300";
  if (score >= 80) return "text-cyan-300";
  if (score >= 70) return "text-blue-300";
  return "text-amber-300";
}

function SectionIcon({ slug, size = 16 }: { slug: string; size?: number }) {
  const Icon = sectionIcons[slug] ?? Sparkles;
  return <Icon size={size} strokeWidth={1.8} />;
}

function SignalBars({ score }: { score: number }) {
  return (
    <div className="flex items-end gap-1" aria-label={`${score} puan`} data-testid="feasibility-score-bars">
      {[36, 48, 60, 72, 84].map((height, index) => (
        <span key={height} className={`w-1 rounded-t-sm ${index < Math.ceil(score / 20) ? "bg-cyan-300 shadow-[0_0_8px_rgba(34,211,238,.75)]" : "bg-slate-700"}`} style={{ height }} />
      ))}
    </div>
  );
}

function StatusPill({ children, tone = "cyan" }: { children: React.ReactNode; tone?: "cyan" | "green" | "amber" | "blue" }) {
  const styles = {
    cyan: "border-cyan-400/30 bg-cyan-400/10 text-cyan-200",
    green: "border-emerald-400/30 bg-emerald-400/10 text-emerald-300",
    amber: "border-amber-400/30 bg-amber-400/10 text-amber-200",
    blue: "border-blue-400/30 bg-blue-400/10 text-blue-200",
  };
  return <span className={`status-pill ${styles[tone]}`} data-testid="status-pill">{children}</span>;
}

function HudCard({ children, className = "", testId }: { children: React.ReactNode; className?: string; testId: string }) {
  return <section className={`hud-card ${className}`} data-testid={testId}>{children}</section>;
}

function ArchitectureGraph({ nodes }: { nodes: ArchitectureNode[] }) {
  const columns = [nodes.slice(0, 1), nodes.slice(1, 3), nodes.slice(3, 4), nodes.slice(4)];
  return (
    <div className="architecture-graph" data-testid="architecture-graph">
      {columns.map((column, columnIndex) => (
        <div className="architecture-column" key={`column-${columnIndex}`}>
          {column.map((node) => (
            <div className={`architecture-node node-${node.kind}`} key={node.id} data-testid={`architecture-node-${node.id}`}>
              <div className="flex items-center gap-2">
                {node.kind === "surface" ? <LayoutDashboard size={15} /> : node.kind === "data" ? <Database size={15} /> : node.kind === "local" ? <HardDrive size={15} /> : <Network size={15} />}
                <span className="font-heading text-[11px] font-semibold tracking-[.1em] text-slate-100">{node.title}</span>
              </div>
              <span className="mt-1 block text-[10px] text-slate-500">{node.subtitle}</span>
            </div>
          ))}
          {columnIndex < columns.length - 1 && <ChevronRight className="architecture-arrow" size={17} />}
        </div>
      ))}
    </div>
  );
}

function SectionDetail({ section, onClose }: { section: ReportSection; onClose: () => void }) {
  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center bg-[#02050b]/80 p-3 backdrop-blur-sm sm:items-center" role="dialog" aria-modal="true" data-testid="section-detail-modal">
      <div className="hud-card max-h-[90vh] w-full max-w-3xl overflow-y-auto border-cyan-400/40 p-5 sm:p-7">
        <div className="mb-6 flex items-start justify-between gap-4">
          <div>
            <div className="eyebrow">{section.eyebrow} · DERİN ANALİZ</div>
            <h2 className="mt-2 font-heading text-2xl font-bold text-slate-50">{section.title}</h2>
            <p className="mt-2 max-w-2xl text-sm leading-6 text-slate-400">{section.summary}</p>
          </div>
          <button className="icon-button" onClick={onClose} aria-label="Detayı kapat" data-testid="section-detail-close-button"><X size={18} /></button>
        </div>
        <div className="grid gap-3 sm:grid-cols-2">
          {[
            ["1", "DOĞRUDAN YAPILABİLİR", section.direct, "green"],
            ["2", "ENTEGRASYON GEREKLİ", section.integration, "cyan"],
            ["3", "HARİCİ SERVİS / MALİYET", section.external, "amber"],
            ["4", "ÖZEL YAZILIM", section.custom, "blue"],
            ["5", "SINIRLAR", section.limits, "rose"],
          ].map(([number, title, text, tone]) => (
            <div className={`detail-lane lane-${tone}`} key={title} data-testid={`section-detail-lane-${number}`}>
              <span className="detail-number">{number}</span>
              <div><div className="mb-1 text-[10px] font-semibold tracking-[.14em] text-slate-400">{title}</div><p className="text-sm leading-5 text-slate-200">{text}</p></div>
            </div>
          ))}
        </div>
        <div className="mt-5 grid gap-5 border-t border-white/10 pt-5 sm:grid-cols-[1fr_auto]">
          <div><div className="eyebrow mb-3">KAPSAM NOTLARI</div><ul className="space-y-2">{section.bullets.map((item) => <li className="flex items-start gap-2 text-sm text-slate-300" key={item}><Check className="mt-0.5 text-emerald-300" size={15} />{item}</li>)}</ul></div>
          <div className="rounded-xl border border-cyan-400/20 bg-cyan-400/[.06] p-4 sm:max-w-[235px]"><div className="eyebrow">ÖNERİLEN KARAR</div><p className="mt-2 text-sm leading-5 text-cyan-50">{section.recommendation}</p><div className="mt-4 text-xs text-slate-500">Tahmini maliyet</div><div className="mt-1 text-xs font-medium text-amber-200">{section.cost}</div></div>
        </div>
      </div>
    </div>
  );
}

export default function Home() {
  const { data, isError, isLoading } = useQuery({ queryKey: ["report"], queryFn: fetchReport, retry: false });
  const report = data ?? fallbackReport;
  const systemQuery = useQuery({ queryKey: opsKeys.system, queryFn: fetchSystem, refetchInterval: 15000, retry: false });
  const system = systemQuery.isError ? undefined : systemQuery.data;
  const apiOnline = !!system && system.database === "connected";
  const [activeSlug, setActiveSlug] = useState("overview");
  const [search, setSearch] = useState("");
  const [levelFilter, setLevelFilter] = useState("all");
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [detailSection, setDetailSection] = useState<ReportSection | null>(null);
  const activeSection = report.sections.find((section) => section.slug === activeSlug);

  const filteredSections = useMemo(() => {
    const normalized = search.trim().toLocaleLowerCase("tr-TR");
    return report.sections.filter((section) => {
      const matchesSearch = !normalized || [section.title, section.eyebrow, section.summary, ...section.bullets].join(" ").toLocaleLowerCase("tr-TR").includes(normalized);
      const matchesLevel = levelFilter === "all" || (levelFilter === "high" ? section.score >= 90 : levelFilter === "medium" ? section.score >= 80 && section.score < 90 : section.score < 80);
      return matchesSearch && matchesLevel;
    });
  }, [levelFilter, report.sections, search]);

  const selectSection = (slug: string) => { setActiveSlug(slug); setSidebarOpen(false); };
  const showOverview = activeSlug === "overview";

  return (
    <div className="jarvis-shell" data-testid="jarvis-dashboard">
      <div className="scanline" />
      <header className="topbar" data-testid="topbar">
        <button className="mobile-menu-button" onClick={() => setSidebarOpen(!sidebarOpen)} aria-label="Menüyü aç" data-testid="mobile-menu-button"><Menu size={20} /></button>
        <div className="brand-lockup" data-testid="brand-lockup"><div className="brand-orbit"><span>J</span></div><div><div className="brand-title">RAMADAN <span>J.A.R.V.I.S.</span></div><div className="brand-subtitle">KİŞİSEL YAPAY ZEKÂ ASİSTANI</div></div></div>
        <div className="topbar-center" data-testid="topbar-api-status">{apiOnline ? <><span className="live-dot" /> <span>API + VERİTABANI BAĞLI</span></> : <><span className="dot-offline" /> <span className="text-amber-300">{systemQuery.isLoading ? "BAĞLANIYOR" : "API ULAŞILAMIYOR"}</span></>}<span className="topbar-separator" /> <span className="mono">FAZ 1 · v0.1.0</span></div>
        <div className="topbar-actions"><div className="topbar-metric" data-testid="topbar-server-date"><Clock3 size={15} /><span>{system ? formatToday(system.today) : "SUNUCU TARİHİ —"}</span></div><div className="topbar-metric" title="Statik fizibilite raporu skoru" data-testid="topbar-report-score"><Gauge size={15} /><strong>%{report.overall_score}</strong><span className="mock-badge small">RAPOR</span></div></div>
      </header>

      <aside className={`sidebar ${sidebarOpen ? "sidebar-open" : ""}`} data-testid="sidebar">
        <div className="sidebar-head"><span className="eyebrow">KOMUTA MENÜSÜ</span><button className="icon-button sidebar-close" onClick={() => setSidebarOpen(false)} aria-label="Menüyü kapat" data-testid="sidebar-close-button"><PanelLeftClose size={17} /></button></div>
        <nav className="sidebar-nav" aria-label="Ana navigasyon">
          <button className={`nav-item ${showOverview ? "nav-active" : ""}`} onClick={() => selectSection("overview")} data-testid="nav-overview-button"><LayoutDashboard size={17} /><span>Genel Bakış</span><span className="nav-count">01</span></button>
          <div className="nav-label">FİZİBİLİTE RAPORU</div>
          {report.sections.map((section) => <button className={`nav-item ${activeSlug === section.slug ? "nav-active" : ""}`} onClick={() => selectSection(section.slug)} key={section.slug} data-testid={`nav-${section.slug}-button`}><SectionIcon slug={section.slug} /><span>{section.title}</span><span className={`nav-score ${scoreColor(section.score)}`}>{section.score}</span></button>)}
          <div className="nav-label">OPERASYON · CANLI VERİ</div>
          {([
            ["ops-tasks", ListTodo, "Görevler", system?.tasks_open],
            ["ops-agents", HardDrive, "Windows Ajanları", system ? `${system.agents_online}/${system.agents_total}` : undefined],
            ["ops-actions", ShieldAlert, "Onay Merkezi", system?.actions_pending],
            ["ops-plugins", PackageOpen, "Eklentiler", system?.plugins_total],
            ["ops-audit", ScrollText, "Denetim Kaydı", system?.audit_total],
          ] as const).map(([slug, Icon, label, metric]) => <button className={`nav-item ${activeSlug === slug ? "nav-active" : ""}`} onClick={() => selectSection(slug)} key={slug} data-testid={`nav-${slug}-button`}><Icon size={17} /><span>{label}</span><span className="nav-count" data-testid={`nav-${slug}-count`}>{metric ?? "—"}</span></button>)}
          <div className="nav-label">SİSTEM</div>
          <button className={`nav-item ${activeSlug === "roadmap" ? "nav-active" : ""}`} onClick={() => selectSection("roadmap")} data-testid="nav-roadmap-button"><Zap size={17} /><span>Yol Haritası</span><span className="nav-count">03</span></button>
          <button className={`nav-item ${activeSlug === "security" ? "nav-active" : ""}`} onClick={() => selectSection("security")} data-testid="nav-security-button"><ShieldCheck size={17} /><span>Güvenlik Matrisi</span></button>
        </nav>
        <div className="sidebar-footer"><div className="user-orb"><UserRound size={20} /></div><div><div className="text-xs font-semibold text-slate-200">RAMAZAN</div><div className="text-[10px] text-slate-500">SİSTEM SAHİBİ</div></div><span className="ml-auto h-2 w-2 rounded-full bg-slate-600" title="Kimlik doğrulama bu fazda yok" /></div>
      </aside>

      <main className="main-content">
        <div className="main-heading"><div><div className="eyebrow flex items-center gap-2"><span className="live-dot live-dot-small" /> FİZİBİLİTE RAPORU + FAZ 1 OPERASYON</div><h1 data-testid="page-title">Teknik <span>Komuta Merkezi</span></h1><p data-testid="page-subtitle">RAMADAN J.A.R.V.I.S. için gerçekçi yetenek haritası ve güvenli ilerleme planı</p></div><div className="heading-actions"><button className="voice-trigger" disabled title="Mikrofon entegrasyonu bu fazda bağlı değil" data-testid="voice-trigger-button"><Mic2 size={16} />SES · BAĞLI DEĞİL</button><button className="outline-button" onClick={() => downloadReport(report)} disabled={!report.sections.length} data-testid="export-report-button"><ExternalLink size={15} /> RAPORU İNDİR (JSON)</button></div></div>

        {isError && <div className="soft-warning" data-testid="api-fallback-warning"><CircleAlert size={15} /> Canlı veri bağlantısı bekleniyor · gösterilen içerik güvenli önizleme kopyasıdır</div>}

        {!isOpsSlug(activeSlug) && <div className="command-row"><div className="search-wrap"><Search size={16} /><input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Rapor içinde ara..." aria-label="Rapor içinde ara" data-testid="report-search-input" />{search && <button onClick={() => setSearch("")} aria-label="Aramayı temizle" data-testid="report-search-clear-button"><X size={14} /></button>}</div><div className="filter-tabs" role="group" aria-label="Skor filtresi"><button className={levelFilter === "all" ? "filter-active" : ""} onClick={() => setLevelFilter("all")} data-testid="filter-all-button">TÜMÜ</button><button className={levelFilter === "high" ? "filter-active" : ""} onClick={() => setLevelFilter("high")} data-testid="filter-high-button">90+</button><button className={levelFilter === "medium" ? "filter-active" : ""} onClick={() => setLevelFilter("medium")} data-testid="filter-medium-button">80–89</button><button className={levelFilter === "low" ? "filter-active" : ""} onClick={() => setLevelFilter("low")} data-testid="filter-low-button">&lt;80</button></div></div>}

        {showOverview ? (
          <>
            <div className="overview-grid">
              <HudCard className="score-card" testId="overall-score-card"><div className="card-corner corner-tl" /><div className="card-corner corner-br" /><div className="card-label"><span className="eyebrow">01 / GENEL FİZİBİLİTE</span><StatusPill tone="amber">STATİK RAPOR</StatusPill></div><div className="score-content"><div><div className="score-number">{report.overall_score}<span>%</span></div><div className="score-readiness">{report.readiness}</div><div className="score-delta"><ArrowUpRight size={14} /> İlk mimari değerlendirme</div></div><div className="score-ring"><div className="score-ring-inner"><SignalBars score={report.overall_score} /><span>UYGUN</span></div></div></div><div className="score-foot"><span>GÜVENLİ BAŞLANGIÇ ALANI</span><span className="mono">RAMADAN_CORE / 01</span></div></HudCard>
              <HudCard className="core-card" testId="jarvis-core-card"><div className="core-visual"><div className="core-halo" /><img src={JARVIS_IMAGE} alt="JARVIS yapay zekâ çekirdeği" data-testid="jarvis-core-image" /><div className="core-corner core-corner-left" /><div className="core-corner core-corner-right" /><div className="core-tag tag-top">COGNITIVE CORE <span>●</span></div><div className="core-tag tag-bottom" data-testid="core-ai-status">ID: RJ-001 · YAPAY ZEKÂ BAĞLI DEĞİL</div></div><div className="core-copy"><div className="eyebrow">RAMADAN J.A.R.V.I.S.</div><h2>Her zaman <span>yanındayım.</span></h2><p>Bu panel bir sohbet kutusu değil; hafıza, araçlar, yerel ajan ve onay mekanizmasını tek bir kontrol düzleminde birleştiren sistem taslağıdır.</p></div></HudCard>
              <HudCard className="status-card" testId="system-status-card"><div className="card-label"><span className="eyebrow">SİSTEM DURUMU · CANLI</span><span className={`mono ${apiOnline ? "text-emerald-300" : "text-amber-300"}`} data-testid="system-status-summary">{apiOnline ? "VERİTABANI BAĞLI" : "BAĞLANTI YOK"}</span></div><div className="status-list">{([
                ["Görevler (açık / toplam)", ListTodo, system ? `${system.tasks_open} / ${system.tasks_total}` : "—", "cyan", "tasks"],
                ["Windows ajanları", HardDrive, system ? `${system.agents_online} ÇEVRİMİÇİ / ${system.agents_total}` : "—", system?.agents_online ? "green" : "blue", "agents"],
                ["Onay bekleyen eylem", ShieldAlert, system ? String(system.actions_pending) : "—", system?.actions_pending ? "amber" : "green", "actions"],
                ["Eklentiler (etkin / toplam)", PackageOpen, system ? `${system.plugins_enabled} / ${system.plugins_total}` : "—", "cyan", "plugins"],
                ["Yapay zekâ modeli", Bot, "BAĞLI DEĞİL", "amber", "llm"],
                ["Bilgisayar kontrolü", Terminal, system?.computer_control_enabled ? "AÇIK" : "KAPALI", "amber", "control"],
              ] as const).map(([label, Icon, value, tone, key]) => <div className="system-status" key={key} data-testid={`system-status-${key}`}><div className="status-icon"><Icon size={17} /></div><span>{label}</span><span className={`status-state state-${tone}`}>{value}</span></div>)}</div><div className="status-note"><ShieldCheck size={14} /> {system ? `${system.audit_total} denetim kaydı · her eylem onay gerektirir` : "Canlı sayaçlar sunucudan bekleniyor"}</div></HudCard>
            </div>

            <div className="section-heading"><div><div className="eyebrow">02 / YETENEK MATRİSİ</div><h2>Ne mümkün, hangi koşulla?</h2></div><div className="section-meta"><span className="mono">{filteredSections.length.toString().padStart(2, "0")} MODÜL</span><span className="meta-line" /><span className="text-xs text-slate-500">Tıklayarak detay aç</span></div></div>
            <div className="capability-grid" data-testid="capability-grid">{filteredSections.length ? filteredSections.map((section) => <button className="capability-card" onClick={() => setDetailSection(section)} key={section.slug} data-testid={`capability-card-${section.slug}`}><div className={`capability-icon icon-${sectionColors[section.slug]}`}><SectionIcon slug={section.slug} size={18} /></div><div className="capability-body"><div className="flex items-start justify-between gap-2"><div><div className="capability-number">0{section.number} · {section.eyebrow}</div><h3>{section.title}</h3></div><span className={`capability-score ${scoreColor(section.score)}`}>{section.score}</span></div><p>{section.summary}</p><div className="capability-foot"><StatusPill tone={section.score >= 90 ? "green" : section.score >= 80 ? "cyan" : "amber"}>{section.feasibility.split(" · ")[0]}</StatusPill><ChevronRight className="ml-auto text-slate-600 group-hover:text-cyan-300" size={16} /></div></div></button>) : <div className="empty-state" data-testid="capability-empty-state"><Search size={22} /><span>Bu filtre için eşleşen modül bulunamadı.</span></div>}</div>

            <div className="lower-grid"><HudCard className="architecture-card" testId="architecture-card"><div className="card-label"><div><div className="eyebrow">03 / ÖNERİLEN MİMARİ</div><h2>Kontrol düzlemi</h2></div><StatusPill tone="blue"><Network size={13} /> MODÜLER</StatusPill></div><p className="card-intro">Her dış aksiyon, yetenek kaydı ve yerel ajan üzerinden policy engine tarafından doğrulanır.</p><ArchitectureGraph nodes={report.architecture_nodes} /><div className="architecture-legend"><span><i className="legend-dot dot-cyan" /> Kullanıcı yüzeyi</span><span><i className="legend-dot dot-blue" /> Orkestrasyon</span><span><i className="legend-dot dot-amber" /> Onay gerektirir</span></div></HudCard><HudCard className="services-card" testId="mock-services-card"><div className="card-label"><div><div className="eyebrow">04 / BAĞLANTI DURUMU</div><h2>Entegrasyon portları</h2></div><span className="mock-badge">BAĞLI DEĞİL</span></div><p className="card-intro">Bu fazda hiçbir harici servis bağlı değil; liste sunucudan canlı okunur. Her biri ayrı onayınızla sonraki fazda bağlanacak.</p><div className="service-list">{(system?.external_services ?? []).map((service) => <div className="service-row" key={service.key} data-testid={`external-service-${service.key}`}><div className={`service-mark ${service.key === "llm" ? "mark-ai" : service.key === "firebase" ? "mark-data" : service.key === "telephony" ? "mark-local" : "mark-media"}`}>{service.key === "llm" ? <Bot size={16} /> : service.key === "firebase" ? <Database size={16} /> : service.key === "telephony" ? <Terminal size={16} /> : <Mic2 size={16} />}</div><div className="min-w-0 flex-1"><div className="flex items-center gap-2"><span className="truncate text-sm font-medium text-slate-200">{service.name}</span><span className="mock-badge small">BAĞLI DEĞİL</span></div><p>{service.note}</p></div><span className="service-light" /></div>)}{!system && <div className="text-xs text-slate-500" data-testid="external-services-empty">Servis listesi sunucudan bekleniyor.</div>}</div></HudCard></div>
          </>
        ) : isOpsSlug(activeSlug) ? (
          (() => { const Panel = OPS_PAGES[activeSlug]; return <Panel />; })()
        ) : activeSection ? (
          <SectionPage section={activeSection} onOpen={() => setDetailSection(activeSection)} />
        ) : activeSlug === "roadmap" ? <RoadmapPage report={report} /> : <SecurityPage report={report} />}
      </main>
      <footer className="bottom-status" data-testid="bottom-status"><span>{apiOnline ? <><span className="live-dot live-dot-small" /> API BAĞLI</> : <span className="text-amber-300">API BAĞLANTISI YOK</span>}</span><span className="hidden sm:inline">·</span><span className="mono" data-testid="bottom-last-sync">SON SENKRON: {system ? formatDateTime(system.server_time) : "—"}</span><span className="ml-auto hidden sm:inline">RAMADAN CORE / FAZ 1 · YAPAY ZEKÂ VE PC KONTROLÜ KAPALI</span></footer>
      <Toaster richColors theme="dark" />
      {detailSection && <SectionDetail section={detailSection} onClose={() => setDetailSection(null)} />}
    </div>
  );
}

function SectionPage({ section, onOpen }: { section: ReportSection; onOpen: () => void }) {
  return <div className="report-page" data-testid="section-report-page"><div className="report-page-head"><div><div className="eyebrow">0{section.number} / {section.eyebrow}</div><h2>{section.title}</h2><p>{section.summary}</p></div><button className="primary-button" onClick={onOpen} data-testid="open-section-detail-button"><FileCode2 size={15} /> TEKNİK DETAYI AÇ</button></div><div className="report-score-strip"><div><div className="eyebrow">UYGULANABİLİRLİK SKORU</div><strong className={scoreColor(section.score)}>{section.score}<small>/100</small></strong></div><div className="grow"><div className="progress-track"><div className="progress-fill" style={{ width: `${section.score}%` }} /></div><div className="mt-2 flex justify-between text-[10px] text-slate-500"><span>DOĞRUDAN</span><span>GÜVENLİ SINIR</span><span>DENEYSEL</span></div></div><StatusPill tone={section.score >= 90 ? "green" : section.score >= 80 ? "cyan" : "amber"}>{section.feasibility}</StatusPill></div><div className="detail-grid">{[["DOĞRUDAN YAPILABİLİR", section.direct, "green"], ["ENTEGRASYON GEREKLİ", section.integration, "cyan"], ["HARİCİ API / MALİYET", section.external, "amber"], ["ÖZEL YAZILIM", section.custom, "blue"], ["TEKNİK SINIR", section.limits, "rose"]].map(([title, text, tone]) => <div className={`report-lane lane-${tone}`} key={title}><div className="lane-index">{title === "TEKNİK SINIR" ? "!" : "✓"}</div><div><div className="eyebrow">{title}</div><p>{text}</p></div></div>)}</div><div className="report-bottom-grid"><div className="hud-card compact-card"><div className="eyebrow">KAPSAM</div><div className="bullet-grid">{section.bullets.map((item) => <div key={item}><Check size={15} />{item}</div>)}</div></div><div className="hud-card compact-card recommendation-card"><div className="eyebrow">MİMARİ KARAR</div><p>{section.recommendation}</p><span>{section.cost}</span></div></div></div>;
}

function RoadmapPage({ report }: { report: ReportEnvelope }) { return <div className="report-page" data-testid="roadmap-page"><div className="report-page-head"><div><div className="eyebrow">SİSTEM / TESLİMAT PLANI</div><h2>Üç kontrollü faz</h2><p>Önce kanıtla, sonra yetki ver. Her faz bir güvenlik kapısı ile kapanır.</p></div><StatusPill tone="blue"><Zap size={13} /> AŞAMALI GELİŞİM</StatusPill></div><div className="roadmap-list">{report.roadmap.map((phase, index) => <div className="roadmap-phase" key={phase.id} data-testid={`roadmap-phase-${index + 1}`}><div className="phase-marker"><span>0{index + 1}</span>{index < report.roadmap.length - 1 && <i />}</div><div className="phase-content"><div className="flex flex-wrap items-start justify-between gap-2"><div><div className="eyebrow">{phase.status}</div><h3>{phase.title}</h3><p>{phase.subtitle}</p></div><span className="phase-code">PHASE_0{index + 1}</span></div><div className="phase-items">{phase.items.map((item) => <div key={item}><Check size={14} />{item}</div>)}</div></div></div>)}</div></div>; }

function SecurityPage({ report }: { report: ReportEnvelope }) { return <div className="report-page" data-testid="security-page"><div className="report-page-head"><div><div className="eyebrow">SİSTEM / GÜVENLİK VE RİSK</div><h2>Kontrol sende kalır</h2><p>Jarvis yetenek kazandıkça risk sınırları da görünür kalmalı. Kritik aksiyonlar varsayılan olarak kapalıdır.</p></div><StatusPill tone="green"><ShieldCheck size={13} /> FAIL-CLOSED</StatusPill></div><div className="risk-grid">{report.risks.map((risk) => <div className="risk-card" key={risk.id} data-testid={`risk-card-${risk.id}`}><div className="flex items-center justify-between"><div className="risk-icon"><ShieldCheck size={16} /></div><span className={`risk-level risk-${risk.level.toLowerCase()}`}>{risk.level}</span></div><h3>{risk.title}</h3><p>{risk.impact}</p><div className="risk-mitigation"><span>ÖNLEM</span>{risk.mitigation}</div></div>)}</div><div className="security-principles"><div className="eyebrow">DEĞİŞMEZ İLKELER</div><div className="principle-row"><span><ShieldCheck size={15} /> En az yetki</span><span><Terminal size={15} /> Denetlenebilir işlem</span><span><ArrowDownRight size={15} /> Geri alınabilir değişiklik</span><span><CircleAlert size={15} /> Belirsizlikte dur</span></div></div></div>; }