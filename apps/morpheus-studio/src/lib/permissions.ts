export type PermissionId =
  | 'view_directory'
  | 'view_beta_news'
  | 'manage_members'
  | 'front_house'
  | 'manage_projects'
  | 'review_requests'
  | 'advertising_trials'
  | 'full_pipeline_observability';

export interface PermissionDefinition {
  id: PermissionId;
  label: string;
  description: string;
}

export const permissionCatalog: PermissionDefinition[] = [
  {
    id: 'view_directory',
    label: 'Project hub',
    description: 'See the private project hub and open project cards.',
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
    label: 'Trial invite creation',
    description: 'Create short-lived trial invites; does not grant metrics, projects, members, or requests visibility.',
  },
  {
    id: 'full_pipeline_observability',
    label: 'Full pipeline observability',
    description: 'Allow beta project opt-in for verbose flow logs, sanitized API payload capture, and text-only output reports.',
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
  if (role === 'promoter') {
    return 'promoter';
  }
  return role.replace(/_/g, ' ');
}
