import type { PermissionId } from '../lib/permissions';

export type AuthViewerRole =
  | 'locked'
  | 'trial'
  | 'beta_user'
  | 'member'
  | 'basic'
  | 'premium'
  | 'promoter'
  | 'admin'
  | 'super_admin';

export interface AuthRuntimeConfig {
  authEnabled: boolean;
  localDevAuth?: boolean;
  supabaseUrl: string;
  supabaseAnonKey: string;
  supportEmail: string;
}

export interface AuthEmailLookup {
  email: string;
  // An access grant carries a trial window or a staff role. Signup is open,
  // so most accounts have none — this is extra detail, never a gate.
  hasGrant: boolean;
  // True when this email already has an account. This is what decides
  // between the sign-in and create-account forms: forgot-password silently
  // no-ops for an email with no account, so sending those users to reset
  // would be a dead end.
  hasAccount: boolean;
  role: AuthViewerRole | null;
  grantExpiresAt: string | null;
  recommendedFlow: 'sign_in' | 'sign_up';
}

export interface AuthViewerState {
  email: string;
  role: AuthViewerRole;
  effectiveRole: AuthViewerRole;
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
  canUseFullPipelineObservability: boolean;
  canSeeAdminPanel: boolean;
  canEditPermissions: boolean;
}

export interface ConsentStatus {
  version: string;
  required: string[];
  accepted: Record<string, string>;
  outstanding: string[];
  satisfied: boolean;
  enforced: boolean;
}

export interface UserProfile {
  user_id: string;
  display_name: string;
  social_handle: string;
  avatar_url: string | null;
  newsletter_opt_in: boolean;
  data_share_opt_in: boolean;
  phase_complete_email_opt_in: boolean;
  created_at: string | null;
  updated_at: string | null;
}

export interface PrivacyPreferences {
  policyVersion: 'improvement-v1';
  eligible: boolean;
  submitDataForImprovement: boolean;
  consentEventId: string | null;
  source: 'beta_onboarding' | 'profile' | 'admin_suppression' | null;
  updatedAt: string | null;
  retentionDays: number;
}

export interface AuthBootstrapPayload {
  authenticated: boolean;
  userId?: string;
  supportEmail: string;
  viewer: AuthViewerState;
  consent?: ConsentStatus | null;
  profile?: UserProfile;
  profileStatus?: 'available' | 'unavailable';
  privacyPreferences?: PrivacyPreferences;
}
