import { env } from './env.mjs';
import { supabaseAdmin, getUserFromAccessToken } from './supabase.mjs';

const rolePriority = {
  locked: 0,
  trial: 1,
  member: 2,
  admin: 3,
  super_admin: 4,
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

function buildLockedViewer(email = '') {
  return {
    email,
    role: 'locked',
    effectiveRole: 'locked',
    grantExpiresAt: null,
    allowed: false,
    isAdmin: false,
    isSuperAdmin: false,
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
    .select('id, email, role, expires_at, granted_by_email, note, revoked_at, created_at')
    .eq('email', email)
    .is('revoked_at', null)
    .order('created_at', { ascending: false });

  if (error) {
    throw new Error(`Unable to resolve access grants: ${error.message}`);
  }

  const activeGrants = (data ?? []).filter(isGrantActive).sort(compareGrantPriority);
  const bootstrapRole = env.superAdminEmails.includes(email) ? 'super_admin' : null;
  const activeGrant = activeGrants[0] ?? null;
  const effectiveRole =
    bootstrapRole && rolePriority[bootstrapRole] >= rolePriority[activeGrant?.role ?? 'locked']
      ? bootstrapRole
      : activeGrant?.role ?? 'locked';

  return {
    session: user,
    viewer: {
      email,
      role: effectiveRole,
      effectiveRole,
      grantExpiresAt: activeGrant?.expires_at ?? null,
      allowed: effectiveRole !== 'locked',
      isAdmin: effectiveRole === 'admin' || effectiveRole === 'super_admin',
      isSuperAdmin: effectiveRole === 'super_admin',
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

export function assertCanGrant(viewer, targetRole, requestedHours) {
  if (viewer.isSuperAdmin) {
    if (!['admin', 'member', 'trial'].includes(targetRole)) {
      const error = new Error('Super admins can grant admin, member, or trial access.');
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

  if (targetRole !== 'trial') {
    const error = new Error('Admins may only grant 24-hour trial access.');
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
    expiresAt: grant.expires_at,
    grantedByEmail: grant.granted_by_email,
    note: grant.note ?? '',
    revokedAt: grant.revoked_at,
    createdAt: grant.created_at,
    active: isGrantActive(grant),
  };
}
