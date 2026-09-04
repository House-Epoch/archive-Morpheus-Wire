import { describe, expect, it, vi } from 'vitest';

import {
  classifySessionLoss,
  SESSION_LOST_COPY,
  STUDIO_SIGN_OUT_SCOPE,
  signOutThisBrowser,
} from './sessionLoss';

describe('classifySessionLoss', () => {
  const base = { event: 'SIGNED_OUT' as const, hadSession: true, localSignOutInProgress: false };

  it('flags a SIGNED_OUT that this tab did not ask for while inside the product', () => {
    expect(classifySessionLoss({ ...base, surface: 'studio' })).toBe('signed_out_elsewhere');
    expect(classifySessionLoss({ ...base, surface: 'profile' })).toBe('signed_out_elsewhere');
    expect(classifySessionLoss({ ...base, surface: 'admin_console' })).toBe('signed_out_elsewhere');
  });

  it('is silent when the user signed out from this tab', () => {
    expect(classifySessionLoss({ ...base, surface: 'studio', localSignOutInProgress: true })).toBeNull();
  });

  it('is silent on the landing page and when there was no session to lose', () => {
    expect(classifySessionLoss({ ...base, surface: 'landing' })).toBeNull();
    expect(classifySessionLoss({ ...base, surface: 'studio', hadSession: false })).toBeNull();
  });

  it('ignores every other auth event', () => {
    for (const event of ['SIGNED_IN', 'TOKEN_REFRESHED', 'USER_UPDATED', 'INITIAL_SESSION'] as const) {
      expect(classifySessionLoss({ ...base, event, surface: 'studio' })).toBeNull();
    }
  });
});

describe('signOutThisBrowser', () => {
  it('signs out with the local scope, never the global default', async () => {
    const signOut = vi.fn().mockResolvedValue({ error: null });
    await signOutThisBrowser({ auth: { signOut } });
    expect(STUDIO_SIGN_OUT_SCOPE).toBe('local');
    expect(signOut).toHaveBeenCalledWith({ scope: 'local' });
  });

  it('never throws when the client rejects or is missing', async () => {
    const signOut = vi.fn().mockRejectedValue(new Error('network down'));
    await expect(signOutThisBrowser({ auth: { signOut } })).resolves.toBeUndefined();
    await expect(signOutThisBrowser(null)).resolves.toBeUndefined();
  });
});

describe('SESSION_LOST_COPY', () => {
  it('names the condition and offers sign-in, not a marketing page', () => {
    expect(SESSION_LOST_COPY.title).toBe('You were signed out');
    expect(SESSION_LOST_COPY.action).toBe('Sign in');
    expect(SESSION_LOST_COPY.message).toMatch(/another device or tab/);
  });
});

describe('session-lost notices', () => {
  it('delivers the reason to subscribers and stops after unsubscribe', async () => {
    const mod = await import('./sessionLoss');
    const hadWindow = typeof window !== 'undefined';
    if (!hadWindow) vi.stubGlobal('window', new EventTarget());
    try {
      const seen: string[] = [];
      const off = mod.onSessionLost((reason) => seen.push(reason));
      mod.notifySessionLost('refresh_failed');
      off();
      mod.notifySessionLost('signed_out_elsewhere');
      expect(seen).toEqual(['refresh_failed']);
    } finally {
      if (!hadWindow) vi.unstubAllGlobals();
    }
  });
});
