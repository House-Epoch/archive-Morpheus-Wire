/**
 * @vitest-environment jsdom
 *
 * Clicking Surprise me must stay selected even if the store is rebound with
 * the create-default project row (`balanced`) — that is the live wizard bug.
 */
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import API from '../services/api';
import { bridgeService } from '../services';

import { OnboardingWizard } from './OnboardingWizard';
import { useMorpheusStore } from '../store';
import type { Project } from '../types';

const BASE_STATE = useMorpheusStore.getState();

function onboardingProject(overrides: Partial<Project> = {}): Project {
  return {
    id: 'proj-wizard',
    name: 'Wizard Case',
    description: '',
    status: 'onboarding',
    createdAt: new Date(),
    updatedAt: new Date(),
    creativityLevel: 'balanced',
    projectScope: 'film',
    projectScopes: ['film'],
    beatBudget: 'auto',
    generationMode: 'assisted',
    progress: 0,
    ...overrides,
  };
}

async function goToCreativityStep() {
  await waitFor(() => expect((screen.getByTestId('onboarding-idea') as HTMLTextAreaElement).disabled).toBe(false));
  fireEvent.change(screen.getByTestId('onboarding-idea'), {
    target: { value: 'A short film about a ferry kiosk.' },
  });
  fireEvent.click(screen.getByTestId('onboarding-next'));
  fireEvent.click(screen.getByTestId('onboarding-next'));
}

describe('OnboardingWizard creative freedom', () => {
  beforeEach(() => {
    vi.spyOn(bridgeService, 'isAvailable').mockReturnValue(true);
    vi.spyOn(API.concept, 'get').mockResolvedValue({title:'', logline:'', synopsis:'', tone:'', genre:''});
    useMorpheusStore.setState({
      ...BASE_STATE,
      currentView: 'onboarding',
      currentProject: onboardingProject(),
      projects: [onboardingProject()],
      creativityLevel: 'balanced',
    }, true);
  });

  afterEach(() => {
    vi.restoreAllMocks();
    cleanup();
    useMorpheusStore.setState(BASE_STATE, true);
  });

  it('keeps Surprise me selected after a same-project balanced rebind', async () => {
    render(<OnboardingWizard />);
    await goToCreativityStep();

    const surprise = screen.getByTestId('onboarding-creativity-creative');
    const balanced = screen.getByTestId('onboarding-creativity-balanced');
    expect(balanced.getAttribute('aria-checked')).toBe('true');

    fireEvent.click(surprise);
    expect(surprise.getAttribute('aria-checked')).toBe('true');
    expect(useMorpheusStore.getState().creativityLevel).toBe('creative');

    useMorpheusStore.getState().selectProject(onboardingProject({ creativityLevel: 'balanced' }));

    expect(screen.getByTestId('onboarding-creativity-creative').getAttribute('aria-checked')).toBe('true');
    expect(screen.getByTestId('onboarding-creativity-balanced').getAttribute('aria-checked')).toBe('false');
    expect(useMorpheusStore.getState().creativityLevel).toBe('creative');
  });

  it('lets Expand story be checked unless Stick to it is selected', async () => {
    render(<OnboardingWizard />);
    await goToCreativityStep();

    const toggle = screen.getByTestId('onboarding-expand-story');
    const checkbox = toggle.querySelector('input') as HTMLInputElement;
    expect(checkbox.checked).toBe(false);
    fireEvent.click(checkbox);
    expect(checkbox.checked).toBe(true);

    fireEvent.click(screen.getByTestId('onboarding-creativity-strict'));
    expect((toggle.querySelector('input') as HTMLInputElement).checked).toBe(false);
    expect((toggle.querySelector('input') as HTMLInputElement).disabled).toBe(true);
  });

  it('keeps the typed frame budget and slider synchronized within 1–200', async () => {
    render(<OnboardingWizard />);
    await goToCreativityStep();

    const number = screen.getByTestId('onboarding-frame-budget-input') as HTMLInputElement;
    const slider = screen.getByTestId('onboarding-frame-budget-slider') as HTMLInputElement;
    expect(number.value).toBe('24');
    expect(slider.value).toBe('24');

    fireEvent.change(number, { target: { value: '137' } });
    expect(number.value).toBe('137');
    expect(slider.value).toBe('137');

    fireEvent.change(slider, { target: { value: '200' } });
    expect(number.value).toBe('200');
    fireEvent.change(number, { target: { value: '999' } });
    expect(number.value).toBe('200');
  });

  it('recovers the cloud source when the project description is empty', async () => {
    vi.mocked(API.concept.get).mockResolvedValue({title:'', logline:'', synopsis:'', tone:'', genre:'', sourceText:'Mara places a brass key on the table.'});
    render(<OnboardingWizard />);
    await waitFor(() => expect((screen.getByTestId('onboarding-idea') as HTMLTextAreaElement).value).toBe('Mara places a brass key on the table.'));
    expect(API.concept.get).toHaveBeenCalledWith('proj-wizard');
    expect((screen.getByTestId('onboarding-next') as HTMLButtonElement).disabled).toBe(false);
  });

  it('blocks submission when cloud source recovery fails', async () => {
    vi.mocked(API.concept.get).mockRejectedValue(new Error('cloud unavailable'));
    render(<OnboardingWizard />);
    await screen.findByText(/Could not load the saved source/);
    expect((screen.getByTestId('onboarding-idea') as HTMLTextAreaElement).disabled).toBe(true);
    expect((screen.getByTestId('onboarding-next') as HTMLButtonElement).disabled).toBe(true);
  });

  it('uploads the manuscript once and submits only the project instructions as pitch', async () => {
    vi.spyOn(API.concept, 'uploadFile').mockResolvedValue({ text: 'The canonical manuscript.', path: 'source_files/story.md' });
    vi.spyOn(API.concept, 'set').mockResolvedValue({ title: '', logline: '', synopsis: '', tone: '', genre: '' });
    vi.spyOn(API.skeleton, 'generate').mockResolvedValue({ jobId: 'atom_outline', status: 'queued', message: 'Queued' });
    render(<OnboardingWizard />);
    await waitFor(() => expect((screen.getByTestId('onboarding-idea') as HTMLTextAreaElement).disabled).toBe(false));
    fireEvent.change(screen.getByTestId('onboarding-idea'), { target: { value: 'Adapt the uploaded story faithfully.' } });
    const file = new File(['The canonical manuscript.'], 'story.md', { type: 'text/markdown' });
    fireEvent.change(screen.getByTestId('onboarding-file-input'), { target: { files: [file] } });
    fireEvent.click(screen.getByTestId('onboarding-next'));
    fireEvent.click(screen.getByTestId('onboarding-next'));
    fireEvent.click(screen.getByTestId('onboarding-submit'));
    await waitFor(() => expect(API.concept.set).toHaveBeenCalled());
    expect(API.concept.uploadFile).toHaveBeenCalledExactlyOnceWith('proj-wizard', file);
    expect(vi.mocked(API.concept.set).mock.calls[0][1].sourceText).toBe('Adapt the uploaded story faithfully.');
  });
});
