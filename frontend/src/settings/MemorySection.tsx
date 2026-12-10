import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { apiDelete, apiGet, apiPatch, apiPost } from "@/lib/api";
import { TASK_STATUS_LABEL, formatDateTime } from "@/lib/ops";
import type { MemoryCreate, MemoryEntry, MemoryKind, MemoryOverview, MemorySearchResult, MemoryUpdate } from "@/lib/settings";
import { MEMORY_KIND_LABEL, settingsKeys, useSettingsMutation } from "@/lib/settings";
import { useConversation } from "@/holo/conversation";
import { Card, Empty, Notice, SectionHead, Stat } from "@/settings/ui";

const KINDS: MemoryKind[] = ["fact", "preference", "profile", "note"];
const toTags = (t: string) => t.split(",").map((s) => s.trim()).filter(Boolean);

function EntryRow({ e }: { e: MemoryEntry }) {
  const [edit, setEdit] = useState(false);
  const [content, setContent] = useState(e.content);
  const [tags, setTags] = useState(e.tags.join(", "));
  const [kind, setKind] = useState<MemoryKind>(e.kind);
  const save = useSettingsMutation((b: MemoryUpdate) => apiPatch<MemoryEntry>(`/memory/${e.id}`, b), "Hafıza kaydı güncellendi", () => setEdit(false));
  const del = useSettingsMutation(() => apiDelete<void>(`/memory/${e.id}`), "Hafıza kaydı silindi");
  return (
    <div className="sc-list-item" data-testid={`memory-entry-${e.id}`}>
      {edit ? (
        <div className="sc-editor">
          <select className="sc-input" value={kind} onChange={(ev) => setKind(ev.target.value as MemoryKind)} data-testid="memory-edit-kind-select">
            {KINDS.map((k) => <option key={k} value={k}>{MEMORY_KIND_LABEL[k]}</option>)}
          </select>
          <textarea className="sc-input" rows={3} value={content} onChange={(ev) => setContent(ev.target.value)} data-testid="memory-edit-content-input" />
          <input className="sc-input" value={tags} onChange={(ev) => setTags(ev.target.value)} placeholder="etiketler, virgülle" data-testid="memory-edit-tags-input" />
          <div className="sc-actions">
            <button className="sc-btn sc-btn-ghost" onClick={() => setEdit(false)} data-testid="memory-edit-cancel-button">Vazgeç</button>
            <button className="sc-btn sc-btn-primary" disabled={!content.trim() || save.isPending} onClick={() => save.mutate({ kind, content: content.trim(), tags: toTags(tags) })} data-testid="memory-edit-save-button">Kaydet</button>
          </div>
        </div>
      ) : (
        <>
          <div className="sc-list-main">
            <strong><em>{MEMORY_KIND_LABEL[e.kind].toLocaleUpperCase("tr-TR")}{e.source === "auto" ? " · OTOMATİK" : ""}</em></strong>
            <span data-testid="memory-entry-content">{e.content}</span>
            <span className="mono sc-dim">{formatDateTime(e.created_at)}{e.tags.length ? ` · #${e.tags.join(" #")}` : ""}</span>
          </div>
          <div className="sc-list-side sc-inline">
            <button className="sc-btn sc-btn-ghost" onClick={() => setEdit(true)} data-testid={`memory-entry-edit-button-${e.id}`}>Düzenle</button>
            <button className="sc-btn sc-btn-ghost" disabled={del.isPending} onClick={() => del.mutate(undefined)} data-testid={`memory-entry-delete-button-${e.id}`}>Sil</button>
          </div>
        </>
      )}
    </div>
  );
}

export default function MemorySection() {
  const conversation = useConversation();
  const overview = useQuery({ queryKey: settingsKeys.memoryOverview, queryFn: () => apiGet<MemoryOverview>("/memory/overview"), retry: false });
  const list = useQuery({ queryKey: settingsKeys.memory, queryFn: () => apiGet<MemoryEntry[]>("/memory"), retry: false });
  const [filter, setFilter] = useState<MemoryKind | "all">("all");
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const search = useQuery({ queryKey: settingsKeys.memorySearch(query), queryFn: () => apiGet<MemorySearchResult>(`/memory/search?q=${encodeURIComponent(query)}`), enabled: !!query, retry: false });
  const [draft, setDraft] = useState({ kind: "fact" as MemoryKind, content: "", tags: "" });
  const [confirmClear, setConfirmClear] = useState(false);
  const create = useSettingsMutation((b: MemoryCreate) => apiPost<MemoryEntry>("/memory", b), "Hafızaya kaydedildi", () => setDraft({ ...draft, content: "", tags: "" }));
  const clear = useSettingsMutation(() => apiDelete<void>("/memory"), "Tüm hafıza kayıtları silindi", () => setConfirmClear(false));
  const o = overview.isError ? undefined : overview.data;
  const entries = (list.isError ? [] : list.data ?? []).filter((e) => filter === "all" || e.kind === filter);

  return (
    <>
      <SectionHead code="F" title="Hafıza Yönetimi" desc="Hafıza kayıtlarını görüntüleme, arama, düzenleme ve silme. JARVIS'in sohbette otomatik kaydettikleri “OTOMATİK” olarak işaretlenir." />
      <Notice testId="memory-ai-notice">Kayıtlar veritabanında kalıcı olarak saklanır ve JARVIS yapay zekâ sohbetinde her yanıtta bunları kullanır (mesajınızla eşleşenler önce).</Notice>
      <div className="sc-stats">
        <Stat label="Hafıza kaydı" value={o?.entries_total ?? "—"} testId="memory-stat-entries" />
        <Stat label="Görev hafızası" value={o ? `${o.tasks_total}` : "—"} testId="memory-stat-tasks" />
        <Stat label="Açık görev" value={o?.tasks_open ?? "—"} testId="memory-stat-open" />
        <Stat label="Bu oturumdaki mesaj" value={conversation.length} testId="memory-stat-conversation" />
      </div>
      <div className="sc-grid">
        <Card title="Hafıza arama" wide testId="memory-search-card">
          <form className="sc-inline" onSubmit={(e) => { e.preventDefault(); setQuery(q.trim()); }}>
            <input className="sc-input" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Hafıza kayıtlarında ve görevlerde ara…" data-testid="memory-search-input" />
            <button className="sc-btn sc-btn-primary" disabled={!q.trim()} data-testid="memory-search-button">Ara</button>
          </form>
          {query && search.data && (
            <div className="sc-search-results" data-testid="memory-search-results">
              <small>{search.data.entries.length} hafıza kaydı · {search.data.tasks.length} görev</small>
              {search.data.entries.map((e) => <div key={e.id} className="sc-hit"><em>{MEMORY_KIND_LABEL[e.kind]}</em> {e.content}</div>)}
              {search.data.tasks.map((t) => <div key={t.id} className="sc-hit"><em>GÖREV · {TASK_STATUS_LABEL[t.status]}</em> {t.title}</div>)}
              {!search.data.entries.length && !search.data.tasks.length && <Empty>Sonuç bulunamadı.</Empty>}
            </div>
          )}
        </Card>
        <Card title="Yeni hafıza kaydı" testId="memory-new-card">
          <select className="sc-input" value={draft.kind} onChange={(e) => setDraft({ ...draft, kind: e.target.value as MemoryKind })} data-testid="memory-new-kind-select">
            {KINDS.map((k) => <option key={k} value={k}>{MEMORY_KIND_LABEL[k]}</option>)}
          </select>
          <textarea className="sc-input" rows={3} maxLength={2000} value={draft.content} onChange={(e) => setDraft({ ...draft, content: e.target.value })} placeholder="ör. Sabah toplantılarım 09:30'da başlar." data-testid="memory-new-content-input" />
          <input className="sc-input" value={draft.tags} onChange={(e) => setDraft({ ...draft, tags: e.target.value })} placeholder="etiketler, virgülle (ör. iş, takvim)" data-testid="memory-new-tags-input" />
          <div className="sc-actions">
            <button className="sc-btn sc-btn-primary" disabled={!draft.content.trim() || create.isPending} onClick={() => create.mutate({ kind: draft.kind, content: draft.content.trim(), tags: toTags(draft.tags) })} data-testid="memory-new-save-button">Hafızaya ekle</button>
          </div>
        </Card>
        <Card title="Konuşma geçmişi" aside={<span className="sc-dim mono">BU OTURUM · KALICI DEĞİL</span>} testId="memory-conversation-card">
          {conversation.length === 0 ? <Empty>Bu oturumda henüz konuşma yok.</Empty> : (
            <div className="sc-convo">
              {conversation.slice(-12).map((m) => <p key={m.id}><b>{m.from === "user" ? "SEN" : "JARVIS"}</b> {m.text}</p>)}
            </div>
          )}
        </Card>
        <Card title="Kayıtlı hafıza" wide testId="memory-list-card" aside={
          confirmClear
            ? <button className="sc-btn sc-btn-danger" onClick={() => clear.mutate(undefined)} data-testid="memory-clear-confirm-button">Hepsini sil — emin misiniz?</button>
            : <button className="sc-btn sc-btn-ghost" disabled={!o?.entries_total} onClick={() => setConfirmClear(true)} data-testid="memory-clear-button">Tümünü sil</button>}>
          <div className="sc-filters">
            {(["all", ...KINDS] as const).map((k) => (
              <button key={k} className={filter === k ? "is-on" : ""} onClick={() => setFilter(k)} data-testid={`memory-filter-${k}`}>
                {k === "all" ? "Tümü" : MEMORY_KIND_LABEL[k]}{k !== "all" && o?.by_kind[k] ? ` · ${o.by_kind[k]}` : ""}
              </button>
            ))}
          </div>
          {list.isPending && <Empty>Yükleniyor…</Empty>}
          {!list.isPending && entries.length === 0 && <Empty testId="memory-empty">Bu filtrede hafıza kaydı yok.</Empty>}
          {entries.map((e) => <EntryRow key={e.id} e={e} />)}
        </Card>
      </div>
    </>
  );
}
