// @vitest-environment jsdom
import { cleanup, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { ProjectSpendTracker } from './ProjectSpendTracker';
import { getProjectCreditSpend } from '../lib/economyApi';
import { getApiAccessToken } from '../services/api';

vi.mock('../lib/economyApi', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../lib/economyApi')>();
  return { ...actual, getProjectCreditSpend: vi.fn() };
});

vi.mock('../services/api', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../services/api')>();
  return { ...actual, getApiAccessToken: vi.fn() };
});

const mockSpend = vi.mocked(getProjectCreditSpend);
const mockToken = vi.mocked(getApiAccessToken);

beforeEach(() => {
  mockToken.mockReturnValue('access-token');
  mockSpend.mockResolvedValue({
    project_id: 'project-a',
    net_credits: 49,
    debited_credits: 1030,
    credited_credits: 981,
    transaction_count: 14,
  });
});

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe('ProjectSpendTracker', () => {
  it('shows the transaction-authoritative project total', async () => {
    render(<ProjectSpendTracker projectId="project-a" projectName="Film" />);

    await waitFor(() => {
      expect(screen.getByTestId('nav-project-spend-total').textContent).toContain('49');
    });

    expect(mockSpend).toHaveBeenCalledWith(
      'project-a',
      expect.objectContaining({ accessToken: 'access-token' }),
    );
    expect(screen.getByTestId('nav-project-spend').getAttribute('title')).toBe(
      '49 credits used on Film across 14 wallet transactions',
    );
  });

  it('terminates loading with an honest recoverable error when the request fails', async () => {
    mockSpend.mockRejectedValueOnce(new Error('temporary gateway failure'));

    render(<ProjectSpendTracker projectId="project-a" projectName="Film" />);

    await waitFor(() => {
      expect(screen.getByTestId('nav-project-spend-total').textContent).toContain('—');
    });
    expect(screen.getByTestId('nav-project-spend').className).not.toContain('is-loading');
    expect(screen.getByTestId('nav-project-spend').getAttribute('title')).toContain(
      'Credit use is unavailable',
    );
  });
});
