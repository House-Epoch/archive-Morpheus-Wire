// Who is using this tab, for error reports only.
//
// Client error reports used to carry no user id and no build, so a report
// in the admin console could not be tied to the session that produced it
// or to the bundle that was running (2026-09-04 Production Audit, O-4 /
// WP-12 Part J). `App.tsx` sets the id whenever the session changes; the
// reporters read it at send time.

let currentUserId: string | null = null;

export function setClientUserId(userId: string | null | undefined): void {
  currentUserId = userId && userId.trim() ? userId.trim() : null;
}

export function getClientUserId(): string | null {
  return currentUserId;
}

/** The build the bundle was compiled from (Vite `define`), or null in tests. */
export function getClientBuild(): string | null {
  try {
    return typeof __APP_COMMIT__ === 'string' && __APP_COMMIT__ ? __APP_COMMIT__ : null;
  } catch {
    return null;
  }
}
