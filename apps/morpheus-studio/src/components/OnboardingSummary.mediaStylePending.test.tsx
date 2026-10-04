// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const mocks = vi.hoisted(() => ({
  conceptGet: vi.fn(),
  styleGet: vi.fn(),
  styleQuote: vi.fn(),
  styleSet: vi.fn(),
  workersGet: vi.fn(),
  balanceGet: vi.fn(),
}));

vi.mock('../services/api', () => ({
  CreativeConceptAPI: { get: mocks.conceptGet },
  MediaStyleAPI: {
    get: mocks.styleGet,
    quote: mocks.styleQuote,
    set: mocks.styleSet,
  },
  WorkersAPI: { getStatus: mocks.workersGet },
}));

vi.mock('../lib/economyApi', () => ({
  getEconomyBalance: mocks.balanceGet,
}));

import { OnboardingSummary } from './OnboardingSummary';

afterEach(cleanup);

beforeEach(() => {
  vi.clearAllMocks();
  mocks.conceptGet.mockResolvedValue({
    mediaStyle: 'live_clear',
    projectScopes: ['film'],
    frameBudget: 4,
  });
  mocks.balanceGet.mockResolvedValue({ credits: 100 });
});

function styleState(mediaStyle: string) {
  return {
    mediaStyle,
    mediaStylePrefix: mediaStyle,
    renderedStills: 0,
    renderedClips: 0,
    changeIsFree: true,
    branches: [],
  };
}

describe('OnboardingSummary queued media-style mutation', () => {
  it('reattaches to an active style worker after a component refresh', async () => {
    mocks.styleGet.mockResolvedValue(styleState('live_clear'));
    mocks.workersGet.mockResolvedValue([
      {
        id: 'media_restyle',
        name: 'Media Style Conversion',
        status: 'queued',
        progress: 0,
        message: 'Waiting to convert this project to claymation',
        targetMediaStyle: 'claymation',
      },
    ]);

    render(<OnboardingSummary projectId="project-1" />);
    await screen.findByText('Waiting to convert this project to claymation');
    fireEvent.click(screen.getByText('Change style'));

    expect(
      (screen.getByRole('button', { name: /New Digital Anime/i }) as HTMLButtonElement)
        .disabled,
    ).toBe(true);
    expect(screen.getByRole('status').getAttribute('aria-busy')).toBe('true');
  });

  it('keeps choices locked and refreshes only after the matching worker completes', async () => {
    let activeStyle = 'live_clear';
    let resolveWorkers!: (value: unknown[]) => void;
    mocks.styleGet.mockImplementation(() => Promise.resolve(styleState(activeStyle)));
    mocks.styleQuote.mockResolvedValue({
      mediaStyle: 'new_digital_anime',
      mediaStylePrefix: 'anime',
      mode: 'free',
      imageCount: 0,
      restyleCredits: 0,
      clipCount: 0,
      branchAvailable: false,
      currentMediaStyle: 'live_clear',
      creditsPerImage: 20,
      totalCredits: 0,
      clipCredits: 0,
      affordabilityKnown: true,
    });
    mocks.styleSet.mockResolvedValue({
      mediaStyle: 'new_digital_anime',
      mediaStylePrefix: 'anime',
      mode: 'free',
      imageCount: 0,
      restyleCredits: 0,
      clipCount: 0,
      branchAvailable: false,
      currentMediaStyle: 'live_clear',
      creditsPerImage: 20,
      totalCredits: 0,
      clipCredits: 0,
      affordabilityKnown: true,
      needsRestyleJob: false,
      mutationPending: true,
      targetMediaStyle: 'new_digital_anime',
      job: { id: 'media_style_change', status: 'queued' },
    });
    mocks.workersGet.mockResolvedValueOnce([]).mockImplementation(
      () => new Promise<unknown[]>((resolve) => {
        resolveWorkers = resolve;
      }),
    );

    render(<OnboardingSummary projectId="project-1" />);
    await screen.findByText('Live Clear');
    await waitFor(() => expect(mocks.workersGet).toHaveBeenCalledTimes(1));
    fireEvent.click(screen.getByText('Change style'));
    fireEvent.click(screen.getByRole('button', { name: /New Digital Anime/i }));

    await screen.findByText(/Queued the switch to new_digital_anime/i);
    expect(
      (screen.getByRole('button', { name: /Claymation/i }) as HTMLButtonElement).disabled,
    ).toBe(true);
    expect(screen.getByRole('status').getAttribute('aria-busy')).toBe('true');

    activeStyle = 'new_digital_anime';
    await waitFor(() => expect(resolveWorkers).toBeTypeOf('function'));
    resolveWorkers([
      {
        id: 'media_style_change',
        name: 'Media Style Change',
        status: 'complete',
        progress: 100,
        message: 'Media style committed',
      },
    ]);

    await screen.findByText('New Digital Anime is now active.');
    await waitFor(() => {
      expect(screen.getByTestId('onboarding-summary-style').textContent).toBe(
        'New Digital Anime',
      );
    });
    expect(
      (screen.getByRole('button', { name: /Claymation/i }) as HTMLButtonElement).disabled,
    ).toBe(false);
  });

  it('uses the combined still and clip total for the affordability decision', async () => {
    mocks.styleGet.mockResolvedValue({
      ...styleState('live_clear'),
      renderedStills: 20,
      renderedClips: 2,
      changeIsFree: false,
    });
    mocks.balanceGet.mockResolvedValue({ credits: 5 });
    mocks.styleQuote.mockResolvedValue({
      mediaStyle: 'new_digital_anime',
      mediaStylePrefix: 'anime',
      mode: 'restyle',
      imageCount: 20,
      restyleCredits: 1,
      clipCount: 2,
      branchAvailable: false,
      currentMediaStyle: 'live_clear',
      creditsPerImage: 20,
      totalCredits: 11,
      clipCredits: 10,
      requiredHoldCredits: 12,
      affordabilityKnown: true,
    });

    render(<OnboardingSummary projectId="project-1" />);
    await screen.findByText('Live Clear');
    fireEvent.click(screen.getByText('Change style'));
    fireEvent.click(screen.getByRole('button', { name: /New Digital Anime/i }));

    await screen.findByTestId('restyle-total-credits');
    expect(screen.getByTestId('restyle-total-credits').textContent).toContain('11 CR');
    expect(screen.getByTestId('restyle-required-hold').textContent).toContain('12 CR');
    expect(screen.getByRole('alert').textContent).toContain('7 short');
    expect(
      (screen.getByRole('button', { name: 'Restyle' }) as HTMLButtonElement).disabled,
    ).toBe(true);
    expect(mocks.styleSet).not.toHaveBeenCalled();
  });
});
