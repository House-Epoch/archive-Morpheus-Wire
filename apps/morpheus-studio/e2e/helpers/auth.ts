import type { Page, Route } from '@playwright/test';
import type { AuthViewerState } from '../../src/types/auth';

const FIXTURE_TIMESTAMP = '2026-04-12T20:00:00.000Z';
const SUPABASE_URL = 'https://morpheus-e2e.supabase.co';
const SUPABASE_STORAGE_KEY = 'sb-morpheus-e2e-auth-token';
const HOME_SPLASH_SESSION_KEY = 'morpheus-home-splash-seen';

type AuthScenario = {
  email?: string;
  userId?: string;
  accessToken?: string;
  refreshToken?: string;
  viewer?: Partial<AuthViewerState>;
};

function fulfillJson(route: Route, body: unknown, status = 200) {
  return route.fulfill({
    status,
    contentType: 'application/json',
    body: JSON.stringify(body),
  });
}

export async function mockAuthenticatedStudio(page: Page, scenario: AuthScenario = {}): Promise<void> {
  const email = scenario.email ?? 'studio-e2e@morpheus.test';
  const userId = scenario.userId ?? 'e2e-user-001';
  const accessToken = scenario.accessToken ?? 'e2e-access-token';
  const refreshToken = scenario.refreshToken ?? 'e2e-refresh-token';
  const viewer: AuthViewerState = {
    email,
    role: 'member',
    effectiveRole: 'member',
    grantExpiresAt: null,
    trialExpired: false,
    trialExpiredAt: null,
    lockedReason: null,
    allowed: true,
    isAdmin: false,
    isSuperAdmin: false,
    permissions: ['manage_projects'],
    canAccessDirectory: true,
    canAccessBetaNews: false,
    canManageMembers: false,
    canManageProjects: true,
    canReviewRequests: false,
    canGrantTrialAccess: false,
    canWhitelistMemberTiers: false,
    canSeeAdminPanel: false,
    canEditPermissions: false,
    ...scenario.viewer,
  };

  const session = {
    access_token: accessToken,
    token_type: 'bearer',
    expires_in: 60 * 60 * 24 * 365,
    expires_at: 4_102_444_800,
    refresh_token: refreshToken,
    user: {
      id: userId,
      aud: 'authenticated',
      role: 'authenticated',
      email,
      email_confirmed_at: FIXTURE_TIMESTAMP,
      phone: '',
      confirmed_at: FIXTURE_TIMESTAMP,
      last_sign_in_at: FIXTURE_TIMESTAMP,
      app_metadata: {
        provider: 'email',
        providers: ['email'],
      },
      user_metadata: {},
      identities: [],
      created_at: FIXTURE_TIMESTAMP,
      updated_at: FIXTURE_TIMESTAMP,
      is_anonymous: false,
    },
  };

  await page.addInitScript(
    ([storageKey, payload, splashKey]) => {
      window.localStorage.setItem(storageKey, payload);
      window.sessionStorage.setItem(splashKey, '1');
    },
    [SUPABASE_STORAGE_KEY, JSON.stringify(session), HOME_SPLASH_SESSION_KEY],
  );

  await page.route('**/auth/config', async (route) => {
    return fulfillJson(route, {
      authEnabled: true,
      supabaseUrl: SUPABASE_URL,
      supabaseAnonKey: 'e2e-anon-key',
      supportEmail: 'support@morpheuswire.io',
    });
  });

  await page.route('**/auth/bootstrap', async (route) => {
    return fulfillJson(route, {
      authenticated: true,
      supportEmail: 'support@morpheuswire.io',
      viewer,
    });
  });

  await page.route('**/auth/telemetry', async (route) => {
    return route.fulfill({
      status: 204,
      body: '',
    });
  });

  await page.route(`${SUPABASE_URL}/auth/v1/**`, async (route) => {
    const url = new URL(route.request().url());
    if (url.pathname === '/auth/v1/user') {
      return fulfillJson(route, session.user);
    }
    if (url.pathname === '/auth/v1/token') {
      return fulfillJson(route, session);
    }
    return fulfillJson(route, {});
  });
}
