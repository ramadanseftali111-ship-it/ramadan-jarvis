import { useQuery, useQueryClient } from "@tanstack/react-query";
import { apiGet, apiPost } from "@/lib/api";
import { formatDateTime } from "@/lib/ops";
import { isAdmin, useSession } from "@/lib/auth";
import type { AssistantResult, CheckStatus, DiagnosticReport, PendingAction } from "@/lib/assistant";
import { STATUS_LABEL, assistantKeys } from "@/lib/assistant";
import { useSettingsMutation } from "@/lib/settings";
import type { ChipState } from "@/settings/ui";
import { Card, Chip, Empty, Notice, SectionHead, Stat } from "@/settings/ui";

const CHIP: Record<CheckStatus, ChipState> = { ok: "ok", failing: "error", connection_error: "error", not_configured: "warn", not_implemented: "off", untestable: "info" };
const ORDER: CheckStatus[] = ["failing", "connection_error", "not_configured", "untestable", "ok", "not_implemented"];

export default function DiagnosticsSection({ onJump }: { onJump: (id: string) => void }) {
  const qc = useQueryClient();
  const admin = isAdmin(useSession().data); // running and reading system audits is admin-only (server enforces)
  const latest = useQuery({ queryKey: assistantKeys.latest, queryFn: () => apiGet<DiagnosticReport | null>("/assistant/diagnostics/latest"), retry: false, enabled: admin });
  const pending = useQuery({ queryKey: assistantKeys.pending, queryFn: () => apiGet<PendingAction[]>("/assistant/pending"), retry: false });
  const run = useSettingsMutation(() => apiPost<DiagnosticReport>("/assistant/diagnostics"), "Sistem denetimi tamamlandı", (r) => qc.setQueryData(assistantKeys.latest, r));
  const confirm = useSettingsMutation((id: string) => apiPost<AssistantResult>(`/assistant/pending/${id}/confirm`), undefined);
  const cancel = useSettingsMutation((id: string) => apiPost<AssistantResult>(`/assistant/pending/${id}/cancel`), "İptal edildi");
  const r = latest.isError ? undefined : latest.data ?? undefined;
  const results = r ? [...r.results].sort((a, b) => ORDER.indexOf(a.status) - ORDER.indexOf(b.status)) : [];
  const list = pending.isError ? [] : pending.data ?? [];
  return (
    <>
      <SectionHead code="R" title="Sistem Denetimi" desc="JARVIS kendi sistemini gerçek isteklerle test eder, güvenli sorunları kendisi onarır, diğerleri için onayınızı ister." />
      <Notice testId="diagnostics-how-notice">Ana ekranda “Sistemde çalışmayan bir şey var mı?” diye sorduğunuzda da aynı denetim çalışır. Ayarları doğal dille de değiştirebilirsiniz: “sesimi kadın sesi yap”, “konuşma hızını 1.2x yap”. Kişisel ayarlar hemen uygulanır; sistem ayarları ve silme işlemleri onay ister.</Notice>
      {!admin && <Notice tone="warn" testId="diagnostics-admin-only">Sistem denetimini yalnızca yönetici başlatabilir ve raporlarını görebilir. Kendi onay bekleyen işlemleriniz aşağıda listelenir.</Notice>}
      {admin && <div className="sc-actions" style={{ justifyContent: "flex-start" }}>
        <button className="sc-btn sc-btn-primary" disabled={run.isPending} onClick={() => run.mutate(undefined)} data-testid="diagnostics-run-button">{run.isPending ? "Denetleniyor… (birkaç saniye)" : "Denetimi şimdi çalıştır"}</button>
      </div>}
      {list.length > 0 && (
        <Card title="Onayınızı bekleyen işlemler" wide testId="diagnostics-pending-card">
          {list.map((p) => (
            <div key={p.id} className="sc-list-item" data-testid={`pending-${p.id}`}>
              <div className="sc-list-main"><strong>{p.summary} <em>{p.level === "critical" ? "KRİTİK" : "SİSTEM"} · {p.source === "diagnostics" ? "ONARIM ÖNERİSİ" : "KOMUT"}</em></strong>
                <span className="mono sc-dim">{formatDateTime(p.created_at)} · son onay {formatDateTime(p.expires_at)}</span></div>
              <div className="sc-list-side sc-inline">
                <button className="sc-btn sc-btn-ghost" onClick={() => cancel.mutate(p.id)} data-testid={`pending-cancel-${p.id}`}>İptal</button>
                <button className={`sc-btn ${p.level === "critical" ? "sc-btn-danger" : "sc-btn-primary"}`} disabled={confirm.isPending} onClick={() => confirm.mutate(p.id)} data-testid={`pending-confirm-${p.id}`}>Onayla</button>
              </div>
            </div>
          ))}
          {confirm.data && <div className={`sc-result ${confirm.data.applied.every((a) => a.ok && a.verified) ? "is-ok" : "is-error"}`} data-testid="pending-result">{confirm.data.reply}</div>}
        </Card>
      )}
      {!r && !latest.isPending && <Empty testId="diagnostics-empty">Henüz denetim çalıştırılmadı.</Empty>}
      {r && (
        <>
          <div className="sc-stats">
            {(["ok", "failing", "connection_error", "not_configured", "untestable", "not_implemented"] as CheckStatus[]).map((s) => (
              <Stat key={s} label={STATUS_LABEL[s]} value={r.counts[s] ?? 0} tone={CHIP[s]} testId={`diagnostics-count-${s}`} />
            ))}
          </div>
          <Card title={`Son denetim · ${formatDateTime(r.created_at)} · ${r.duration_ms} ms · ${r.repairs} onarım`} wide testId="diagnostics-report-card">
            <p className="sc-dim" data-testid="diagnostics-summary">{r.summary}</p>
            {results.map((c) => (
              <div key={c.id} className="sc-list-item" data-testid={`check-${c.id}`}>
                <div className="sc-list-main">
                  <strong>{c.name} <em>{c.area}</em></strong>
                  {c.detail && <span className="mono">{c.detail}</span>}
                  {c.cause && <span className="sc-dim">Neden: {c.cause}</span>}
                  {c.fix && <span className="sc-dim">Çözüm: {c.fix}</span>}
                  {c.repaired && <span className="sc-chip sc-chip-ok" data-testid={`check-repaired-${c.id}`}><i />ONARILDI · {c.repair_note}</span>}
                </div>
                <div className="sc-list-side">
                  <Chip state={CHIP[c.status]} testId={`check-status-${c.id}`}>{STATUS_LABEL[c.status]}</Chip>
                  {c.section && <button className="sc-btn sc-btn-ghost" onClick={() => onJump(c.section)} data-testid={`check-go-${c.id}`}>Bölüme git</button>}
                </div>
              </div>
            ))}
          </Card>
        </>
      )}
    </>
  );
}
