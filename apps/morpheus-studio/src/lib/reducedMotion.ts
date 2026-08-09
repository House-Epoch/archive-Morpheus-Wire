import { useEffect, useState } from 'react';

// Shared motion preference for the brand animations (AnimatedLogo in
// MorpheusLogo.tsx, MorpheusRibbonAnimation). Both ribbons are decorative and
// hold their opening pose instead of spinning when the OS asks for less
// motion. Lives here rather than beside either component so importing it
// doesn't break react-refresh's "components only" rule on those files.

const REDUCE_MOTION_QUERY = '(prefers-reduced-motion: reduce)';

function matcher(): MediaQueryList | null {
  if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') {
    return null;
  }
  return window.matchMedia(REDUCE_MOTION_QUERY);
}

/** One-shot snapshot. Prefer `useReducedMotion` inside components. */
export function prefersReducedMotion(): boolean {
  return matcher()?.matches ?? false;
}

/**
 * Live preference. A snapshot alone only settles the question at mount, so a
 * studio left open across a settings change kept animating after the user
 * asked for less motion — and an animation mounted under reduction stayed
 * frozen after they turned it off. Consumers pass this into their rAF effect's
 * dependencies so the loop stops and starts without a remount.
 */
export function useReducedMotion(): boolean {
  const [reduced, setReduced] = useState(prefersReducedMotion);

  useEffect(() => {
    const mql = matcher();
    if (!mql) return;
    const onChange = () => setReduced(mql.matches);
    // Re-read on mount: the preference can change between the useState
    // initialiser and the effect running.
    onChange();
    mql.addEventListener('change', onChange);
    return () => mql.removeEventListener('change', onChange);
  }, []);

  return reduced;
}
