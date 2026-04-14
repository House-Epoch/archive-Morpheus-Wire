import { env } from './env.mjs';
import { supabaseAdmin, getUserFromAccessToken } from './supabase.mjs';
import { allPermissions, buildViewerCapabilities, resolveGrantPermissions } from './permissions.mjs';

const rolePriority = {
  locked: 0,
  trial: 1,
  beta_user: 2,
  member: 3,
  basic: 4,
  premium: 5,
  admin: 6,
  super_admin: 7,
};

function normalizeEmail(email) {
  return email?.trim().toLowerCase() ?? '';
}

function isGrantActive(grant) {
  if (!grant || grant.revoked_at) {
    return false;
  }
  if (!grant.expires_at) {
    return true;
  }
  return new Date(grant.expires_at).getTime() > Date.now();
}

function compareGrantPriority(left, right) {
  return (rolePriority[right.role] ?? 0) - (rolePriority[left.role] ?? 0);
}

function buildLockedViewer(email = '', overrides = {}) {
  return {
    email,
    role: 'locked',
    effectiveRole: 'locked',
    grantExpiresAt: null,
    trialExpired: false,
    trialExpiredAt: null,
    lockedReason: 'awaiting_whitelist',
    allowed: false,
    isAdmin: false,
    isSuperAdmin: false,
    ...buildViewerCapabilities('locked', []),
    ...overrides,
  };
}

export async function syncBootstrapSuperAdmins() {
  if (env.superAdminEmails.length === 0) {
    return;
  }

  const payload = env.superAdminEmails.map((email) => ({
    email,
    role: 'super_admin',
    expires_at: null,
    granted_by_email: 'bootstrap@houseepoch.local',
    note: 'Bootstrapped from SUPER_ADMIN_EMAILS',
    permissions: allPermissions,
    revoked_at: null,
  }));

  const { error } = await supabaseAdmin.from('access_grants').upsert(payload, {
    onConflict: 'email,role',
  });

  if (error) {
    console.error('Failed to sync bootstrap super admins:', error.message);
  }
}

export async function resolveViewer(accessToken) {
  const user = await getUserFromAccessToken(accessToken);
  if (!user || !user.email) {
    return {
      session: null,
      viewer: buildLockedViewer(),
    };
  }

  const email = normalizeEmail(user.email);
  const { data, error } = await supabaseAdmin
    .from('access_grants')
    .select('id, email, role, expires_at, granted_by_email, note, permissions, revoked_at, created_at')
    .eq('email', email)
    .is('revoked_at', null)
    .order('created_at', { ascending: false });

  if (error) {
    throw new Error(`Unable to resolve access grants: ${error.message}`);
  }

  const activeGrants = (data ?? []).filter(isGrantActive).sort(compareGrantPriority);
  const expiredTrialGrant =
    (data ?? [])
      .filter(
        (grant) =>
          grant.role === 'trial' &&
          !grant.revoked_at &&
          grant.expires_at &&
          new Date(grant.expires_at).getTime() <= Date.now(),
      )
      .sort((left, right) => new Date(right.expires_at).getTime() - new Date(left.expires_at).getTime())[0] ?? null;
  const bootstrapRole = env.superAdminEmails.includes(email) ? 'super_admin' : null;
  const activeGrant = activeGrants[0] ?? null;
  const effectiveRole =
    bootstrapRole && rolePriority[bootstrapRole] >= rolePriority[activeGrant?.role ?? 'locked']
      ? bootstrapRole
      : activeGrant?.role ?? 'locked';
  const capabilities = buildViewerCapabilities(effectiveRole, activeGrant?.permissions ?? []);

  return {
    session: user,
    viewer: {
      email,
      role: effectiveRole,
      effectiveRole,
      grantExpiresAt: activeGrant?.expires_at ?? null,
      trialExpired: effectiveRole === 'locked' && Boolean(expiredTrialGrant),
      trialExpiredAt: expiredTrialGrant?.expires_at ?? null,
      lockedReason:
        effectiveRole === 'locked'
          ? expiredTrialGrant
            ? 'trial_expired'
            : 'awaiting_whitelist'
          : null,
      allowed: effectiveRole !== 'locked',
      isAdmin: effectiveRole === 'admin' || effectiveRole === 'super_admin',
      isSuperAdmin: effectiveRole === 'super_admin',
      ...capabilities,
    },
  };
}

export function assertAllowed(viewer) {
  if (!viewer.allowed) {
    const error = new Error('Access is locked.');
    error.statusCode = 403;
    throw error;
  }
}

export function assertAdmin(viewer) {
  if (!viewer.isAdmin) {
    const error = new Error('Admin access required.');
    error.statusCode = 403;
    throw error;
  }
}

export function assertPermission(viewer, capability, message = 'Permission required.') {
  if (!viewer[capability]) {
    const error = new Error(message);
    error.statusCode = 403;
    throw error;
  }
}

export function assertCanGrant(viewer, targetRole, requestedHours) {
  if (viewer.isSuperAdmin) {
    if (!['admin', 'premium', 'basic', 'beta_user', 'trial'].includes(targetRole)) {
      const error = new Error(
        'Super admins can grant admin, premium, basic, beta user, or trial access.',
      );
      error.statusCode = 400;
      throw error;
    }
    return;
  }

  if (viewer.role !== 'admin') {
    const error = new Error('Only admins can grant access.');
    error.statusCode = 403;
    throw error;
  }

  if (['beta_user', 'basic', 'premium'].includes(targetRole)) {
    if (!viewer.canWhitelistMemberTiers) {
      const error = new Error('This admin does not have front-house member tier permissions.');
      error.statusCode = 403;
      throw error;
    }
    return;
  }

  if (targetRole === 'trial') {
    if (!viewer.canGrantTrialAccess) {
      const error = new Error('This admin does not have the advertising trials permission.');
      error.statusCode = 403;
      throw error;
    }
  } else {
    const error = new Error('Admins may only grant trial, beta, basic, or premium access.');
    error.statusCode = 403;
    throw error;
  }

  if (requestedHours > 24) {
    const error = new Error('Trial access cannot exceed 24 hours.');
    error.statusCode = 400;
    throw error;
  }
}

export function parseGrantExpiry(role, requestedHours) {
  if (role === 'trial') {
    const hours = Math.min(Math.max(requestedHours || 24, 1), 24);
    return new Date(Date.now() + hours * 60 * 60 * 1000).toISOString();
  }

  return null;
}

export function serializeGrant(grant) {
  return {
    id: grant.id,
    email: grant.email,
    role: grant.role,
    permissions: resolveGrantPermissions(grant.role, grant.permissions ?? []),
    expiresAt: grant.expires_at,
    grantedByEmail: grant.granted_by_email,
    note: grant.note ?? '',
    revokedAt: grant.revoked_at,
    createdAt: grant.created_at,
    active: isGrantActive(grant),
  };
}
