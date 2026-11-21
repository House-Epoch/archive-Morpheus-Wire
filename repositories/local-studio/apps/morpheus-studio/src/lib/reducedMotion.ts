import { useEffect, useState } from 'react';

// Shared motion preference for the brand animations (AnimatedLogo in
// MorpheusLogo.tsx, MorpheusRibbonAnimation). Both ribbons are decorative and
// hold their opening pose instead of spinning when the OS asks for less
// motion — or when the studio's own "Reduce motion" setting is on. Lives here
// rather than beside either component so importing it doesn't break
// react-refresh's "components only" rule on those files.

const REDUCE_MOTION_QUERY = '(prefers-reduced-motion: reduce)';
const STUDIO_SETTING_KEY = 'morpheus.reduceMotion';
const STUDIO_SETTING_EVENT = 'morpheus:motion-changed';

function matcher(): MediaQueryList | null {
  if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') {
    return null;
  }
  return window.matchMedia(REDUCE_MOTION_QUERY);
}

/** The studio's own Reduce motion setting, independent of the OS preference. */
export function studioReducedMotion(): boolean {
  try {
    return typeof localStorage !== 'undefined' && localStorage.getItem(STUDIO_SETTING_KEY) === '1';
  } catch {
    return false;
  }
}

export function setStudioReducedMotion(reduce: boolean): void {
  try {
    if (reduce) localStorage.setItem(STUDIO_SETTING_KEY, '1');
    else localStorage.removeItem(STUDIO_SETTING_KEY);
  } catch {
    // Storage may be unavailable; the OS preference still applies.
  }
  if (typeof window !== 'undefined') window.dispatchEvent(new Event(STUDIO_SETTING_EVENT));
}

/** One-shot snapshot. Prefer `useReducedMotion` inside components. */
export function prefersReducedMotion(): boolean {
  return (matcher()?.matches ?? false) || studioReducedMotion();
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
    const onChange = () => setReduced(prefersReducedMotion());
    // Re-read on mount: the preference can change between the useState
    // initialiser and the effect running.
    onChange();
    mql?.addEventListener('change', onChange);
    window.addEventListener(STUDIO_SETTING_EVENT, onChange);
    return () => {
      mql?.removeEventListener('change', onChange);
      window.removeEventListener(STUDIO_SETTING_EVENT, onChange);
    };
  }, []);

  return reduced;
}
