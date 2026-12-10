// Keyword command parser (no AI in this phase). Turkish, case- and accent-tolerant.
// Dates are resolved against the SERVER's "today" (GET /api/system/status → today), never the browser clock.
import type { TaskPriority, TaskStatus } from "@/lib/ops";
import type { BehaviorName } from "@/avatar/behaviors";

export type PanelKind = "tasks" | "approvals" | "agents" | "plugins" | "audit" | "system" | "security" | "account" | "conversation" | "admin";
export type Zone = "core" | "ops" | "archive";
export type TaskFilter = "all" | "today" | "overdue" | "high";
export interface TaskOptions { priority?: TaskPriority; due?: string | null } // due null = remove the due date

export type CommandResult =
  | { kind: "create-task"; title: string; options: TaskOptions; dateProblem?: string }
  | { kind: "task-status"; query: string; status: TaskStatus }
  | { kind: "update-task"; query: string; options: TaskOptions; dateProblem?: string }
  | { kind: "open"; panel: PanelKind; reply: string; filter?: TaskFilter }
  | { kind: "close-all"; reply: string }
  | { kind: "say"; reply: string; gesture: "open" | "explain-left" | "explain-right" }
  | { kind: "gesture"; behavior: BehaviorName; reply: string }
  | { kind: "unknown"; reply: string };

export const PANEL_LINES: Record<PanelKind, string> = {
  tasks: "Görev panosunu açıyorum.",
  approvals: "Onay bekleyen eylemleri getiriyorum.",
  agents: "Windows ajanlarının durumunu gösteriyorum.",
  plugins: "Eklenti kayıt defterini açıyorum.",
  audit: "Denetim kaydının son olaylarını gösteriyorum.",
  system: "Sistem durumunu özetliyorum.",
  security: "Güvenlik olaylarını canlı izlemeye alıyorum.",
  account: "Hesap ve kullanıcı yönetimini açıyorum.",
  conversation: "Bu oturumdaki konuşmamızı gösteriyorum.",
  admin: "Yönetim merkezini açıyorum.",
};

const FILTER_LINES: Record<TaskFilter, string> = {
  all: PANEL_LINES.tasks,
  today: "Bugün son tarihi olan görevleri gösteriyorum.",
  overdue: "Süresi geçmiş görevleri gösteriyorum.",
  high: "Yüksek öncelikli görevleri gösteriyorum.",
};

const PANEL_WORDS: [PanelKind, RegExp][] = [
  ["conversation", /konuşma geçmiş|mesajlar|sohbet geçmiş|ne konuştuk/],
  ["admin", /yönetim|yönetici paneli|kontrol merkezi/],
  ["security", /güvenlik|saldırı|tehdit|hatalı giriş|engellenen/],
  ["account", /şifre|parola|kullanıcı|hesap/],
  ["approvals", /onay|eylem|izin/],
  ["agents", /ajan|bilgisayar|cihaz|windows|pc\b/],
  ["plugins", /eklenti|yetenek|plugin/],
  ["audit", /denetim|kayıt defteri|log|geçmiş|olay/],
  ["system", /durum|sistem|sağlık/],
  ["tasks", /görev|iş listesi|yapılacak/],
];


// ---------- dates (server-anchored) ----------
const WEEKDAYS: [RegExp, number][] = [
  [/^pazartesi/, 1], [/^salı/, 2], [/^çarşamba/, 3], [/^perşembe/, 4], [/^cumartesi/, 6], [/^cuma/, 5], [/^pazar/, 0],
];

function shift(today: string, days: number): string {
  const d = new Date(`${today}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
}

/** "yarın", "3 gün sonra", "haftaya", "cuma", "15.11", "2026-11-20" → YYYY-MM-DD; null = remove; undefined = not a date. */
export function resolveDue(phrase: string, today: string): string | null | undefined {
  const p = phrase.trim().toLocaleLowerCase("tr-TR").replace(/^(son tarih|tarih|teslim)\s*[:]?\s*/, "");
  if (/^(yok|tarihsiz|kaldır|sil)$/.test(p)) return null;
  if (p === "bugün") return today;
  if (p === "yarın") return shift(today, 1);
  if (/^(öbür gün|ertesi gün)$/.test(p)) return shift(today, 2);
  if (/^(haftaya|gelecek hafta|bir hafta sonra)$/.test(p)) return shift(today, 7);
  const rel = p.match(/^(\d{1,3})\s*(gün|hafta)\s*sonra$/);
  if (rel) return shift(today, Number(rel[1]) * (rel[2] === "hafta" ? 7 : 1));
  for (const [re, dow] of WEEKDAYS) {
    if (re.test(p)) {
      const now = new Date(`${today}T00:00:00Z`).getUTCDay();
      return shift(today, ((dow - now + 7) % 7) || 7);
    }
  }
  const iso = p.match(/^(\d{4})-(\d{2})-(\d{2})$/);
  if (iso) return valid(+iso[1], +iso[2], +iso[3]);
  const tr = p.match(/^(\d{1,2})[./](\d{1,2})(?:[./](\d{4}))?$/);
  if (tr) {
    const year = tr[3] ? +tr[3] : +today.slice(0, 4);
    const date = valid(year, +tr[2], +tr[1]);
    if (date && !tr[3] && date < today) return valid(year + 1, +tr[2], +tr[1]);
    return date;
  }
  return undefined;
}

function valid(y: number, m: number, d: number): string | undefined {
  const date = new Date(Date.UTC(y, m - 1, d));
  if (date.getUTCFullYear() !== y || date.getUTCMonth() !== m - 1 || date.getUTCDate() !== d) return undefined;
  return date.toISOString().slice(0, 10);
}

function priorityOf(word: string): TaskPriority | undefined {
  const w = word.toLocaleLowerCase("tr-TR");
  if (/^(yüksek|acil|önemli|kritik)/.test(w)) return "high";
  if (/^(düşük|önemsiz)/.test(w)) return "low";
  if (/^(orta|normal)/.test(w)) return "medium";
  return undefined;
}

/** Splits "Başlık, yüksek öncelik, yarın" / "Başlık öncelik yüksek son tarih cuma" into title + options. */
function splitOptions(rest: string, today?: string): { title: string; options: TaskOptions; dateProblem?: string } {
  const options: TaskOptions = {};
  let dateProblem: string | undefined;
  let text = ` ${rest.trim()} `;
  const takeDue = (phrase: string) => {
    if (!today) { dateProblem = "Sunucu tarihi henüz alınamadı; son tarihi daha sonra ekleyebilirsin."; return true; }
    const due = resolveDue(phrase, today);
    if (due === undefined) return false;
    options.due = due;
    return true;
  };
  text = text.replace(/\s(?:öncelik(?:i)?\s*[:]?\s*(yüksek|orta|düşük|acil|normal)|(yüksek|orta|düşük|acil|normal)\s+öncelik(?:li)?)(?=[\s,;])/i, (_m, a, b) => {
    options.priority = priorityOf(a ?? b);
    return " ";
  });
  text = text.replace(/\s(?:son tarih(?:i)?|teslim)\s*[:]?\s*([^,;]+?)(?=\s*(?:[,;]|$))/i, (m, phrase) => (takeDue(phrase) ? " " : m));
  const parts = text.split(/\s*[,;]\s*/).map((s) => s.trim()).filter(Boolean);
  let title = parts.shift() ?? "";
  for (const part of parts) {
    const pr = priorityOf(part);
    if (pr && part.split(/\s+/).length <= 2) { options.priority = pr; continue; }
    if (takeDue(part)) continue;
    title = `${title}, ${part}`; // not an option: it belongs to the title
  }
  const tail = title.match(/^(.*\S)\s+(bugün|yarın)$/i); // "faturaları öde yarın"
  if (tail && tail[1].length > 1 && takeDue(tail[2])) title = tail[1];
  return { title: title.trim().slice(0, 200), options, dateProblem };
}

// body-language commands (checked first; "dur" must be the whole command so "durum" still means system status)
const GESTURES: [RegExp, BehaviorName, string][] = [
  [/^(el salla|selam ver|elini salla|merhaba de|selam|merhaba|günaydın|iyi akşamlar)(?:\s|$)/, "wave", "Merhaba! Buradayım, bir görev vermen yeterli."],
  [/^(kollarını aç|kolları aç|kucak aç|hoş geldin de)(?:\s|$)/, "open-arms", "Hoş geldin. Kollarım açık."],
  [/^(omuz silk|omuzlarını silk|bilmiyorum)(?:\s|$)/, "shrug", "Bunu ben de bilmiyorum."],
  [/^(evet|evet de|başını salla|onayla|tamam de)$/, "nod", "Evet."],
  [/^(hayır|hayır de|başını iki yana salla|reddet)$/, "shake", "Hayır."],
  [/^(dur|dur eli|dur de|elini kaldır)$/, "stop", "Dur. Dikkat."],
  [/^(sevin|mutlu ol|neşelen)(?:\s|$)/, "happy", "Harika, buna sevindim!"],
];

export function parseCommand(raw: string, today?: string): CommandResult {
  const trimmed = raw.trim();
  const text = trimmed.toLocaleLowerCase("tr-TR").replace(/[.!?]+$/, "");
  for (const [re, behavior, reply] of GESTURES) if (re.test(text)) return { kind: "gesture", behavior, reply };
  const create = trimmed.match(/^(?:görev ekle|yeni görev|görev oluştur|ekle)\s*[:\-–]?\s*(.+)$/i);
  if (create) {
    const parsed = splitOptions(create[1], today);
    if (parsed.title.length > 1) return { kind: "create-task", ...parsed };
  }
  const update = trimmed.match(/^görev(?:i)? güncelle\s*[:\-–]?\s*(.+)$/i);
  if (update) {
    const parsed = splitOptions(update[1], today);
    return { kind: "update-task", query: parsed.title, options: parsed.options, dateProblem: parsed.dateProblem };
  }
  const prio = trimmed.match(/^(.+?)\s+görevinin\s+önceliğini\s+(\S+)\s+yap$/i);
  if (prio && priorityOf(prio[2])) return { kind: "update-task", query: prio[1], options: { priority: priorityOf(prio[2]) } };
  const due = trimmed.match(/^(.+?)\s+görevinin\s+son\s+tarihini\s+(.+?)\s+(?:yap|olarak ayarla|ayarla)$/i);
  if (due) {
    const parsed = splitOptions(`x, ${due[2]}`, today);
    return { kind: "update-task", query: due[1], options: parsed.options, dateProblem: parsed.dateProblem };
  }
  const STATUS: [RegExp, TaskStatus][] = [[/başlat|başla/, "in_progress"], [/tamamla|bitir|bitti|tamamlandı/, "done"], [/iptal/, "cancelled"], [/yeniden aç|geri al/, "todo"]];
  const statusCmd = trimmed.match(/^(.+?)\s+görevini\s+(.+)$/i) ?? trimmed.match(/^(.+?)\s+görevi\s+(bitti|tamamlandı)$/i);
  if (statusCmd) {
    const hit = STATUS.find(([re]) => re.test(statusCmd[2].toLocaleLowerCase("tr-TR")));
    if (hit) return { kind: "task-status", query: statusCmd[1], status: hit[1] };
  }
  if (/kapat|temizle|gizle/.test(text)) return { kind: "close-all", reply: "Çalışma alanını temizledim." };
  if (/görev/.test(text)) {
    const filter: TaskFilter | undefined = /bugün/.test(text) ? "today" : /gecik|süresi geç|geçmiş/.test(text) ? "overdue" : /yüksek|acil|önemli/.test(text) ? "high" : undefined;
    if (filter) return { kind: "open", panel: "tasks", filter, reply: FILTER_LINES[filter] };
  }
  // operations counters live in the existing System Status panel; the archive/report panel is not built yet (honest reply)
  if (/rapor|fizibilite|mimari|arşiv|yol harita/.test(text)) return { kind: "say", gesture: "explain-right", reply: "Arşiv ve rapor paneli henüz hazır değil; sonraki arayüz geliştirmesinde komutla açılacak." };
  if (/operasyon|sayaç|derinlik/.test(text)) return { kind: "open", panel: "system", reply: "Operasyon sayaçlarını Sistem Durumu panelinde gösteriyorum." };
  if (/kimsin|nesin|kendini tanıt/.test(text)) return { kind: "say", gesture: "explain-right", reply: "Ben RAMADAN J.A.R.V.I.S. Görevleri, onayları, eklentileri ve güvenliği yönetiyorum. Yapay zekâ modeli ve bilgisayar kontrolü henüz bağlı değil." };
  if (/demo|konuş|test/.test(text)) return { kind: "say", gesture: "open", reply: "Bu bir konuşma demosudur. Dudaklarım Türkçe hecelere göre hareket ediyor; ellerim ise anlatımı destekliyor. Gerçek ses bağlandığında aynı altyapı senkron çalışacak." };
  for (const [panel, re] of PANEL_WORDS) if (re.test(text)) return { kind: "open", panel, reply: PANEL_LINES[panel] };
  return { kind: "unknown", reply: "Bu komutu henüz anlayamıyorum. Yapay zekâ modeli bu aşamada bağlı değil; önerilen komutlardan birini deneyebilirsin." };
}
