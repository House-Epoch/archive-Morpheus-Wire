// @vitest-environment jsdom

import { render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import API from '../services/api';
import { ProductionRunModal } from './ProductionRunModal';

vi.mock('../hooks/useOverlayLock', () => ({ useOverlayLock: vi.fn() }));

const bootstrap = { authoring_revision: 'story-1', scenes: [], scopes: ['film'], prerequisites: [], tariff_revision: 'tariff-1', capability_revision: 'cap-1' };

describe('ProductionRunModal generated-media contract', () => {
  beforeEach(() => { vi.restoreAllMocks(); });

  it('starts from proposed-work authorization without rendering review controls', async () => {
    vi.spyOn(API.productionRuns, 'current').mockResolvedValue({ enabled: true, run: null });
    vi.spyOn(API.productionRuns, 'bootstrap').mockResolvedValue(bootstrap);
    vi.spyOn(API.productionRuns, 'create').mockResolvedValue({} as never);
    render(<ProductionRunModal projectId="project-1" stage="frames" onClose={vi.fn()} onChanged={vi.fn()} />);
    expect(await screen.findByRole('button', { name: 'Generate' })).toBeTruthy();
    expect(screen.queryByText(/approve|reject|review take|visual bible/i)).toBeNull();
  });

  it('shows durable generated progress and recovery, not a pending review', async () => {
    vi.spyOn(API.productionRuns, 'current').mockResolvedValue({ enabled: true, run: { run_id: 'run-1' } as never });
    vi.spyOn(API.productionRuns, 'get').mockResolvedValue({ run: { run_id: 'run-1', status: 'ready', context: { prerequisites: [] } } as never,
      budget: { committed_micro_usd: 1200000, held_micro_usd: 0 }, execution: { message: 'Generating frame 2 of 4', status: 'generating' } });
    render(<ProductionRunModal projectId="project-1" stage="frames" onClose={vi.fn()} onChanged={vi.fn()} />);
    expect((await screen.findByRole('status')).textContent).toContain('Generating frame 2 of 4');
    expect(screen.queryByText(/pending review/i)).toBeNull();
  });
});
