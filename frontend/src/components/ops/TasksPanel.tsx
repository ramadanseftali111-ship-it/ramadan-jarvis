import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Check, CirclePlay, ListTodo, Plus, X } from "lucide-react";
import { apiGet, apiPatch, apiPost } from "@/lib/api";
import { isAdmin, useSession } from "@/lib/auth";
import { PRIORITY_LABEL, TASK_STATUS_LABEL, formatDateTime, opsKeys, useOpsMutation } from "@/lib/ops";
import type { Task, TaskCreate, TaskPriority, TaskStatus } from "@/lib/ops";
import { OpsEmpty, OpsError, OpsField, OpsHead, Tag } from "@/components/ops/shared";
import LiveUsage from "@/components/ops/LiveUsage";
import type { Tone } from "@/components/ops/shared";

const EMPTY_FORM: TaskCreate = { title: "", description: "", priority: "medium" };
const STATUS_TONE: Record<TaskStatus, Tone> = { todo: "cyan", in_progress: "blue", done: "green", cancelled: "slate" };
const PRIORITY_TONE: Record<TaskPriority, Tone> = { low: "slate", medium: "cyan", high: "amber" };
const FILTERS: (TaskStatus | "all")[] = ["all", "todo", "in_progress", "done", "cancelled"];

export default function TasksPanel() {
  const [form, setForm] = useState<TaskCreate>(EMPTY_FORM);
  const [filter, setFilter] = useState<TaskStatus | "all">("all");
  const tasks = useQuery({ queryKey: opsKeys.tasks, queryFn: () => apiGet<Task[]>("/tasks") });
  const session = useSession();
  const admin = isAdmin(session.data);
  // Automation tasks have no owner; only admins can read them (GET /tasks/system) and they never
  // appear in the personal list above.
  const systemTasks = useQuery({ queryKey: [...opsKeys.tasks, "system"], queryFn: () => apiGet<Task[]>("/tasks/system"), enabled: admin });
  const create = useOpsMutation((body: TaskCreate) => apiPost<Task>("/tasks", body), "Görev veritabanına kaydedildi", () => setForm(EMPTY_FORM));
  const update = useOpsMutation(
    ({ id, status }: { id: string; status: TaskStatus }) => apiPatch<Task>(`/tasks/${id}/status`, { status }),
    "Görev durumu güncellendi",
  );

  const list = tasks.isError ? [] : tasks.data ?? [];
  const visible = filter === "all" ? list : list.filter((task) => task.status === filter);
  const count = (status: TaskStatus | "all") => (status === "all" ? list.length : list.filter((task) => task.status === status).length);

  return (
    <div className="report-page" data-testid="tasks-page">
      <OpsHead eyebrow="OPERASYON / GÖREVLER · CANLI VERİ" title="Görev kuyruğu" description="Görevler MongoDB'de kalıcı olarak saklanır; her oluşturma ve durum değişikliği denetim kaydına yazılır." aside={<div className="flex items-center gap-3"><LiveUsage /><Tag tone="green" testId="tasks-total-tag"><ListTodo size={12} /> {list.length} GÖREV</Tag></div>} />
      <form
        className="hud-card ops-form"
        data-testid="task-create-form"
        onSubmit={(event) => { event.preventDefault(); if (form.title.trim()) create.mutate({ ...form, title: form.title.trim() }); }}
      >
        <OpsField label="GÖREV BAŞLIĞI" htmlFor="task-title" className="ops-span-2">
          <input id="task-title" className="ops-input" value={form.title} maxLength={200} onChange={(e) => setForm({ ...form, title: e.target.value })} placeholder="Örn. Sipariş teyit akışını tasarla" data-testid="task-title-input" />
        </OpsField>
        <OpsField label="ÖNCELİK" htmlFor="task-priority">
          <select id="task-priority" className="ops-input" value={form.priority} onChange={(e) => setForm({ ...form, priority: e.target.value as TaskPriority })} data-testid="task-priority-select">
            {(Object.keys(PRIORITY_LABEL) as TaskPriority[]).map((p) => <option key={p} value={p}>{PRIORITY_LABEL[p]}</option>)}
          </select>
        </OpsField>
        <OpsField label="AÇIKLAMA (İSTEĞE BAĞLI)" htmlFor="task-description" className="ops-span-3">
          <textarea id="task-description" className="ops-input ops-textarea" value={form.description} maxLength={2000} onChange={(e) => setForm({ ...form, description: e.target.value })} placeholder="Kısa not" data-testid="task-description-input" />
        </OpsField>
        <div className="ops-form-foot ops-span-3">
          <span className="text-[11px] text-slate-500">Yazılan görev yalnızca kaydedilir; bu fazda yapay zekâ tarafından otomatik yürütülmez.</span>
          <button type="submit" className="primary-button" disabled={!form.title.trim() || create.isPending} data-testid="task-create-submit-button"><Plus size={14} /> {create.isPending ? "KAYDEDİLİYOR" : "GÖREV EKLE"}</button>
        </div>
      </form>

      <div className="filter-tabs mt-6 w-fit" role="group" aria-label="Görev filtresi">
        {FILTERS.map((f) => <button key={f} className={filter === f ? "filter-active" : ""} onClick={() => setFilter(f)} data-testid={`task-filter-${f}-button`}>{f === "all" ? "TÜMÜ" : TASK_STATUS_LABEL[f]} · {count(f)}</button>)}
      </div>

      <OpsError show={tasks.isError} testId="tasks-error" />
      <div className="ops-list" data-testid="task-list">
        {tasks.isLoading ? <div className="ops-skeleton" /> : visible.length === 0 ? <OpsEmpty text="Bu filtrede görev yok. Yukarıdan ilk görevi ekleyin." testId="task-empty-state" /> : visible.map((task) => (
          <div className="ops-row" key={task.id} data-testid={`task-row-${task.id}`}>
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-2">
                <span className="ops-row-title" data-testid="task-row-title">{task.title}</span>
                <Tag tone={STATUS_TONE[task.status]} testId="task-row-status">{TASK_STATUS_LABEL[task.status]}</Tag>
                <Tag tone={PRIORITY_TONE[task.priority]} testId="task-row-priority">{PRIORITY_LABEL[task.priority]}</Tag>
              </div>
              {task.description && <p className="ops-row-text">{task.description}</p>}
              <div className="ops-row-meta mono">OLUŞTURULDU {formatDateTime(task.created_at)} · GÜNCELLENDİ {formatDateTime(task.updated_at)}</div>
            </div>
            <div className="ops-row-actions">
              {task.status === "todo" && <button className="outline-button" disabled={update.isPending} onClick={() => update.mutate({ id: task.id, status: "in_progress" })} data-testid="task-start-button"><CirclePlay size={14} /> BAŞLAT</button>}
              {(task.status === "todo" || task.status === "in_progress") && <button className="outline-button" disabled={update.isPending} onClick={() => update.mutate({ id: task.id, status: "done" })} data-testid="task-complete-button"><Check size={14} /> TAMAMLA</button>}
              {(task.status === "todo" || task.status === "in_progress") && <button className="outline-button ops-danger" disabled={update.isPending} onClick={() => update.mutate({ id: task.id, status: "cancelled" })} data-testid="task-cancel-button"><X size={14} /> İPTAL</button>}
              {(task.status === "done" || task.status === "cancelled") && <button className="outline-button" disabled={update.isPending} onClick={() => update.mutate({ id: task.id, status: "todo" })} data-testid="task-reopen-button">YENİDEN AÇ</button>}
            </div>
          </div>
        ))}
      </div>

      {admin && (
        <div className="hud-card mt-6 p-4" data-testid="system-tasks">
          <div className="mb-3 flex flex-wrap items-center gap-2">
            <Tag tone="amber" testId="system-tasks-tag">SİSTEM</Tag>
            <span className="text-[11px] text-slate-500">Otomasyonların oluşturduğu, hiçbir kullanıcıya ait olmayan görevler - yalnızca yönetici görür, salt okunur.</span>
          </div>
          {systemTasks.isLoading ? <div className="ops-skeleton" /> : (systemTasks.data ?? []).length === 0 ? (
            <p className="text-[12px] text-slate-500" data-testid="system-tasks-empty">Sistem görevi yok.</p>
          ) : (
            (systemTasks.data ?? []).map((task) => (
              <div className="ops-row" key={task.id} data-testid={`system-task-${task.id}`}>
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="ops-row-title">{task.title}</span>
                    <Tag tone={STATUS_TONE[task.status]}>{TASK_STATUS_LABEL[task.status]}</Tag>
                  </div>
                  <div className="ops-row-meta mono">OLUŞTURULDU {formatDateTime(task.created_at)}</div>
                </div>
              </div>
            ))
          )}
        </div>
      )}
    </div>
  );
}
