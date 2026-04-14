export type PermissionId =
  | 'view_directory'
  | 'view_beta_news'
  | 'manage_members'
  | 'front_house'
  | 'manage_projects'
  | 'review_requests'
  | 'advertising_trials';

export interface PermissionDefinition {
  id: PermissionId;
  label: string;
  description: string;
}

export const permissionCatalog: PermissionDefinition[] = [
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

export type ViewerRole =
  | 'locked'
  | 'trial'
  | 'beta_user'
  | 'member'
  | 'basic'
  | 'premium'
  | 'admin'
  | 'super_admin';

export const defaultRolePermissions: Record<ViewerRole, PermissionId[]> = {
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

export function normalizePermissions(input: PermissionId[]) {
  return [...new Set(input.filter((value) => allPermissions.includes(value)))];
}

export function getDefaultPermissionsForRole(role: ViewerRole): PermissionId[] {
  return [...(defaultRolePermissions[role] ?? [])];
}

export function formatRoleLabel(role: ViewerRole) {
  if (role === 'locked') {
    return 'unregistered';
  }
  if (role === 'beta_user') {
    return 'beta user';
  }
  if (role === 'member') {
    return 'basic';
  }
  return role.replace('_', ' ');
}
