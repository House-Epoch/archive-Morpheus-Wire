export const permissionCatalog = [
  {
    id: 'view_directory',
    label: 'Project directory',
    description: 'See the private project directory and open project cards.',
  },
  {
    id: 'view_beta_news',
    label: 'Beta access and news',
    description: 'Open the beta access page and news feed panel.',
  },
  {
    id: 'manage_members',
    label: 'Manage members',
    description: 'Open the Manage Members panel and review whitelist grants.',
  },
  {
    id: 'front_house',
    label: 'Front house',
    description: 'Whitelist unregistered, beta, basic, and premium member tiers.',
  },
  {
    id: 'manage_projects',
    label: 'Manage projects',
    description: 'Create and update project directory entries.',
  },
  {
    id: 'review_requests',
    label: 'Review requests',
    description: 'Read access requests, beta signups, and lockout messages.',
  },
  {
    id: 'advertising_trials',
    label: 'Advertising trials',
    description: 'Grant 24-hour whitelist trial access for promotional demos.',
  },
];

export const allPermissions = permissionCatalog.map((permission) => permission.id);

export const defaultRolePermissions = {
  locked: [],
  trial: ['view_directory', 'view_beta_news'],
  beta_user: ['view_directory', 'view_beta_news'],
  basic: ['view_directory', 'view_beta_news'],
  premium: ['view_directory', 'view_beta_news'],
  member: ['view_directory', 'view_beta_news'],
  admin: [
    'view_directory',
    'view_beta_news',
    'manage_members',
    'front_house',
    'manage_projects',
    'review_requests',
    'advertising_trials',
  ],
  super_admin: allPermissions,
};

export function normalizePermissions(input) {
  const values = Array.isArray(input) ? input : [];
  return [...new Set(values.filter((value) => allPermissions.includes(value)))];
}

export function resolveGrantPermissions(role, requestedPermissions) {
  if (role === 'super_admin') {
    return allPermissions;
  }

  const normalized = normalizePermissions(requestedPermissions);
  if (normalized.length > 0) {
    return normalized;
  }

  return defaultRolePermissions[role] ?? [];
}

export function buildViewerCapabilities(role, requestedPermissions) {
  const permissions = role === 'locked' ? [] : resolveGrantPermissions(role, requestedPermissions);
  const canAccessDirectory = permissions.includes('view_directory');
  const canAccessBetaNews = permissions.includes('view_beta_news');
  const canManageMembers =
    role === 'super_admin' ||
    permissions.includes('manage_members') ||
    permissions.includes('advertising_trials') ||
    permissions.includes('front_house');
  const canManageProjects = role === 'super_admin' || permissions.includes('manage_projects');
  const canReviewRequests = role === 'super_admin' || permissions.includes('review_requests');
  const canGrantTrialAccess = role === 'super_admin' || permissions.includes('advertising_trials');
  const canWhitelistMemberTiers = role === 'super_admin' || permissions.includes('front_house');
  const canSeeAdminPanel = canManageMembers || canManageProjects || canReviewRequests;
  const canEditPermissions = role === 'super_admin';

  return {
    permissions,
    canAccessDirectory,
    canAccessBetaNews,
    canManageMembers,
    canManageProjects,
    canReviewRequests,
    canGrantTrialAccess,
    canWhitelistMemberTiers,
    canSeeAdminPanel,
    canEditPermissions,
  };
}
