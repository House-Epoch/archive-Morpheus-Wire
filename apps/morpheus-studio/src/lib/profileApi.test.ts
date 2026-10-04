import { afterEach, expect, it, vi } from 'vitest';
import { configureProfileApi, updateProfile } from './profileApi';

afterEach(() => { vi.unstubAllGlobals(); configureProfileApi(() => null); });

it.each([{}, { profile: null }, { profile: {} }, { profile: { user_id: 'owner-a' } }])(
  'rejects HTTP 200 without a valid saved profile instead of broadcasting success', async (body) => {
    configureProfileApi(() => 'owner-token');
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify(body), {
      status: 200, headers: { 'Content-Type': 'application/json' },
    })));
    const events = vi.fn();
    window.addEventListener('morpheus:profile-updated', events);
    try {
      await expect(updateProfile({ display_name: 'After' })).rejects.toThrow('Could not confirm your saved profile');
      expect(events).not.toHaveBeenCalled();
    } finally {
      window.removeEventListener('morpheus:profile-updated', events);
    }
  },
);
