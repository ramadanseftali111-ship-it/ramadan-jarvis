import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { apiDelete, apiGet, apiPatch, apiPost, apiPut } from "@/lib/api";
import { PRIORITY_LABEL, formatDateTime } from "@/lib/ops";
import type { TaskPriority } from "@/lib/ops";
import type { Automation, AutomationCreate, AutomationEnabledUpdate, AutomationRun, ScheduleType } from "@/lib/settings";
import { WEEKDAY_SHORT, describeSchedule, settingsKeys, useSettingsMutation } from "@/lib/settings";
import { Card, Chip, Empty, Notice, SectionHead, Stat, Toggle } from "@/settings/ui";

const EMPTY: AutomationCreate = { title: "", task_title: "", task_description: "", task_priority: "medium", schedule_type: "daily", time: "09:00", weekdays: [0], day_of_month: 1, run_date: null, timezone: "Europe/Istanbul", enabled: true };
const TYPES: { id: ScheduleType; label: string }[] = [{ id: "daily", label: "Her gün" }, { id: "weekly", label: "Haftalık" }, { id: "monthly", label: "Aylık" }, { id: "once", label: "Tek sefer" }];
const ZONES = ["Europe/Istanbul", "UTC", "Europe/Berlin", "Europe/London"];

function AutomationForm({ initial, onSubmit, pending, onCancel, testId }: { initial: AutomationCreate; onSubmit: (b: AutomationCreate) => void; pending: boolean; onCancel?: () => void; testId: string }) {
  const [f, setF] = useState(initial);
  const set = <K extends keyof AutomationCreate>(k: K, v: AutomationCreate[K]) => setF((x) => ({ ...x, [k]: v }));
  const valid = f.title.trim() && f.task_title.trim() && (f.schedule_type !== "weekly" || f.weekdays.length) && (f.schedule_type !== "once" || f.run_date);
  return (
    <div className="sc-editor" data-testid={testId}>
      <div className="sc-form-grid">
        <label>Otomasyon adı<input className="sc-input" value={f.title} onChange={(e) => set("title", e.target.value)} placeholder="ör. Pazartesi sipariş kontrolü" data-testid={`${testId}-title-input`} /></label>
        <label>Eklenecek görev<input className="sc-input" value={f.task_title} onChange={(e) => set("task_title", e.target.value)} placeholder="ör. Siparişleri kontrol et" data-testid={`${testId}-task-title-input`} /></label>
        <label>Öncelik
          <select className="sc-input" value={f.task_priority} onChange={(e) => set("task_priority", e.target.value as TaskPriority)} data-testid={`${testId}-priority-select`}>
            {(["low", "medium", "high"] as const).map((p) => <option key={p} value={p}>{PRIORITY_LABEL[p]}</option>)}
          </select>
        </label>
        <label>Tekrar
          <select className="sc-input" value={f.schedule_type} onChange={(e) => set("schedule_type", e.target.value as ScheduleType)} data-testid={`${testId}-type-select`}>
            {TYPES.map((t) => <option key={t.id} value={t.id}>{t.label}</option>)}
          </select>
        </label>
        <label>Saat<input className="sc-input" type="time" value={f.time} onChange={(e) => set("time", e.target.value)} data-testid={`${testId}-time-input`} /></label>
        <label>Saat dilimi
          <select className="sc-input" value={f.timezone} onChange={(e) => set("timezone", e.target.value)} data-testid={`${testId}-timezone-select`}>
            {ZONES.map((z) => <option key={z} value={z}>{z}</option>)}
          </select>
        </label>
        {f.schedule_type === "weekly" && (
          <div className="sc-span-2 sc-days">
            {WEEKDAY_SHORT.map((d, i) => (
              <button key={d} className={f.weekdays.includes(i) ? "is-on" : ""} data-testid={`${testId}-day-${i}`}
                onClick={() => set("weekdays", f.weekdays.includes(i) ? f.weekdays.filter((x) => x !== i) : [...f.weekdays, i].sort())}>{d}</button>
            ))}
          </div>
        )}
        {f.schedule_type === "monthly" && (
          <label>Ayın günü (1–28)<input className="sc-input" type="number" min={1} max={28} value={f.day_of_month ?? 1} onChange={(e) => set("day_of_month", Math.min(28, Math.max(1, Number(e.target.value) || 1)))} data-testid={`${testId}-dom-input`} /></label>
        )}
        {f.schedule_type === "once" && (
          <label>Tarih<input className="sc-input" type="date" value={f.run_date ?? ""} onChange={(e) => set("run_date", e.target.value || null)} data-testid={`${testId}-date-input`} /></label>
        )}
        <label className="sc-span-2">Görev açıklaması (isteğe bağlı)<textarea className="sc-input" rows={2} value={f.task_description} onChange={(e) => set("task_description", e.target.value)} data-testid={`${testId}-description-input`} /></label>
      </div>
      <div className="sc-actions">
        {onCancel && <button className="sc-btn sc-btn-ghost" onClick={onCancel} data-testid={`${testId}-cancel-button`}>Vazgeç</button>}
        <button className="sc-btn sc-btn-primary" disabled={!valid || pending} data-testid={`${testId}-save-button`}
          onClick={() => onSubmit({ ...f, title: f.title.trim(), task_title: f.task_title.trim(), run_date: f.schedule_type === "once" ? f.run_date : null, day_of_month: f.schedule_type === "monthly" ? f.day_of_month : null, weekdays: f.schedule_type === "weekly" ? f.weekdays : [] })}>Kaydet</button>
      </div>
    </div>
  );
}

function AutomationRow({ a }: { a: Automation }) {
  const [edit, setEdit] = useState(false);
  const toggle = useSettingsMutation((b: AutomationEnabledUpdate) => apiPatch<Automation>(`/automations/${a.id}/enabled`, b), undefined);
  const run = useSettingsMutation(() => apiPost<AutomationRun>(`/automations/${a.id}/run`), "Görev listesine eklendi");
  const save = useSettingsMutation((b: AutomationCreate) => apiPut<Automation>(`/automations/${a.id}`, b), "Otomasyon güncellendi", () => setEdit(false));
  const del = useSettingsMutation(() => apiDelete<void>(`/automations/${a.id}`), "Otomasyon silindi");
  return (
    <div className="sc-list-item" data-testid={`automation-row-${a.id}`}>
      <div className="sc-list-main">
        <strong>{a.title} <em>{describeSchedule(a)}</em></strong>
        <span>→ görev: “{a.task_title}” · öncelik {PRIORITY_LABEL[a.task_priority].toLocaleLowerCase("tr-TR")}</span>
        <span className="mono sc-dim" data-testid={`automation-next-${a.id}`}>sonraki: {a.enabled && a.next_run_at ? formatDateTime(a.next_run_at) : "—"} · son: {a.last_run_at ? formatDateTime(a.last_run_at) : "henüz yok"} · {a.run_count} çalışma · {a.timezone}</span>
      </div>
      <div className="sc-list-side">
        <Chip state={a.enabled ? (a.next_run_at ? "ok" : "off") : "off"} testId={`automation-status-${a.id}`}>{a.enabled ? (a.next_run_at ? "PLANLI" : "TAMAMLANDI") : "DURDURULDU"}</Chip>
        <div className="sc-inline">
          <Toggle checked={a.enabled} onChange={(v) => toggle.mutate({ enabled: v })} testId={`automation-enabled-switch-${a.id}`} label="Etkin" />
          <button className="sc-btn sc-btn-ghost" disabled={run.isPending} onClick={() => run.mutate(undefined)} data-testid={`automation-run-button-${a.id}`}>Şimdi çalıştır</button>
          <button className="sc-btn sc-btn-ghost" onClick={() => setEdit(!edit)} data-testid={`automation-edit-button-${a.id}`}>Düzenle</button>
          <button className="sc-btn sc-btn-ghost" disabled={del.isPending} onClick={() => del.mutate(undefined)} data-testid={`automation-delete-button-${a.id}`}>Sil</button>
        </div>
      </div>
      {edit && <AutomationForm initial={a} pending={save.isPending} onSubmit={(b) => save.mutate(b)} onCancel={() => setEdit(false)} testId="automation-edit" />}
    </div>
  );
}

export default function AutomationSection() {
  const list = useQuery({ queryKey: settingsKeys.automations, queryFn: () => apiGet<Automation[]>("/automations"), retry: false, refetchInterval: 30000 });
  const runs = useQuery({ queryKey: settingsKeys.runs, queryFn: () => apiGet<AutomationRun[]>("/automations/runs?limit=30"), retry: false, refetchInterval: 30000 });
  const [formKey, setFormKey] = useState(0);
  const create = useSettingsMutation((b: AutomationCreate) => apiPost<Automation>("/automations", b), "Otomasyon planlandı", () => setFormKey((k) => k + 1));
  const items = list.isError ? [] : list.data ?? [];
  const history = runs.isError ? [] : runs.data ?? [];
  return (
    <>
      <SectionHead code="N" title="Otomasyon" desc="Tekrarlanan görevler: zamanı geldiğinde JARVIS görev listenize otomatik olarak yeni görev ekler." />
      <Notice testId="automation-scheduler-notice">Zamanlayıcı aktif: planlar yayındaki uygulamada 15 dakikada bir, uygulama açıkken ise birkaç saniye içinde kontrol edilir. Bu yüzden bir görev planlanan saatten en fazla 15 dakika sonra eklenebilir.</Notice>
      <div className="sc-stats">
        <Stat label="Otomasyon" value={items.length} testId="automation-stat-total" />
        <Stat label="Aktif" value={items.filter((a) => a.enabled && a.next_run_at).length} testId="automation-stat-active" tone="ok" />
        <Stat label="Toplam çalışma" value={items.reduce((n, a) => n + a.run_count, 0)} testId="automation-stat-runs" />
      </div>
      <div className="sc-grid">
        <Card title="Planlı görevler" wide testId="automation-list-card">
          {list.isPending && <Empty>Yükleniyor…</Empty>}
          {!list.isPending && items.length === 0 && <Empty testId="automation-empty">Henüz otomasyon yok.</Empty>}
          {items.map((a) => <AutomationRow key={a.id} a={a} />)}
        </Card>
        <Card title="Yeni otomasyon" wide testId="automation-new-card">
          <AutomationForm key={formKey} initial={EMPTY} pending={create.isPending} onSubmit={(b) => create.mutate(b)} testId="automation-new" />
        </Card>
        <Card title="Görev geçmişi" wide testId="automation-history-card">
          {history.length === 0 && <Empty testId="automation-history-empty">Henüz çalışma yok.</Empty>}
          {history.map((r) => (
            <div key={r.id} className="sc-hit" data-testid={`automation-run-${r.id}`}>
              <em>{formatDateTime(r.run_at)} · {r.trigger === "manual" ? "ELLE" : "PLANLI"}</em> {r.automation_title} → {r.status === "created" ? `görev eklendi: “${r.task_title}”` : `hata: ${r.error}`}
            </div>
          ))}
        </Card>
      </div>
    </>
  );
}
