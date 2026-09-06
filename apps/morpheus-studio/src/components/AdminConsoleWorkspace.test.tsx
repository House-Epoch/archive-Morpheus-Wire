// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { AdminConsoleWorkspace } from './AdminConsoleWorkspace';
import type { AuthViewerState } from '../types/auth';
import { listTeams } from '../lib/adminConsoleApi';

vi.mock('../lib/adminConsoleApi', async (importOriginal) => ({
  ...await importOriginal<typeof import('../lib/adminConsoleApi')>(),
  listTeams: vi.fn(),
}));
vi.mock('./admin-console/MembersHub', () => ({ MembersHub: () => <div>Account members</div> }));
vi.mock('./admin-console/AllowancesTab', () => ({ AllowancesTab: () => <div>Credit grant controls</div> }));

const viewer = { email: 'admin@example.com', role: 'super_admin', isAdmin: true,
  isSuperAdmin: true, permissions: [], canGrantTrialAccess: true } as unknown as AuthViewerState;

beforeEach(() => { vi.mocked(listTeams).mockReset(); });
afterEach(cleanup);

function openConsole() {
  return render(<AdminConsoleWorkspace viewer={viewer} supportEmail="support@example.com"
    accessToken="test-session" onBack={vi.fn()} onOpenLanding={vi.fn()} onSignOut={vi.fn()} />);
}

it('ends loading for an empty team list and keeps account-wide wallet tools reachable', async () => {
  vi.mocked(listTeams).mockResolvedValue([]);
  openConsole();
  expect(await screen.findByText(/No team is available for this account/)).toBeTruthy();
  expect(screen.queryByText('Loading team context…')).toBeNull();
  fireEvent.click(screen.getByRole('button', { name: 'Users & Access' }));
  expect(screen.getByText('Account members')).toBeTruthy();
  fireEvent.click(screen.getByRole('button', { name: 'Wallets & grants' }));
  expect(screen.getByText('Credit grant controls')).toBeTruthy();
  fireEvent.click(screen.getByRole('button', { name: 'Staff', exact: true }));
  expect(screen.getByText('No team is available for staff management.')).toBeTruthy();
});

it('shows a failed team lookup without blocking account-wide wallet tools', async () => {
  vi.mocked(listTeams).mockRejectedValue(new Error('Team service unavailable'));
  openConsole();
  expect(await screen.findByText('Team service unavailable')).toBeTruthy();
  fireEvent.click(screen.getByRole('button', { name: 'Users & Access' }));
  fireEvent.click(screen.getByRole('button', { name: 'Wallets & grants' }));
  expect(screen.getByText('Credit grant controls')).toBeTruthy();
});
