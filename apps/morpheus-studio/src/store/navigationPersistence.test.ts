/**
 * @vitest-environment jsdom
 *
 * Opening the studio must land where the user left, not inside their last project.
 *
 * `currentProject` was persisted and `currentView` was not. So every reload came
 * back as view='home' while still holding a project, and App.tsx read that
 * mismatch as "the user was interrupted, resume them" — which is why opening the
 * studio dropped you into the last project instead of the directory, and why
 * Back could bounce straight back in.
 *
 * The view is the user's own last navigation. Persisting it answers the question
 * directly instead of inferring it from a leftover selection.
 */
import { describe, expect, it, beforeEach } from 'vitest';
import { useMorpheusStore } from './index';

const STORAGE_KEY = 'morpheus-storage';

function persisted(): Record<string, unknown> {
  const raw = window.localStorage.getItem(STORAGE_KEY);
  if (!raw) return {};
  return (JSON.parse(raw) as { state?: Record<string, unknown> }).state ?? {};
}

describe('navigation persistence', () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  it('persists currentView so a reload does not have to guess', () => {
    useMorpheusStore.getState().setCurrentView('project');

    expect(persisted().currentView).toBe('project');
  });

  it('persists a return to the directory, so the next visit opens the directory', () => {
    useMorpheusStore.getState().setCurrentView('project');
    // What the Back control does.
    useMorpheusStore.getState().selectProject(null);
    useMorpheusStore.getState().setCurrentView('home');

    const state = persisted();
    expect(state.currentView).toBe('home');
    expect(state.currentProject).toBeNull();
  });

  it('still records that leaving a project was deliberate', () => {
    // selectProject(null) is what sets this — the standalone setter has no
    // call sites, so this is the only thing keeping the auto-select guard live.
    useMorpheusStore.getState().selectProject(null);

    expect(useMorpheusStore.getState().userDismissedAutoSelect).toBe(true);
  });
});
