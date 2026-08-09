import { useEffect } from 'react';
import { useMorpheusStore } from '../store';

/**
 * Registers a dialog, lightbox or full-screen viewer as "on top" while it is
 * open.
 *
 * Back in the studio nav does not go back one level — it closes the project
 * and returns to the directory. With an overlay up, that is the button
 * closest to where a user's hand already is when they want out of the
 * overlay, so reaching for it dumped them out of the project instead. The
 * nav reads this registry and refuses while anything is open.
 *
 * Call it unconditionally at the top of the component and pass whether it is
 * currently open — never behind a branch.
 *
 * @param id    Stable name for this overlay. Used for de-duplication, so two
 *              instances of the same dialog must not share one.
 * @param open  Whether it is showing right now.
 */
export function useOverlayLock(id: string, open: boolean): void {
  const pushOverlay = useMorpheusStore((state) => state.pushOverlay);
  const popOverlay = useMorpheusStore((state) => state.popOverlay);

  useEffect(() => {
    if (!open) return undefined;
    pushOverlay(id);
    // The cleanup covers both closing and unmounting-while-open, which is
    // how most of these actually disappear (the parent stops rendering them
    // rather than flipping a flag).
    return () => popOverlay(id);
  }, [id, open, pushOverlay, popOverlay]);
}
