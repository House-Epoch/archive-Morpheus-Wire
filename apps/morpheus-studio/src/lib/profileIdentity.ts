import type { AuthBootstrapPayload, UserProfile } from '../types/auth';

export function profileBelongsToUser(
  profile: UserProfile | null | undefined,
  userId: string | null | undefined,
): profile is UserProfile {
  return Boolean(userId && profile?.user_id === userId);
}

/** A late save or an older bootstrap must not cross an account switch. */
export function resolveAccountProfile(
  bootstrap: AuthBootstrapPayload | null,
  sessionUserId: string | null | undefined,
  override: UserProfile | null,
): UserProfile | null {
  if (!bootstrap?.authenticated || !sessionUserId) return null;
  const bootstrapUserId = bootstrap.userId ?? bootstrap.profile?.user_id;
  if (bootstrapUserId !== sessionUserId) return null;
  if (profileBelongsToUser(override, sessionUserId)) return override;
  return profileBelongsToUser(bootstrap.profile, sessionUserId) ? bootstrap.profile : null;
}
