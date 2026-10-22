import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, expect, test, vi } from 'vitest';
import { MediaApprovalCards, type MediaApprovalCard } from './MediaApprovalCards';

afterEach(() => { delete window.electronAPI; vi.restoreAllMocks(); });

test('never confirms automatically; a click sends the exact displayed binding', async () => {
  // Explicit UI fixture: this test makes no provider call and spends no credits.
  const card: MediaApprovalCard = { job_id: 'job_fixture', manifest_hash: 'frozen_fixture_hash', version: 4, challenge: 'host_challenge', spec: { estimate: { credits: 1.5, unit: 'Higgsfield credits' }, arguments: { params: { prompt: 'Fixture prompt' } } } };
  const confirm = vi.fn().mockResolvedValue({});
  window.electronAPI = { mediaCards: vi.fn().mockResolvedValue({ cards: [card], revision: 8 }), mediaConfirm: confirm } as unknown as ElectronAPI;
  render(<MediaApprovalCards projectDir="fixture-project" />);
  await screen.findByText('Estimated cost: 1.5 Higgsfield credits');
  expect(confirm).not.toHaveBeenCalled();
  expect(screen.getByText(/Fixture prompt/)).toBeTruthy();
  fireEvent.click(screen.getByRole('button', { name: 'Confirm 1.5 credit estimate' }));
  await waitFor(() => expect(confirm).toHaveBeenCalledExactlyOnceWith({ projectDir: 'fixture-project', job_id: card.job_id, manifest_hash: card.manifest_hash, expected_version: 4, challenge: card.challenge }));
});
