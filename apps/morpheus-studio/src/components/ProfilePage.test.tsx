/** @vitest-environment jsdom */
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import type { AuthViewerState, UserProfile } from '../types/auth';
import { fetchProfile, updateProfile } from '../lib/profileApi';
import { ProfilePage } from './ProfilePage';

vi.mock('../lib/profileApi', () => ({
  fetchProfile: vi.fn(),
  updateProfile: vi.fn(),
  fetchPrivacyPreferences: vi.fn(),
  updatePrivacyPreferences: vi.fn(),
  uploadAvatar: vi.fn(),
  deleteAvatar: vi.fn(),
}));

const viewer = { email: 'owner@example.test', role: 'member', effectiveRole: 'member' } as AuthViewerState;
const profile: UserProfile = {
  user_id: 'owner-a', display_name: 'Saved owner', social_handle: '@saved', avatar_url: null,
  newsletter_opt_in: true, data_share_opt_in: false, phase_complete_email_opt_in: false,
  created_at: null, updated_at: null,
};

beforeEach(() => vi.resetAllMocks());
afterEach(() => cleanup());

it('keeps Save disabled until the saved profile read completes', async () => {
  let finish!: (value: UserProfile) => void;
  vi.mocked(fetchProfile).mockReturnValue(new Promise((resolve) => { finish = resolve; }));
  render(<ProfilePage viewer={viewer} supportEmail="support@example.test" onBack={() => {}} />);

  expect((screen.getByRole('button', { name: 'Save profile' }) as HTMLButtonElement).disabled).toBe(true);
  finish(profile);
  await waitFor(() => expect(screen.getByDisplayValue('Saved owner')).toBeTruthy());
  expect((screen.getByRole('button', { name: 'Save profile' }) as HTMLButtonElement).disabled).toBe(false);
  expect(updateProfile).not.toHaveBeenCalled();
});

it.each(['backend unavailable', 'invalid session'])('shows an unavailable read and blocks saving for %s', async (failure) => {
  if (failure === 'invalid session') vi.mocked(fetchProfile).mockResolvedValue(null);
  else vi.mocked(fetchProfile).mockRejectedValue(new Error('Profile API 503'));
  render(<ProfilePage viewer={viewer} supportEmail="support@example.test" onBack={() => {}} />);

  await waitFor(() => expect(screen.getByRole('alert').textContent).toContain('Could not load your saved profile'));
  expect((screen.getByRole('button', { name: 'Save profile' }) as HTMLButtonElement).disabled).toBe(true);
  expect(updateProfile).not.toHaveBeenCalled();
});

it.each(['missing confirmation', 'wrong owner'])('never displays Saved for %s', async (failure) => {
  vi.mocked(updateProfile).mockResolvedValue(
    failure === 'wrong owner' ? { ...profile, user_id: 'other-owner' } : null,
  );
  render(<ProfilePage viewer={viewer} initialProfile={profile} supportEmail="support@example.test" onBack={() => {}} />);

  fireEvent.click(screen.getByRole('button', { name: 'Save profile' }));

  await waitFor(() => expect(screen.getByRole('alert').textContent).toContain('Could not confirm your saved profile'));
  expect(screen.queryByText('Saved.')).toBeNull();
});

it('remounts per authenticated owner and cannot save the previous account fields during the new read', async () => {
  let finish!: (value: UserProfile) => void;
  vi.mocked(fetchProfile).mockReturnValue(new Promise((resolve) => { finish = resolve; }));
  const rendered = render(<ProfilePage key="owner-a" viewer={viewer} initialProfile={profile}
    supportEmail="support@example.test" onBack={() => {}} />);
  expect(screen.getByDisplayValue('Saved owner')).toBeTruthy();

  rendered.rerender(<ProfilePage key="owner-b" viewer={{ ...viewer, email: 'other@example.test' }}
    initialProfile={null} supportEmail="support@example.test" onBack={() => {}} />);

  expect(screen.queryByDisplayValue('Saved owner')).toBeNull();
  const save = screen.getByRole('button', { name: 'Save profile' }) as HTMLButtonElement;
  expect(save.disabled).toBe(true);
  fireEvent.click(save);
  expect(updateProfile).not.toHaveBeenCalled();
  const otherProfile = { ...profile, user_id: 'owner-b', display_name: 'New owner', social_handle: '@new' };
  finish(otherProfile);
  await waitFor(() => expect(screen.getByDisplayValue('New owner')).toBeTruthy());
  vi.mocked(updateProfile).mockResolvedValue(otherProfile);
  fireEvent.click(screen.getByRole('button', { name: 'Save profile' }));
  await waitFor(() => expect(updateProfile).toHaveBeenCalledWith(expect.objectContaining({
    display_name: 'New owner', social_handle: '@new',
  })));
});
