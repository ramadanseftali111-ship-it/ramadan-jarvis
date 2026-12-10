import { useCallback, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { AnimatePresence, motion } from "motion/react";
import { ArrowLeft, AudioLines, Bot, BrainCircuit, CalendarClock, Cpu, Database, Globe, HardDrive, History, KeyRound, MessagesSquare, Monitor, Plug, ShieldCheck, SlidersHorizontal, Smartphone, Sparkles, Stethoscope } from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { Toaster } from "@/components/ui/sonner";
import { useSession } from "@/lib/auth";
import type { Accent } from "@/lib/settings";
import { useSettings } from "@/lib/settings";
import GeneralSection from "@/settings/GeneralSection";
import { AiSection, ApiSection, ModelSection } from "@/settings/AiSections";
import { HardwareSection, LongMemorySection, StorageSection } from "@/settings/MachineSections";
import MemorySection from "@/settings/MemorySection";
import AgentsSection from "@/settings/AgentsSection";
import { ComputerSection, SecuritySection, ToolsSection } from "@/settings/SystemSections";
import { ConversationSection, VoiceSection } from "@/settings/VoiceSection";
import AutomationSection from "@/settings/AutomationSection";
import { ApkSection, IntegrationsSection } from "@/settings/ExtrasSections";
import { CapabilitySection } from "@/settings/RegistrySections";
import { Notice } from "@/settings/ui";
import DiagnosticsSection from "@/settings/DiagnosticsSection";
import "@/settings/settings.css";

interface Category { id: string; code: string; label: string; hint: string; icon: LucideIcon }
const CATEGORIES: Category[] = [
  { id: "genel", code: "A", label: "Genel Ayarlar", hint: "Profil · dil · tema", icon: SlidersHorizontal },
  { id: "yapay-zeka", code: "B", label: "Yapay Zekâ Sağlayıcıları", hint: "OpenAI · Emergent · RouteLLM", icon: BrainCircuit },
  { id: "model", code: "C", label: "Model Yönetimi", hint: "Varsayılan · sohbet testi", icon: Sparkles },
  { id: "api", code: "D", label: "API Yönetimi", hint: "Anahtarlar · bağlantılar", icon: KeyRound },
  { id: "uzun-hafiza", code: "E", label: "Uzun Süreli Hafıza", hint: "Konuşmalar · geri çağırma", icon: History },
  { id: "hafiza", code: "F", label: "Hafıza Yönetimi", hint: "Kayıtlar · arama · düzenleme", icon: Database },
  { id: "konusma", code: "G", label: "Konuşma Sistemi", hint: "Akıcılık · duraklama", icon: MessagesSquare },
  { id: "ses", code: "H", label: "Ses Ayarları", hint: "Kadın / erkek · hız · ton", icon: AudioLines },
  { id: "donanim", code: "I", label: "Donanım Bilgileri", hint: "CPU · RAM · GPU · OS", icon: Cpu },
  { id: "depolama", code: "J", label: "Depolama Yönetimi", hint: "Disk · boş alan", icon: HardDrive },
  { id: "ajanlar", code: "K", label: "Ajan Yönetimi", hint: "Profiller · durum", icon: Bot },
  { id: "internet", code: "L", label: "İnternet ve Araçlar", hint: "Erişim · araçlar", icon: Globe },
  { id: "bilgisayar", code: "M", label: "Bilgisayar Kontrolü", hint: "Bağlantı · izinler", icon: Monitor },
  { id: "otomasyon", code: "N", label: "Otomasyon", hint: "Tekrarlanan görevler", icon: CalendarClock },
  { id: "entegrasyonlar", code: "O", label: "Entegrasyonlar", hint: "Servisler · eklentiler", icon: Plug },
  { id: "apk", code: "P", label: "APK / Uygulama", hint: "Dosyalar · uygulamalar", icon: Smartphone },
  { id: "guvenlik", code: "Q", label: "Yetkiler ve Güvenlik", hint: "İzinler · oturum", icon: ShieldCheck },
  { id: "denetim", code: "R", label: "Sistem Denetimi", hint: "Arıza tespit · onarım", icon: Stethoscope },
  { id: "yetenekler", code: "S", label: "Yetenek Kataloğu", hint: "Gerçek yetenekler · durum", icon: Sparkles },
];

export default function Settings() {
  const { category } = useParams();
  const navigate = useNavigate();
  const session = useSession();
  const settings = useSettings();
  const active = CATEGORIES.find((c) => c.id === category) ?? CATEGORIES[0];
  const [accentPreview, setAccentPreview] = useState<Accent | null>(null);
  const onAccentPreview = useCallback((a: Accent) => setAccentPreview(a), []);
  const bundle = settings.isError ? undefined : settings.data;
  const accent = (active.id === "genel" ? accentPreview : null) ?? bundle?.user.general.accent ?? "blue";
  const go = (id: string) => navigate(`/ayarlar/${id}`);

  const renderSection = () => {
    if (!bundle || !session.data) return null;
    switch (active.id) {
      case "genel": return <GeneralSection bundle={bundle} session={session.data} onAccentPreview={onAccentPreview} />;
      case "yapay-zeka": return <AiSection bundle={bundle} />;
      case "model": return <ModelSection bundle={bundle} />;
      case "api": return <ApiSection bundle={bundle} />;
      case "uzun-hafiza": return <LongMemorySection bundle={bundle} onJump={go} />;
      case "konusma": return <ConversationSection bundle={bundle} />;
      case "donanim": return <HardwareSection />;
      case "depolama": return <StorageSection onJump={go} />;
      case "hafiza": return <MemorySection />;
      case "ajanlar": return <AgentsSection bundle={bundle} />;
      case "internet": return <ToolsSection bundle={bundle} />;
      case "bilgisayar": return <ComputerSection bundle={bundle} />;
      case "ses": return <VoiceSection bundle={bundle} />;
      case "otomasyon": return <AutomationSection />;
      case "entegrasyonlar": return <IntegrationsSection bundle={bundle} onJump={go} />;
      case "apk": return <ApkSection bundle={bundle} />;
      case "yetenekler": return <CapabilitySection />;
      case "denetim": return <DiagnosticsSection onJump={go} />;
      default: return <SecuritySection bundle={bundle} />;
    }
  };

  return (
    <div className="sc-root" data-accent={accent} data-testid="settings-center">
      <div className="sc-backdrop" aria-hidden><span className="sc-glow sc-glow-a" /><span className="sc-glow sc-glow-b" /><span className="sc-gridlines" /></div>
      <header className="sc-top">
        <button className="sc-back" onClick={() => navigate("/")} data-testid="settings-back-button"><ArrowLeft size={15} /> Ana ekrana dön</button>
        <div className="sc-brand">
          <span className="sc-brand-glyph">J</span>
          <div><strong>AYARLAR <em>MERKEZİ</em></strong><span>RAMADAN J.A.R.V.I.S. · KONTROL ÇEKİRDEĞİ</span></div>
        </div>
        <div className="sc-top-user" data-testid="settings-user">
          {session.data ? `${session.data.user.display_name} · ${session.data.user.role === "admin" ? "YÖNETİCİ" : "OPERATÖR"}` : ""}
        </div>
      </header>
      <div className="sc-body">
        <nav className="sc-nav" aria-label="Ayar kategorileri" data-testid="settings-nav">
          {CATEGORIES.map((c, i) => {
            const Icon = c.icon;
            return (
              <motion.button key={c.id} className={`sc-nav-item${c.id === active.id ? " is-active" : ""}`} onClick={() => go(c.id)}
                initial={{ opacity: 0, x: -14 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: 0.02 * i, duration: 0.35 }}
                aria-current={c.id === active.id ? "page" : undefined} data-testid={`settings-nav-${c.id}`}>
                <span className="sc-nav-code">{c.code}</span>
                <Icon size={16} />
                <span className="sc-nav-text"><b>{c.label}</b><small>{c.hint}</small></span>
              </motion.button>
            );
          })}
          <button className="sc-nav-item" onClick={() => navigate("/uygulamalar")} data-testid="settings-nav-app-center">
            <span className="sc-nav-code">★</span><Plug size={16} />
            <span className="sc-nav-text"><b>Uygulama Merkezi</b><small>Bağlantılar · uzman ajanlar</small></span>
          </button>
        </nav>
        <main className="sc-main" data-testid={`settings-panel-${active.id}`}>
          {settings.isPending && <div className="sc-skeleton" data-testid="settings-loading"><span /><span /><span /></div>}
          {settings.isError && <Notice tone="warn" testId="settings-load-error">Ayarlar sunucudan alınamadı. Bağlantıyı kontrol edip sayfayı yenileyin.</Notice>}
          <AnimatePresence mode="wait">
            <motion.div key={active.id} className="sc-section" initial={{ opacity: 0, y: 14, filter: "blur(6px)" }} animate={{ opacity: 1, y: 0, filter: "blur(0px)" }}
              exit={{ opacity: 0, y: -10, filter: "blur(6px)" }} transition={{ duration: 0.32, ease: [0.22, 1, 0.36, 1] }}>
              {renderSection()}
            </motion.div>
          </AnimatePresence>
        </main>
      </div>
      <Toaster richColors theme="dark" />
    </div>
  );
}
