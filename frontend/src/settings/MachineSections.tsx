import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { apiDelete, apiGet } from "@/lib/api";
import { formatDateTime } from "@/lib/ops";
import { isAdmin, useSession } from "@/lib/auth";
import type { ConversationMessage, DiskInfo, HardwareInfo, RecallPreview, SettingsBundle, StorageInfo } from "@/lib/settings";
import { MEMORY_KIND_LABEL, formatBytes, useSettingsMutation } from "@/lib/settings";
import { Card, Chip, Empty, Notice, Row, SectionHead, Stat } from "@/settings/ui";

// ---------------- E. Uzun Süreli Hafıza ----------------
export function LongMemorySection({ bundle, onJump }: { bundle: SettingsBundle; onJump: (id: string) => void }) {
  const conv = bundle.user.conversation;
  const [q, setQ] = useState("");
  const [filter, setFilter] = useState("");
  const history = useQuery({ queryKey: ["settings", "chat-history", filter], queryFn: () => apiGet<ConversationMessage[]>(`/chat/history?limit=200${filter ? `&q=${encodeURIComponent(filter)}` : ""}`), retry: false });
  const [rq, setRq] = useState("");
  const [recallQ, setRecallQ] = useState("");
  const recall = useQuery({ queryKey: ["settings", "recall", recallQ], queryFn: () => apiGet<RecallPreview>(`/chat/recall?q=${encodeURIComponent(recallQ)}`), enabled: !!recallQ, retry: false });
  const [confirm, setConfirm] = useState(false);
  const clear = useSettingsMutation(() => apiDelete<void>("/chat/history"), "Konuşma geçmişi silindi", () => setConfirm(false));
  const del = useSettingsMutation((id: string) => apiDelete<void>(`/chat/history/${id}`), undefined);
  const msgs = history.isError ? [] : history.data ?? [];
  return (
    <>
      <SectionHead code="E" title="Uzun Süreli Hafıza" desc="Önceki konuşmaları hatırlama, bilgileri otomatik kaydetme ve gerektiğinde geri çağırma." />
      <div className="sc-stats">
        <Stat label="Kayıtlı mesaj" value={msgs.length} testId="longmem-stat-messages" />
        <Stat label="Otomatik kayıt" value={conv.auto_memory ? "AÇIK" : "KAPALI"} testId="longmem-stat-auto" tone={conv.auto_memory ? "ok" : "off"} />
        <Stat label="Yanıt başına geçmiş" value={`${conv.history_turns} tur`} testId="longmem-stat-turns" />
      </div>
      <Notice testId="longmem-how-notice">Her yanıtta JARVIS şunları kullanır: hafıza kayıtlarınız (mesajınızla eşleşenler önce), son {conv.history_turns} konuşma turu ve önceki oturumlardan mesajınızla eşleşen konuşma parçaları. Kalıcı bir bilgi söylediğinizde JARVIS bunu {conv.auto_memory ? "otomatik olarak" : "yalnızca 'hatırla' dediğinizde"} hafızaya ekler. Bu ayarlar Konuşma Sistemi bölümünden değiştirilir.</Notice>
      <div className="sc-grid">
        <Card title="Hafızadan geri çağır" wide testId="longmem-recall-card">
          <form className="sc-inline" onSubmit={(e) => { e.preventDefault(); setRecallQ(rq.trim()); }}>
            <input className="sc-input" value={rq} onChange={(e) => setRq(e.target.value)} placeholder="ör. kahve tercihim ne?" data-testid="longmem-recall-input" />
            <button className="sc-btn sc-btn-primary" disabled={!rq.trim()} data-testid="longmem-recall-button">Geri çağır</button>
          </form>
          {recallQ && recall.data && (
            <div className="sc-search-results" data-testid="longmem-recall-results">
              <small>JARVIS bu soruya cevap verirken {recall.data.entries.length} hafıza kaydı ve {recall.data.messages.length} eski konuşma parçası kullanır</small>
              {recall.data.entries.slice(0, 10).map((e) => <div key={e.id} className="sc-hit"><em>{MEMORY_KIND_LABEL[e.kind]}{e.source === "auto" ? " · OTOMATİK" : ""}</em> {e.content}</div>)}
              {recall.data.messages.map((m) => <div key={m.id} className="sc-hit"><em>{m.role === "user" ? "SEN" : "JARVIS"} · {formatDateTime(m.created_at)}</em> {m.text}</div>)}
            </div>
          )}
          <div className="sc-actions"><button className="sc-btn sc-btn-ghost" onClick={() => onJump("hafiza")} data-testid="longmem-go-memory-button">Hafıza kayıtlarını yönet</button></div>
        </Card>
        <Card title="Konuşma arşivi" wide testId="longmem-history-card" aside={
          confirm ? <button className="sc-btn sc-btn-danger" onClick={() => clear.mutate(undefined)} data-testid="longmem-clear-confirm-button">Tümünü sil — emin misiniz?</button>
            : <button className="sc-btn sc-btn-ghost" disabled={!msgs.length} onClick={() => setConfirm(true)} data-testid="longmem-clear-button">Arşivi temizle</button>}>
          <form className="sc-inline" onSubmit={(e) => { e.preventDefault(); setFilter(q.trim()); }}>
            <input className="sc-input" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Konuşmalarda ara…" data-testid="longmem-history-search-input" />
            <button className="sc-btn sc-btn-ghost" data-testid="longmem-history-search-button">Ara</button>
          </form>
          {history.isPending && <Empty>Yükleniyor…</Empty>}
          {!history.isPending && msgs.length === 0 && <Empty testId="longmem-history-empty">Kayıtlı konuşma yok. Yapay zekâ ile yapılan her sohbet burada kalıcı olarak saklanır.</Empty>}
          <div className="sc-convo sc-convo-tall">
            {msgs.map((m) => (
              <p key={m.id} data-testid={`longmem-message-${m.id}`}>
                <b>{m.role === "user" ? "SEN" : `JARVIS${m.model ? ` · ${m.model}` : ""}`}</b> {m.text} <span className="sc-dim mono">{formatDateTime(m.created_at)}</span>
                <button className="sc-x" onClick={() => del.mutate(m.id)} aria-label="Mesajı sil" data-testid={`longmem-message-delete-${m.id}`}>×</button>
              </p>
            ))}
          </div>
        </Card>
      </div>
    </>
  );
}

// ---------------- Browser-side facts (what this device's browser reports) ----------------
interface BrowserFacts { cores: number | null; memoryGb: number | null; gpu: string; platform: string; screen: string; quota: number | null; usage: number | null }
function useBrowserFacts(): BrowserFacts | null {
  const [facts, setFacts] = useState<BrowserFacts | null>(null);
  useEffect(() => {
    let gpu = "okunamadı";
    try {
      const gl = document.createElement("canvas").getContext("webgl");
      const ext = gl?.getExtension("WEBGL_debug_renderer_info");
      gpu = (ext && gl ? String(gl.getParameter(ext.UNMASKED_RENDERER_WEBGL)) : gl ? String(gl.getParameter(gl.RENDERER)) : "WebGL yok") || gpu;
    } catch { /* keep default */ }
    const nav = navigator as Navigator & { deviceMemory?: number; userAgentData?: { platform?: string } };
    const base: BrowserFacts = { cores: nav.hardwareConcurrency ?? null, memoryGb: nav.deviceMemory ?? null, gpu, platform: nav.userAgentData?.platform || nav.platform || "bilinmiyor",
      screen: `${window.screen.width}×${window.screen.height} @${window.devicePixelRatio}x`, quota: null, usage: null };
    setFacts(base);
    void navigator.storage?.estimate?.().then((e) => setFacts({ ...base, quota: e.quota ?? null, usage: e.usage ?? null }));
  }, []);
  return facts;
}

const pctTone = (p: number) => (p >= 90 ? "error" : p >= 75 ? "warn" : "ok");
function Bar({ percent, testId }: { percent: number; testId?: string }) {
  return <div className={`sc-bar sc-bar-${pctTone(percent)}`} data-testid={testId}><i style={{ width: `${Math.min(100, percent)}%` }} /></div>;
}
const uptime = (s: number) => `${Math.floor(s / 86400)} gün ${Math.floor((s % 86400) / 3600)} sa`;

// ---------------- I. Donanım Bilgileri ----------------
export function HardwareSection() {
  const admin = isAdmin(useSession().data); // server machine details are admin-only
  const hw = useQuery({ queryKey: ["settings", "hardware"], queryFn: () => apiGet<HardwareInfo>("/machine/hardware"), retry: false, refetchInterval: 10000, enabled: admin });
  const b = useBrowserFacts();
  const h = hw.isError ? undefined : hw.data;
  return (
    <>
      <SectionHead code="I" title="Donanım Bilgileri" desc="İşlemci, bellek, GPU ve işletim sistemi — JARVIS sunucusundan ve bu cihazın tarayıcısından canlı okunur." />
      <Notice tone="warn" testId="hardware-source-notice">JARVIS şu an bulutta çalıştığı için "Sunucu" bilgileri bulut makinesine aittir. Windows bilgisayarınızın tam donanım bilgisi masaüstü uygulaması kurulduğunda bu ekranda görünecek. "Bu cihaz" kartı yalnızca tarayıcının paylaştığı sınırlı bilgileri gösterir.</Notice>
      {!admin && <Notice tone="warn" testId="hardware-admin-only">Sunucu donanım bilgileri güvenlik nedeniyle yalnızca yöneticiye gösterilir.</Notice>}
      {hw.isError && <Notice tone="warn">Donanım bilgisi alınamadı.</Notice>}
      {h && (
        <div className="sc-stats">
          <Stat label="İşlemci kullanımı" value={`%${h.cpu_percent.toFixed(0)}`} testId="hardware-stat-cpu" tone={pctTone(h.cpu_percent)} />
          <Stat label="Bellek kullanımı" value={`%${h.ram_percent.toFixed(0)}`} testId="hardware-stat-ram" tone={pctTone(h.ram_percent)} />
          <Stat label="Mantıksal çekirdek" value={h.cpu_logical} testId="hardware-stat-cores" />
          <Stat label="GPU" value={h.gpus.length || "YOK"} testId="hardware-stat-gpu" tone={h.gpus.length ? "ok" : "off"} />
        </div>
      )}
      <div className="sc-grid">
        <Card title="Sunucu · işlemci ve sistem" testId="hardware-server-card" aside={h && <span className="sc-dim mono">{formatDateTime(h.read_at)}</span>}>
          {!h && <Empty>{hw.isPending ? "Okunuyor…" : "—"}</Empty>}
          {h && <>
            <Row label="Çalışma ortamı"><span data-testid="hardware-runtime">{h.runtime}</span></Row>
            <Row label="İşletim sistemi"><span data-testid="hardware-os">{h.os_name}</span></Row>
            <Row label="Çekirdek (kernel)"><span className="mono">{h.kernel} · {h.arch}</span></Row>
            <Row label="İşlemci modeli"><span data-testid="hardware-cpu-model">{h.cpu_model}</span></Row>
            <Row label="Çekirdek sayısı"><span className="mono" data-testid="hardware-cpu-count">{h.cpu_physical ?? "?"} fiziksel · {h.cpu_logical} mantıksal{h.cpu_limit_cores ? ` · konteyner sınırı ${h.cpu_limit_cores}` : ""}</span></Row>
            <Row label="Frekans / yük"><span className="mono">{h.cpu_freq_mhz ? `${h.cpu_freq_mhz} MHz · ` : ""}yük {h.load_avg.join(" / ") || "—"}</span></Row>
            <Row label="Çalışma süresi"><span className="mono">{uptime(h.uptime_seconds)} · Python {h.python}</span></Row>
          </>}
        </Card>
        <Card title="Sunucu · bellek ve GPU" testId="hardware-memory-card">
          {h && <>
            <Row label="Toplam RAM" hint={`kullanılan ${formatBytes(h.ram_used)} · boş ${formatBytes(h.ram_available)}`}><span className="mono" data-testid="hardware-ram-total">{formatBytes(h.ram_total)}</span></Row>
            <Bar percent={h.ram_percent} testId="hardware-ram-bar" />
            {h.container_memory_limit != null && <Row label="Konteyner bellek sınırı" hint={h.container_memory_used != null ? `JARVIS konteyneri ${formatBytes(h.container_memory_used)} kullanıyor` : undefined}><span className="mono">{formatBytes(h.container_memory_limit)}</span></Row>}
            <Row label="GPU" hint={h.gpu_note}>
              {h.gpus.length ? <span data-testid="hardware-gpu">{h.gpus.map((g) => `${g.name}${g.memory_total ? ` · ${formatBytes(g.memory_total)}` : ""}`).join(", ")}</span> : <Chip state="off" testId="hardware-gpu">GPU YOK</Chip>}
            </Row>
          </>}
        </Card>
        <Card title="Bu cihaz (tarayıcının bildirdiği)" wide testId="hardware-browser-card">
          {b && <>
            <Row label="Platform"><span data-testid="hardware-browser-platform">{b.platform}</span></Row>
            <Row label="İşlemci çekirdeği" hint="tarayıcının bildirdiği mantıksal çekirdek"><span className="mono" data-testid="hardware-browser-cores">{b.cores ?? "paylaşılmıyor"}</span></Row>
            <Row label="Bellek (yaklaşık)" hint="tarayıcılar gizlilik için en fazla 8 GB bildirir"><span className="mono">{b.memoryGb ? `≥ ${b.memoryGb} GB` : "paylaşılmıyor"}</span></Row>
            <Row label="GPU / grafik"><span data-testid="hardware-browser-gpu">{b.gpu}</span></Row>
            <Row label="Ekran"><span className="mono">{b.screen}</span></Row>
          </>}
        </Card>
      </div>
    </>
  );
}

// ---------------- J. Depolama Yönetimi ----------------
function DiskRow({ d }: { d: DiskInfo }) {
  return (
    <div className="sc-list-item" data-testid={`storage-disk-${d.mount}`}>
      <div className="sc-list-main">
        <strong>{d.mount} <em>{d.fstype} · {d.device}</em></strong>
        <span className="mono">toplam {formatBytes(d.total)} · kullanılan {formatBytes(d.used)} · boş {formatBytes(d.free)}</span>
        <Bar percent={d.percent} />
      </div>
      <div className="sc-list-side"><Chip state={pctTone(d.percent)}>%{d.percent.toFixed(0)} DOLU</Chip></div>
    </div>
  );
}

export function StorageSection({ onJump }: { onJump: (id: string) => void }) {
  const admin = isAdmin(useSession().data);
  const st = useQuery({ queryKey: ["settings", "storage"], queryFn: () => apiGet<StorageInfo>("/machine/storage"), retry: false, refetchInterval: 30000, enabled: admin });
  const b = useBrowserFacts();
  const s = st.isError ? undefined : st.data;
  const main = s?.disks[0];
  return (
    <>
      <SectionHead code="J" title="Depolama Yönetimi" desc="Disk kapasitesi, kullanılan ve boş alan; JARVIS verilerinin kapladığı yer." />
      <Notice tone="warn" testId="storage-source-notice">Diskler JARVIS sunucusunun (bulut) diskleridir. Windows bilgisayarınızın C:/D: sürücüleri masaüstü uygulaması kurulduğunda görünecek.</Notice>
      {!admin && <Notice tone="warn" testId="storage-admin-only">Sunucu disk bilgileri güvenlik nedeniyle yalnızca yöneticiye gösterilir.</Notice>}
      {main && (
        <div className="sc-stats">
          <Stat label={`Toplam (${main.mount})`} value={formatBytes(main.total)} testId="storage-stat-total" />
          <Stat label="Kullanılan" value={formatBytes(main.used)} testId="storage-stat-used" tone={pctTone(main.percent)} />
          <Stat label="Boş" value={formatBytes(main.free)} testId="storage-stat-free" tone="ok" />
        </div>
      )}
      <div className="sc-grid">
        <Card title="Sunucu diskleri" wide testId="storage-disks-card" aside={s && <span className="sc-dim mono">{formatDateTime(s.read_at)}</span>}>
          {st.isPending && <Empty>Okunuyor…</Empty>}
          {s?.disks.map((d) => <DiskRow key={d.mount} d={d} />)}
        </Card>
        <Card title="JARVIS verileri" testId="storage-jarvis-card">
          {s && <>
            <Row label="Veritabanı (veri / disk)"><span className="mono" data-testid="storage-db-size">{formatBytes(s.jarvis.db_data_bytes)} / {formatBytes(s.jarvis.db_storage_bytes)}</span></Row>
            <Row label="Dizinler"><span className="mono">{formatBytes(s.jarvis.db_index_bytes)} · {s.jarvis.collections} koleksiyon</span></Row>
            <Row label="APK dosyaları"><span className="mono">{s.jarvis.apk_count} dosya · {formatBytes(s.jarvis.apk_bytes)}</span></Row>
            <Row label="Hafıza / konuşma"><span className="mono">{s.jarvis.memory_entries} kayıt · {s.jarvis.chat_messages} mesaj</span></Row>
            <div className="sc-actions">
              <button className="sc-btn sc-btn-ghost" onClick={() => onJump("apk")} data-testid="storage-go-apk-button">APK'ları yönet</button>
              <button className="sc-btn sc-btn-ghost" onClick={() => onJump("uzun-hafiza")} data-testid="storage-go-history-button">Konuşma arşivi</button>
            </div>
          </>}
        </Card>
        <Card title="Bu tarayıcının depolama kotası" testId="storage-browser-card">
          <p className="sc-dim">Tarayıcının bu site için ayırdığı alan; bilgisayarınızın disk boyutu değildir.</p>
          {b && <Row label="Kota / kullanılan"><span className="mono" data-testid="storage-browser-quota">{b.quota != null ? `${formatBytes(b.quota)} / ${formatBytes(b.usage ?? 0)}` : "paylaşılmıyor"}</span></Row>}
        </Card>
      </div>
    </>
  );
}
