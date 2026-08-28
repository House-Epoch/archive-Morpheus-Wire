/** @vitest-environment jsdom */
import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

vi.mock('../store', () => ({
  useMorpheusStore: () => ({
    billing: { open: true, tab: 'wallet' },
    closeBilling: vi.fn(),
  }),
}));

vi.mock('../services', () => ({ getApiAccessToken: () => 'test-access-token' }));
vi.mock('../hooks/useOverlayLock', () => ({ useOverlayLock: vi.fn() }));

vi.mock('../lib/economyApi', () => ({
  cancelSubscription: vi.fn(),
  createPackCheckout: vi.fn(),
  createSubscriptionCheckout: vi.fn(),
  formatCr: (value: number) => String(value),
  getBalance: vi.fn().mockRejectedValue(new Error('Wallet data is temporarily unavailable')),
  getOrder: vi.fn(),
  getPaymentConfig: vi.fn().mockResolvedValue({ enabled: false }),
  getSubscription: vi.fn().mockResolvedValue(null),
  getUsageHistory: vi.fn(),
  listCreditPacks: vi.fn().mockResolvedValue([]),
  listSubscriptionTiers: vi.fn().mockResolvedValue([]),
  listTransactions: vi.fn().mockResolvedValue([]),
}));

import BillingModal from './BillingModal';

afterEach(cleanup);

describe('BillingModal financial visibility', () => {
  it('shows an actionable outage instead of a zero balance and empty ledger', async () => {
    render(<BillingModal />);

    const alert = await screen.findByRole('alert');
    expect(alert.textContent).toContain('Wallet data is temporarily unavailable');
    expect(screen.getByRole('button', { name: 'Try again' })).not.toBeNull();
    expect(screen.queryByText('Available balance')).toBeNull();
    expect(screen.queryByText('Nothing here yet.')).toBeNull();
  });
});
