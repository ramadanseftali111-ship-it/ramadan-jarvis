import type { ReactNode } from "react";
import { CircleAlert, Inbox } from "lucide-react";

export type Tone = "cyan" | "green" | "amber" | "blue" | "rose" | "slate";

export function Tag({ tone = "cyan", children, testId }: { tone?: Tone; children: ReactNode; testId?: string }) {
  return <span className={`ops-tag tag-${tone}`} data-testid={testId}>{children}</span>;
}

export function OpsHead({ eyebrow, title, description, aside }: { eyebrow: string; title: string; description: string; aside?: ReactNode }) {
  return (
    <div className="report-page-head">
      <div>
        <div className="eyebrow flex items-center gap-2"><span className="live-dot live-dot-small" /> {eyebrow}</div>
        <h2>{title}</h2>
        <p>{description}</p>
      </div>
      {aside}
    </div>
  );
}

export function OpsField({ label, htmlFor, children, className = "" }: { label: string; htmlFor: string; children: ReactNode; className?: string }) {
  return (
    <label className={`ops-field ${className}`} htmlFor={htmlFor}>
      <span className="eyebrow">{label}</span>
      {children}
    </label>
  );
}

export function OpsEmpty({ text, testId }: { text: string; testId: string }) {
  return <div className="empty-state" data-testid={testId}><Inbox size={20} /><span>{text}</span></div>;
}

// Shown only for the data region: the page shell must still render when the backend is unreachable.
export function OpsError({ show, testId }: { show: boolean; testId: string }) {
  if (!show) return null;
  return <div className="soft-warning" data-testid={testId}><CircleAlert size={15} /> Canlı veriye ulaşılamadı · sunucu bağlantısı bekleniyor</div>;
}
