// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { PackageSmokeStudio } from './PackageSmokeStudio';

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
const stage = (completionTrue: boolean) => ({
  stage: 'outline',
  operation: 'atom_outline',
  status: completionTrue ? 'complete' : 'incomplete',
  completionTrue,
  approved: false,
});

describe('frozen package smoke surface', () => {
  it('shows canonical state and advances only through returned snapshots', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({
      schema: 'morpheus.storyatom.package_smoke_studio.v1',
      mediaExecution: 'disabled',
      providerCalls: 0,
      billingWrites: 0,
      costMode: 'simulated_incremental',
      authoringRevision: 'sha256:revision',
      sourceTraceHash: 'trace',
      packageCount: 328,
      startingCredits: 100,
      endingCredits: 90,
      simulatedCreditsSpent: 10,
      walkthroughHash: 'walkthrough',
      snapshots: [
        { moment: 'outline_ready', snapshot: { workspaceStatus: 'skeleton_review', machineState: 'OUTLINE_READY', progress: 20, nextOperation: 'preproduction_build', stages: [stage(true)] } },
        { moment: 'outline_approved', snapshot: { workspaceStatus: 'entity_review', machineState: 'ENTITY_READY', progress: 42, nextOperation: 'reference_build', stages: [stage(true)] } },
      ],
      operations: [{ operation: 'preproduction_build', gate: 'outline', status: 'complete', unitCount: 1 }],
      costLedger: [],
    }), { status: 200 })));

    render(<PackageSmokeStudio />);
    expect(await screen.findByTestId('package-smoke-studio')).toBeTruthy();
    expect(screen.getByText('328')).toBeTruthy();
    expect(screen.getByTestId('package-smoke-moment').textContent).toContain('Outline Ready');
    fireEvent.click(screen.getByTestId('package-smoke-next'));
    expect(screen.getByTestId('package-smoke-moment').textContent).toContain('Outline Approved');
  });

  it('renders the exact backend error and offers retry', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(
      JSON.stringify({ detail: 'Frozen package smoke fixture is missing' }),
      { status: 503, headers: { 'Content-Type': 'application/json' } },
    )));

    render(<PackageSmokeStudio />);
    await waitFor(() => expect(screen.getByTestId('package-smoke-error')).toBeTruthy());
    expect(screen.getByText('Frozen package smoke fixture is missing')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Retry' })).toBeTruthy();
  });
});
