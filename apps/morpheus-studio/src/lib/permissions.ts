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
    description: 'Open the beta access page and release surfaces.',
  },
  {
    id: 'manage_members',
    label: 'Manage members',
    description: 'Review whitelist grants, operator access, and access lanes.',
  },
  {
    id: 'front_house',
    label: 'Front house',
    description: 'Whitelist unregistered, beta, basic, and premium member tiers.',
  },
  {
    id: 'manage_projects',
    label: 'Manage projects',
    description: 'Curate directory entries and publish order for project cards.',
  },
  {
    id: 'review_requests',
    label: 'Review requests',
    description: 'Read inbound requests, contact forms, and access review queues.',
  },
  {
    id: 'advertising_trials',
    label: 'Advertising trials',
    description: 'Grant short-lived trial access for demos and promotional previews.',
  },
];

export function formatRoleLabel(role: string) {
  if (role === 'locked') {
    return 'unregistered';
  }
  if (role === 'beta_user') {
    return 'beta user';
  }
  if (role === 'super_admin') {
    return 'super admin';
  }
  return role.replace(/_/g, ' ');
}
