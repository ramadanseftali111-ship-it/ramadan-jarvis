import { useState } from "react";
import { motion } from "motion/react";
import { KeyRound, LockKeyhole, LogIn, ShieldPlus } from "lucide-react";
import { useQueryClient } from "@tanstack/react-query";
import { authKey, useFirstRunSetup, useLogin, useSetupStatus } from "@/lib/auth";
import type { PasswordChange } from "@/lib/auth";
import { apiPost } from "@/lib/api";
import { errorMessage } from "@/lib/ops";

const USERNAME_RE = /^[a-z0-9_.-]{3,32}$/;

/** Desktop first run: create the first admin of this PC (closed for good once an admin exists). */
function SetupForm({ onSuccess }: { onSuccess: (name: string) => void }) {
  const [username, setUsername] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const setup = useFirstRunSetup();
  const name = username.trim().toLowerCase();
  const problem = !name ? "" : !USERNAME_RE.test(name) ? "Kullanıcı adı 3–32 karakter: küçük harf, rakam, . _ -"
    : password && password.length < 12 ? "Şifre en az 12 karakter olmalı"
    : confirm && confirm !== password ? "Şifreler aynı değil" : "";
  const ready = USERNAME_RE.test(name) && password.length >= 12 && confirm === password && !setup.isPending;
  const submit = () => setup.mutate({ username: name, display_name: displayName.trim(), password }, { onSuccess: (s) => { setPassword(""); setConfirm(""); onSuccess(s.user.display_name); } });
  return (
    <>
      <header className="hp-head">
        <div><div className="hp-eyebrow">MASAÜSTÜ · İLK KURULUM</div><h3 className="hp-title">Yönetici hesabı oluştur</h3></div>
        <ShieldPlus size={16} className="text-cyan-300" />
      </header>
      <form className="hp-body flex flex-col gap-2.5" data-testid="setup-form" onSubmit={(e) => { e.preventDefault(); if (ready) submit(); }}>
        <input className="hp-input" placeholder="Kullanıcı adı" autoComplete="username" value={username} onChange={(e) => setUsername(e.target.value)} data-testid="setup-username-input" />
        <input className="hp-input" placeholder="Görünen ad (isteğe bağlı)" value={displayName} onChange={(e) => setDisplayName(e.target.value)} data-testid="setup-display-name-input" />
        <input className="hp-input" type="password" placeholder="Şifre (en az 12 karakter)" autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} data-testid="setup-password-input" />
        <input className="hp-input" type="password" placeholder="Şifre (tekrar)" autoComplete="new-password" value={confirm} onChange={(e) => setConfirm(e.target.value)} data-testid="setup-password-confirm-input" />
        {problem && <div className="hp-meta text-amber-300" data-testid="setup-problem">{problem}</div>}
        {setup.isError && <div className="hp-offline" data-testid="setup-error">{errorMessage(setup.error)}</div>}
        <button className="hp-btn hp-btn-primary !h-9" disabled={!ready} data-testid="setup-submit-button">
          <ShieldPlus size={14} /> {setup.isPending ? "Oluşturuluyor…" : "Hesabı oluştur ve giriş yap"}
        </button>
        <div className="hp-foot">Bu bilgisayardaki JARVIS için ilk yönetici. Veriler bu bilgisayarda saklanır; bu ekran bir daha açılmaz.</div>
      </form>
    </>
  );
}

function LoginForm({ onSuccess }: { onSuccess: (name: string) => void }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const login = useLogin();
  const submit = () => login.mutate({ username: username.trim(), password }, { onSuccess: (s) => { setPassword(""); onSuccess(s.user.display_name); } });
  return (
    <>
      <header className="hp-head">
        <div><div className="hp-eyebrow">GÜVENLİ ERİŞİM</div><h3 className="hp-title">Kimlik doğrulama</h3></div>
        <LockKeyhole size={16} className="text-cyan-300" />
      </header>
      <form className="hp-body flex flex-col gap-3" onSubmit={(e) => { e.preventDefault(); if (username.trim() && password) submit(); }}>
        <label className="flex flex-col gap-1"><span className="hp-meta">Kullanıcı adı</span>
          <input className="hp-input" autoComplete="username" value={username} onChange={(e) => setUsername(e.target.value)} data-testid="login-username-input" />
        </label>
        <label className="flex flex-col gap-1"><span className="hp-meta">Şifre</span>
          <input className="hp-input" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} data-testid="login-password-input" />
        </label>
        {login.isError && <div className="hp-offline" data-testid="login-error">{errorMessage(login.error)}</div>}
        <button className="hp-btn hp-btn-primary !h-9" disabled={!username.trim() || !password || login.isPending} data-testid="login-submit-button">
          <LogIn size={14} /> {login.isPending ? "Doğrulanıyor…" : "Giriş yap"}
        </button>
        <div className="hp-foot">Oturum 30 dk hareketsizlikte, en geç 8 saatte kapanır. 5 hatalı denemede giriş 15 dk kilitlenir.</div>
      </form>
    </>
  );
}

/** Weak legacy password: the app stays locked until a policy-compliant password (≥12) is set. */
function ForcedPasswordForm() {
  const qc = useQueryClient();
  const [pw, setPw] = useState({ current: "", next: "", confirm: "" });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const problem = pw.next && pw.next.length < 12 ? "Yeni şifre en az 12 karakter olmalı"
    : pw.next && pw.next === pw.current ? "Yeni şifre mevcut şifreyle aynı olamaz"
    : pw.confirm && pw.confirm !== pw.next ? "Şifreler aynı değil" : "";
  const ready = !!pw.current && pw.next.length >= 12 && pw.next !== pw.current && pw.confirm === pw.next && !busy;
  const submit = async () => {
    setBusy(true); setError("");
    try {
      const body: PasswordChange = { current_password: pw.current, new_password: pw.next };
      await apiPost<void>("/auth/password", body);
      setPw({ current: "", next: "", confirm: "" });
      await qc.invalidateQueries({ queryKey: authKey });
    } catch (e) { setError(errorMessage(e)); } finally { setBusy(false); }
  };
  return (
    <>
      <header className="hp-head">
        <div><div className="hp-eyebrow">GÜVENLİK · ŞİFRE POLİTİKASI</div><h3 className="hp-title">Yeni şifre belirleyin</h3></div>
        <KeyRound size={16} className="text-cyan-300" />
      </header>
      <form className="hp-body flex flex-col gap-2.5" data-testid="force-password-form" onSubmit={(e) => { e.preventDefault(); if (ready) void submit(); }}>
        <div className="hp-meta text-amber-300" data-testid="force-password-reason">Mevcut şifreniz 12 karakterden kısa. Devam etmeden önce daha güçlü bir şifre belirlemeniz gerekiyor.</div>
        <input className="hp-input" type="password" placeholder="Mevcut şifre" autoComplete="current-password" value={pw.current} onChange={(e) => setPw({ ...pw, current: e.target.value })} data-testid="force-password-current-input" />
        <input className="hp-input" type="password" placeholder="Yeni şifre (en az 12 karakter)" autoComplete="new-password" value={pw.next} onChange={(e) => setPw({ ...pw, next: e.target.value })} data-testid="force-password-new-input" />
        <input className="hp-input" type="password" placeholder="Yeni şifre (tekrar)" autoComplete="new-password" value={pw.confirm} onChange={(e) => setPw({ ...pw, confirm: e.target.value })} data-testid="force-password-confirm-input" />
        {problem && <div className="hp-meta text-amber-300" data-testid="force-password-problem">{problem}</div>}
        {error && <div className="hp-offline" data-testid="force-password-error">{error}</div>}
        <button className="hp-btn hp-btn-primary !h-9" disabled={!ready} data-testid="force-password-submit-button">
          <KeyRound size={14} /> {busy ? "Kaydediliyor…" : "Şifreyi değiştir ve devam et"}
        </button>
        <div className="hp-foot">Şifre değişince diğer cihazlardaki oturumlar kapanır. Şifreniz yalnızca güvenli özet (Argon2id) olarak saklanır.</div>
      </form>
    </>
  );
}

/** Holographic sign-in panel shown beside the robot while signed out (first-run setup on a fresh desktop install). */
export default function LoginPanel({ onSuccess, mustChange = false }: { onSuccess: (name: string) => void; mustChange?: boolean }) {
  const setupStatus = useSetupStatus(true);
  const needsSetup = setupStatus.data?.needs_setup === true;
  return (
    <motion.section
      className="holo-panel slot-L1 login-panel"
      data-testid={mustChange ? "force-password-panel" : needsSetup ? "setup-panel" : "login-panel"}
      initial={{ opacity: 0, scale: 0.92, filter: "blur(10px)" }}
      animate={{ opacity: 1, scale: 1, filter: "blur(0px)" }}
      transition={{ duration: 0.7, ease: [0.22, 1, 0.36, 1] }}
    >
      <span className="hp-corner hp-corner-tl" /><span className="hp-corner hp-corner-br" /><span className="hp-sweep" />
      {mustChange ? <ForcedPasswordForm /> : needsSetup ? <SetupForm onSuccess={onSuccess} /> : <LoginForm onSuccess={onSuccess} />}
    </motion.section>
  );
}
