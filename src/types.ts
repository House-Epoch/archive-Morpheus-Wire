export type ViewerRole = 'locked' | 'trial' | 'member' | 'admin' | 'super_admin';

export interface ViewerState {
  email: string;
  role: ViewerRole;
  effectiveRole: ViewerRole;
  grantExpiresAt: string | null;
  allowed: boolean;
  isAdmin: boolean;
  isSuperAdmin: boolean;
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
}

export interface AccessGrant {
  id: string;
  email: string;
  role: ViewerRole;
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

export interface AdminSnapshot {
  grants: AccessGrant[];
  contacts: ContactRequest[];
  projects: ProjectSummary[];
}
