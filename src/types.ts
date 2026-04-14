import type { PermissionId, ViewerRole } from './permissions';

export type UsagePolicy = 'blocked' | 'trial' | 'heavy_rate_limited' | 'standard' | 'unrestricted';

export interface PaginationState {
  page: number;
  pageSize: number;
  total: number;
  totalPages: number;
  hasNextPage: boolean;
  hasPreviousPage: boolean;
}

export interface ViewerState {
  email: string;
  role: ViewerRole;
  effectiveRole: ViewerRole;
  grantExpiresAt: string | null;
  trialExpired: boolean;
  trialExpiredAt: string | null;
  lockedReason: 'awaiting_whitelist' | 'trial_expired' | null;
  allowed: boolean;
  isAdmin: boolean;
  isSuperAdmin: boolean;
  permissions: PermissionId[];
  canAccessDirectory: boolean;
  canAccessBetaNews: boolean;
  canManageMembers: boolean;
  canManageProjects: boolean;
  canReviewRequests: boolean;
  canGrantTrialAccess: boolean;
  canWhitelistMemberTiers: boolean;
  canSeeAdminPanel: boolean;
  canEditPermissions: boolean;
  usagePolicy: UsagePolicy;
  demoProjectLimit: number | null;
  demoProjectsUsed: number;
  demoProjectsRemaining: number;
  canCreateSelfServeProject: boolean;
}

export interface ProjectSummary {
  id: string;
  slug: string;
  title: string;
  tagline: string;
  summary: string;
  coverUrl: string | null;
  fallbackCoverUrl: string;
  featuredRank: number;
  updatedAt: string;
  createdAt: string;
}

export interface BootstrapPayload {
  app: {
    name: string;
    supportEmail: string;
    publicAppUrl: string;
  };
  lockoutMessage: string;
  viewer: ViewerState;
  projects: ProjectSummary[];
  featuresGuide: {
    key: string;
    shouldShow: boolean;
    completedAt: string | null;
  };
}

export interface AuthEmailLookup {
  email: string;
  hasAccount: boolean;
  hasGrant: boolean;
  hasPendingRequest: boolean;
  hasBetaSignup: boolean;
  recommendedFlow: 'sign_in' | 'sign_up';
}

export interface AccessGrant {
  id: string;
  email: string;
  role: ViewerRole;
  permissions: PermissionId[];
  expiresAt: string | null;
  grantedByEmail: string;
  note: string;
  revokedAt: string | null;
  createdAt: string;
  active: boolean;
}

export interface ContactRequest {
  id: string;
  requesterEmail: string;
  name: string;
  company: string;
  message: string;
  viewerRole: string;
  status: string;
  createdAt: string;
}

export interface BetaSignup {
  id: string;
  requesterEmail: string;
  name: string;
  company: string;
  interest: string;
  sourceRole: string;
  status: string;
  createdAt: string;
}

export interface JobRecord {
  id: string;
  jobType: string;
  jobGroup: string;
  status: string;
  sourceTable: string;
  sourceId: string | null;
  priority: number;
  attempts: number;
  maxAttempts: number;
  runAfter: string;
  lockedBy: string | null;
  lockedAt: string | null;
  lastError: string | null;
  createdAt: string;
  updatedAt: string;
  finishedAt: string | null;
  payload: Record<string, unknown>;
  result: Record<string, unknown> | null;
}

export interface AdminSnapshot {
  grants: AccessGrant[];
  grantsPagination: PaginationState;
  contacts: ContactRequest[];
  contactsPagination: PaginationState;
  betaSignups: BetaSignup[];
  betaSignupsPagination: PaginationState;
  projects: ProjectSummary[];
  projectsPagination: PaginationState;
  jobs: JobRecord[];
  jobsPagination: PaginationState;
}
