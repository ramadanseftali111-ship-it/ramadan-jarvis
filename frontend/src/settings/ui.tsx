// Shared building blocks of the Settings Center (glass cards, rows, toggles, status chips).
import type { ReactNode } from "react";
import { Switch } from "@/components/ui/switch";

export type ChipState = "ok" | "warn" | "off" | "error" | "info";

export function SectionHead({ code, title, desc }: { code: string; title: string; desc: string }) {
  return (
    <header className="sc-section-head">
      <span className="sc-code">{code}</span>
      <div>
        <h1 data-testid="settings-section-title">{title}</h1>
        <p>{desc}</p>
      </div>
    </header>
  );
}

export function Card({ title, aside, children, testId, wide }: { title: string; aside?: ReactNode; children: ReactNode; testId?: string; wide?: boolean }) {
  return (
    <section className={`sc-card${wide ? " sc-card-wide" : ""}`} data-testid={testId}>
      <span className="sc-card-corner" aria-hidden />
      <header className="sc-card-head"><h2>{title}</h2>{aside}</header>
      <div className="sc-card-body">{children}</div>
    </section>
  );
}

export function Row({ label, hint, children, testId }: { label: string; hint?: ReactNode; children: ReactNode; testId?: string }) {
  return (
    <div className="sc-row" data-testid={testId}>
      <div className="sc-row-text"><span>{label}</span>{hint && <small>{hint}</small>}</div>
      <div className="sc-row-control">{children}</div>
    </div>
  );
}

export function Toggle({ checked, onChange, disabled, testId, label }: { checked: boolean; onChange: (v: boolean) => void; disabled?: boolean; testId: string; label: string }) {
  return <Switch className="sc-switch" checked={checked} onCheckedChange={(v) => onChange(!!v)} disabled={disabled} aria-label={label} data-testid={testId} />;
}

export function Chip({ state, children, testId }: { state: ChipState; children: ReactNode; testId?: string }) {
  return <span className={`sc-chip sc-chip-${state}`} data-testid={testId}><i />{children}</span>;
}

export function Notice({ children, tone = "info", testId }: { children: ReactNode; tone?: "info" | "warn"; testId?: string }) {
  return <div className={`sc-notice sc-notice-${tone}`} data-testid={testId}>{children}</div>;
}

export function ReadOnlyNotice({ show }: { show: boolean }) {
  if (!show) return null;
  return <Notice tone="warn" testId="settings-readonly-notice">Bu bölüm sistem genelidir. Değiştirmek için yönetici yetkisi gerekir; değerleri yalnızca görüntüleyebilirsiniz.</Notice>;
}

export function SaveBar({ dirty, pending, onSave, onReset, testId, disabled }: { dirty: boolean; pending: boolean; onSave: () => void; onReset: () => void; testId: string; disabled?: boolean }) {
  return (
    <div className={`sc-savebar${dirty ? " is-dirty" : ""}`}>
      <span>{dirty ? "Kaydedilmemiş değişiklikler var" : "Tüm değişiklikler kaydedildi"}</span>
      <button className="sc-btn sc-btn-ghost" onClick={onReset} disabled={!dirty || pending} data-testid={`${testId}-reset-button`}>Geri al</button>
      <button className="sc-btn sc-btn-primary" onClick={onSave} disabled={!dirty || pending || disabled} data-testid={`${testId}-save-button`}>{pending ? "Kaydediliyor…" : "Kaydet"}</button>
    </div>
  );
}

export function Stat({ label, value, testId, tone }: { label: string; value: ReactNode; testId: string; tone?: ChipState }) {
  return <div className={`sc-stat${tone ? ` sc-stat-${tone}` : ""}`} data-testid={testId}><strong>{value}</strong><span>{label}</span></div>;
}

export function Empty({ children, testId }: { children: ReactNode; testId?: string }) {
  return <p className="sc-empty" data-testid={testId}>{children}</p>;
}
