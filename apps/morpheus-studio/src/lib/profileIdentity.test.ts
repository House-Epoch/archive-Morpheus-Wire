import { expect, it } from 'vitest';
import type { AuthBootstrapPayload, UserProfile } from '../types/auth';
import { profileBelongsToUser, resolveAccountProfile } from './profileIdentity';

const ownerA = { user_id: 'owner-a', display_name: 'Saved A' } as UserProfile;
const ownerB = { user_id: 'owner-b', display_name: 'Saved B' } as UserProfile;
const bootstrap = (userId: string, profile?: UserProfile): AuthBootstrapPayload => ({
  authenticated: true, userId, profile, profileStatus: profile ? 'available' : 'unavailable',
  supportEmail: '', viewer: {} as AuthBootstrapPayload['viewer'],
});

it('rejects a late prior-account save even when the current profile read is unavailable', () => {
  expect(profileBelongsToUser(ownerA, 'owner-b')).toBe(false);
  expect(resolveAccountProfile(bootstrap('owner-b'), 'owner-b', ownerA)).toBeNull();
});

it('does not show an old bootstrap during a session account switch', () => {
  expect(resolveAccountProfile(bootstrap('owner-a', ownerA), 'owner-b', ownerA)).toBeNull();
});

it('retains a confirmed current-owner save while the optional profile read is unavailable', () => {
  expect(resolveAccountProfile(bootstrap('owner-b'), 'owner-b', ownerB)).toBe(ownerB);
});

it('requires a live session and rejects mismatched profile data', () => {
  expect(resolveAccountProfile(bootstrap('owner-a', ownerA), null, ownerA)).toBeNull();
  expect(resolveAccountProfile(bootstrap('owner-b', ownerA), 'owner-b', null)).toBeNull();
});

it('supports the previous bootstrap shape when its profile identifies the same session owner', () => {
  const previousBootstrap = bootstrap('owner-b', ownerB);
  delete previousBootstrap.userId;
  expect(resolveAccountProfile(previousBootstrap, 'owner-b', null)).toBe(ownerB);
});
