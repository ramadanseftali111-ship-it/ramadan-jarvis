import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { ScrollText } from "lucide-react";
import { apiGet } from "@/lib/api";
import { formatDateTime, opsKeys } from "@/lib/ops";
import type { AuditEvent } from "@/lib/ops";
import { OpsEmpty, OpsError, OpsHead, Tag } from "@/components/ops/shared";
import type { Tone } from "@/components/ops/shared";

const ENTITY_FILTERS: { value: string; label: string }[] = [
  { value: "all", label: "TÜMÜ" },
  { value: "task", label: "GÖREV" },
  { value: "agent", label: "AJAN" },
  { value: "action", label: "EYLEM" },
  { value: "plugin", label: "EKLENTİ" },
];
const ENTITY_TONE: Record<string, Tone> = { task: "cyan", agent: "blue", action: "amber", plugin: "green" };

export default function AuditPanel() {
  const [entity, setEntity] = useState("all");
  const audit = useQuery({
    queryKey: opsKeys.audit(entity),
    queryFn: () => apiGet<AuditEvent[]>(entity === "all" ? "/audit?limit=200" : `/audit?limit=200&entity_type=${entity}`),
  });
  const list = audit.isError ? [] : audit.data ?? [];

  return (
    <div className="report-page" data-testid="audit-page">
      <OpsHead eyebrow="OPERASYON / DENETİM KAYDI · CANLI VERİ" title="Değiştirilemez iz" description="Sistemdeki her değişiklik zaman damgası, aktör ve özetle eklenir. Bu kayıtları düzenleyen veya silen bir API yoktur." aside={<Tag tone="cyan" testId="audit-count-tag"><ScrollText size={12} /> {list.length} KAYIT</Tag>} />
      <div className="filter-tabs w-fit" role="group" aria-label="Denetim filtresi">
        {ENTITY_FILTERS.map((f) => <button key={f.value} className={entity === f.value ? "filter-active" : ""} onClick={() => setEntity(f.value)} data-testid={`audit-filter-${f.value}-button`}>{f.label}</button>)}
      </div>
      <OpsError show={audit.isError} testId="audit-error" />
      <div className="ops-timeline mt-5" data-testid="audit-list">
        {audit.isLoading ? <div className="ops-skeleton" /> : list.length === 0 ? <OpsEmpty text="Bu filtre için denetim kaydı yok." testId="audit-empty-state" /> : list.map((ev) => (
          <div className="ops-timeline-item" key={ev.id} data-testid={`audit-event-${ev.id}`}>
            <span className="ops-timeline-dot" />
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-2">
                <span className="mono text-[11px] text-slate-500">{formatDateTime(ev.timestamp)}</span>
                <Tag tone={ENTITY_TONE[ev.entity_type] ?? "slate"}>{ev.entity_type.toUpperCase()}</Tag>
                <span className="mono text-[11px] text-cyan-200" data-testid="audit-event-name">{ev.event}</span>
              </div>
              <p className="ops-row-text !text-slate-200" data-testid="audit-event-summary">{ev.summary}</p>
              <div className="ops-row-meta mono">AKTÖR {ev.actor} · {ev.entity_id.slice(0, 8)}</div>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
