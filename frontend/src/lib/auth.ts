// Hand-written mirrors of backend/models/auth.py.
import { useQuery, useQueryClient, useMutation } from "@tanstack/react-query";
import type { QueryClient } from "@tanstack/react-query";
import { ApiError, apiGet, apiPost, UNAUTHORIZED_EVENT } from "@/lib/api";

export type Role = "admin" | "operator";
export interface UserPublic { id: string; username: string; display_name: string; role: Role; disabled: boolean; created_at: string; must_change_password: boolean }
export interface SessionInfo { user: UserPublic; expires_at: string; idle_timeout_minutes: number }
export interface LoginRequest { username: string; password: string }
export interface EnrollmentCreate { label: string }
export interface EnrollmentCode { id: string; label: string; code: string; expires_at: string }
export interface AgentTokenRotated { agent_id: string; agent_token: string }

// mirrors backend/models/auth.py SetupStatus / SetupRequest and backend/models/meta.py AppMeta
export type AppMode = "cloud" | "desktop";
export interface SetupStatus { needs_setup: boolean; mode: AppMode }
export interface SetupRequest { username: string; display_name: string; password: string }
export interface AppMeta { app: string; version: string; api_version: number; mode: AppMode; instance_id: string; platform: string; server_time: string }

export const authKey = ["auth", "me"] as const;
export const setupKey = ["auth", "setup"] as const;

/** Desktop first run: no admin exists on this PC yet. Always false in the cloud deployment. */
export function useSetupStatus(enabled: boolean) {
  return useQuery({ queryKey: setupKey, queryFn: () => apiGet<SetupStatus>("/auth/setup"), enabled, retry: false, staleTime: 30_000 });
}

export function useFirstRunSetup() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: SetupRequest) => apiPost<SessionInfo>("/auth/setup", body),
    onSuccess: (session) => { qc.clear(); qc.setQueryData(authKey, session); qc.setQueryData(setupKey, { needs_setup: false, mode: "desktop" }); },
  });
}

/** Current session; `null` means signed out (401). Re-checked every minute so expiry is noticed. */
export function useSession() {
  return useQuery({
    queryKey: authKey,
    queryFn: async () => {
      try {
        return await apiGet<SessionInfo>("/auth/me");
      } catch (error) {
        if (error instanceof ApiError && error.status === 401) return null;
        throw error;
      }
    },
    refetchInterval: 60_000,
    retry: false,
  });
}

export function useLogin() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: LoginRequest) => apiPost<SessionInfo>("/auth/login", body),
    onSuccess: (session) => { qc.clear(); qc.setQueryData(authKey, session); },
  });
}

export function useLogout() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => apiPost<void>("/auth/logout"),
    // sign out locally first so polling queries stop before the session is revoked server-side
    onMutate: async () => { qc.setQueryData(authKey, null); await qc.cancelQueries(); },
    onSettled: () => { qc.clear(); qc.setQueryData(authKey, null); },
  });
}

export const isAdmin = (session: SessionInfo | null | undefined) => session?.user.role === "admin";
/** Signed in AND allowed to use the app (a weak legacy password must be replaced first). */
export const isActiveSession = (session: SessionInfo | null | undefined) => !!session && !session.user.must_change_password;

/**
 * Any API 401 means the session is gone (expired/revoked): flip the existing session query to
 * signed-out so protected routes redirect to the sign-in page. Only acts when a session was
 * considered active, so the signed-out /auth/me poll cannot loop. Non-401 errors are ignored.
 */
export function installUnauthorizedHandler(queryClient: QueryClient): () => void {
  const handler = () => {
    if (queryClient.getQueryData<SessionInfo | null>(authKey)) queryClient.setQueryData(authKey, null);
  };
  window.addEventListener(UNAUTHORIZED_EVENT, handler);
  return () => window.removeEventListener(UNAUTHORIZED_EVENT, handler);
}

// ---- user management + security feed (mirrors backend/models/auth.py and routers/security.py) ----
export interface UserCreate { username: string; display_name: string; password: string; role: Role }
export interface UserDisabledUpdate { disabled: boolean }
export interface PasswordChange { current_password: string; new_password: string }

export interface SecurityCounts {
  failed_logins: number;
  lockouts: number;
  denied: number;
  csrf_rejected: number;
  origin_rejected: number;
  agent_rejected: number;
  active_sessions: number;
}
export interface SecurityFeed {
  server_time: string;
  counts_24h: SecurityCounts;
  events: import("@/lib/ops").AuditEvent[];
  threat_events: string[];
}

export const securityKey = ["ops", "security"] as const;
export const usersKey = ["ops", "users"] as const;

export const SECURITY_EVENT_LABEL: Record<string, string> = {
  "auth.login_failed": "HATALI GİRİŞ",
  "auth.login_locked": "GİRİŞ KİLİTLENDİ",
  "auth.login_succeeded": "GİRİŞ",
  "auth.logout": "ÇIKIŞ",
  "auth.password_changed": "ŞİFRE DEĞİŞTİ",
  "auth.password_change_failed": "ŞİFRE REDDİ",
  "authz.denied": "YETKİSİZ İŞLEM",
  "security.csrf_rejected": "CSRF REDDİ",
  "security.origin_rejected": "YABANCI KAYNAK",
  "security.agent_enrollment_rejected": "AJAN KAYDI REDDİ",
  "security.agent_auth_failed": "AJAN KİMLİK HATASI",
  "user.created": "KULLANICI EKLENDİ",
  "user.disabled": "KULLANICI KAPATILDI",
  "user.enabled": "KULLANICI AÇILDI",
  "agent.revoked": "AJAN İPTAL",
  "agent.token_rotated": "AJAN ANAHTARI YENİLENDİ",
  "agent.enrollment_created": "KAYIT KODU",
};
