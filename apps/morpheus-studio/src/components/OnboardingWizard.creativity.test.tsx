/**
 * @vitest-environment jsdom
 *
 * Clicking Surprise me must stay selected even if the store is rebound with
 * the create-default project row (`balanced`) — that is the live wizard bug.
 */
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';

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

function goToCreativityStep() {
  fireEvent.change(screen.getByTestId('onboarding-idea'), {
    target: { value: 'A short film about a ferry kiosk.' },
  });
  fireEvent.click(screen.getByTestId('onboarding-next'));
  fireEvent.click(screen.getByTestId('onboarding-next'));
}

describe('OnboardingWizard creative freedom', () => {
  beforeEach(() => {
    useMorpheusStore.setState({
      ...BASE_STATE,
      currentView: 'onboarding',
      currentProject: onboardingProject(),
      projects: [onboardingProject()],
      creativityLevel: 'balanced',
    }, true);
  });

  afterEach(() => {
    cleanup();
    useMorpheusStore.setState(BASE_STATE, true);
  });

  it('keeps Surprise me selected after a same-project balanced rebind', () => {
    render(<OnboardingWizard />);
    goToCreativityStep();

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

  it('lets Expand story be checked unless Stick to it is selected', () => {
    render(<OnboardingWizard />);
    goToCreativityStep();

    const toggle = screen.getByTestId('onboarding-expand-story');
    const checkbox = toggle.querySelector('input') as HTMLInputElement;
    expect(checkbox.checked).toBe(false);
    fireEvent.click(checkbox);
    expect(checkbox.checked).toBe(true);

    fireEvent.click(screen.getByTestId('onboarding-creativity-strict'));
    expect((toggle.querySelector('input') as HTMLInputElement).checked).toBe(false);
    expect((toggle.querySelector('input') as HTMLInputElement).disabled).toBe(true);
  });

  it('keeps the typed frame budget and slider synchronized within 1–200', () => {
    render(<OnboardingWizard />);
    goToCreativityStep();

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
});
