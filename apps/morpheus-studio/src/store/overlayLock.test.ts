import { beforeEach, describe, expect, it } from 'vitest';

import { useMorpheusStore } from './index';

// Back in the studio nav closes the project and returns to the directory. It
// is also the control nearest the hand of someone trying to dismiss a dialog
// or a full-screen viewer, so reaching for it used to throw people out of the
// project they were working in. The nav reads this registry and stands down
// while anything is open — which only works if the registry balances.

describe('overlay registry', () => {
  beforeEach(() => {
    useMorpheusStore.setState({ openOverlays: [] });
  });

  it('reports nothing open to start with', () => {
    expect(useMorpheusStore.getState().openOverlays).toEqual([]);
  });

  it('tracks an overlay from open to close', () => {
    const { pushOverlay, popOverlay } = useMorpheusStore.getState();

    pushOverlay('media-lightbox');
    expect(useMorpheusStore.getState().openOverlays).toEqual(['media-lightbox']);

    popOverlay('media-lightbox');
    expect(useMorpheusStore.getState().openOverlays).toEqual([]);
  });

  it('survives a double open with a single close', () => {
    // React runs effects twice in StrictMode. An unbalanced push would leave
    // Back disabled for the rest of the session.
    const { pushOverlay, popOverlay } = useMorpheusStore.getState();

    pushOverlay('billing');
    pushOverlay('billing');
    expect(useMorpheusStore.getState().openOverlays).toEqual(['billing']);

    popOverlay('billing');
    expect(useMorpheusStore.getState().openOverlays).toEqual([]);
  });

  it('ignores a close for something that was never open', () => {
    const { popOverlay } = useMorpheusStore.getState();

    popOverlay('never-opened');
    expect(useMorpheusStore.getState().openOverlays).toEqual([]);
  });

  it('keeps Back down until the last of several overlays closes', () => {
    // A lightbox opened from inside a dialog: closing the inner one must not
    // hand the exit back while the outer one is still up.
    const { pushOverlay, popOverlay } = useMorpheusStore.getState();

    pushOverlay('edit-media');
    pushOverlay('media-lightbox');
    expect(useMorpheusStore.getState().openOverlays).toHaveLength(2);

    popOverlay('media-lightbox');
    expect(useMorpheusStore.getState().openOverlays).toEqual(['edit-media']);

    popOverlay('edit-media');
    expect(useMorpheusStore.getState().openOverlays).toEqual([]);
  });

  it('is not persisted, so a reload can never come back with a phantom overlay', () => {
    useMorpheusStore.setState({ openOverlays: ['billing'] });

    const partialize = useMorpheusStore.persist.getOptions().partialize;
    const persisted = partialize?.(useMorpheusStore.getState()) ?? {};

    expect(persisted).not.toHaveProperty('openOverlays');
  });
});
