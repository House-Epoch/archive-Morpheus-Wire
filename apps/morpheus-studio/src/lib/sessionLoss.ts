// Session-loss policy for the Studio shell.
//
// These helpers decide, from plain values, whether the shell should show an
// explicit "You were signed out" state instead of the default page, and
// which sign-out scope the Studio uses. They are pure so the policy is
// testable without mounting the app.

export type AuthChangeEvent = 'SIGNED_IN' | 'SIGNED_OUT' | 'USER_UPDATED' | 'USER_DELETED' | 'PASSWORD_RECOVERY' | 'TOKEN_REFRESHED' | 'INITIAL_SESSION' | string;

export type SessionLossReason = 'signed_out_elsewhere' | 'refresh_failed';

/**
 * Raised by the API clients when a 401 could not be cured by a token refresh.
 * Before 2026-09-04 the client kept polling with the dead token (audit F-5);
 * now the shell ends the session once and shows the signed-out state.
 */
export const SESSION_LOST_EVENT = 'morpheus:session-lost';

export function notifySessionLost(reason: SessionLossReason): void {
  if (typeof window === 'undefined') return;
  if ((window as any).electronAPI) return;
  window.dispatchEvent(new CustomEvent<{ reason: SessionLossReason }>(SESSION_LOST_EVENT, { detail: { reason } }));
}

/** Subscribe to session-loss notices; returns the unsubscribe function. */
export function onSessionLost(handler: (reason: SessionLossReason) => void): () => void {
  if (typeof window === 'undefined') return () => undefined;
  const listener = (event: Event) => {
    const detail = (event as CustomEvent<{ reason?: SessionLossReason }>).detail;
    handler(detail?.reason ?? 'refresh_failed');
  };
  window.addEventListener(SESSION_LOST_EVENT, listener);
  return () => window.removeEventListener(SESSION_LOST_EVENT, listener);
}

export interface SessionLossInput {
  /** The auth event Supabase just emitted. */
  event: AuthChangeEvent;
  /** Whether this tab held a session before the event. */
  hadSession: boolean;
  /** Whether this tab itself initiated the sign-out (user clicked Sign out). */
  localSignOutInProgress: boolean;
  /** The surface the user was on when the event arrived. */
  surface: string;
}

/**
 * A SIGNED_OUT event that this tab did not ask for, while it was inside the
 * product (studio, profile, admin console, news), is a session loss the user
 * must be told about. A sign-out the user triggered here, or one that lands
 * while they were already on the landing page, is not.
 */
export function classifySessionLoss(input: SessionLossInput): SessionLossReason | null {
  if (input.event !== 'SIGNED_OUT') return null;
  if (!input.hadSession) return null;
  if (input.localSignOutInProgress) return null;
  if (input.surface === 'landing') return null;
  return 'signed_out_elsewhere';
}

/**
 * The scope Studio sign-out uses. `local`
 * ends only this browser's session.
 */
export const STUDIO_SIGN_OUT_SCOPE = 'local' as const;

export interface SignOutCapableClient {
  auth: { signOut(options?: { scope?: 'global' | 'local' | 'others' }): Promise<unknown> };
}

/** Sign out this browser only. Never throws; sign-out must not block the UI. */
export async function signOutThisBrowser(client: SignOutCapableClient | null | undefined): Promise<void> {
  if (!client) return;
  try {
    await client.auth.signOut({ scope: STUDIO_SIGN_OUT_SCOPE });
  } catch {
    // The local session is cleared even when the network call fails.
  }
}

/** Copy for the signed-out state. Kept here so the test pins the wording. */
export const SESSION_LOST_COPY = {
  kicker: 'Morpheus',
  title: 'You were signed out',
  message:
    'Your session ended — it was signed out from another device or tab, or expired. Sign in again and you will return to where you were.',
  action: 'Sign in',
} as const;
