// Shared clock + immortal rAF for the brand ribbons (AnimatedLogo and
// MorpheusRibbonAnimation). The previous loops self-scheduled rAF and then
// silently died: browsers drop the callback after a hidden tab, and
// IntersectionObserver on an <svg> (especially under a CSS filter) reports
// "not visible" while the icon is still on screen. Either way the torus
// froze mid-pose and looked broken. This runner never stops itself.

export const RIBBON_OMEGA = 0.8;
export const RIBBON_PERIOD_S = (Math.PI * 2) / RIBBON_OMEGA;
export const RIBBON_MAX_STEP_S = 0.05;
export const RIBBON_WATCHDOG_MS = 800;

export function wrapRibbonClock(seconds: number): number {
  if (!Number.isFinite(seconds)) return 0;
  const wrapped = seconds - RIBBON_PERIOD_S * Math.floor(seconds / RIBBON_PERIOD_S);
  if (wrapped < 1e-10 || RIBBON_PERIOD_S - wrapped < 1e-10) return 0;
  return wrapped;
}

export function stepRibbonClock(clock: number, dtSeconds: number): number {
  return wrapRibbonClock(clock + dtSeconds);
}

export function ribbonDeltaSeconds(nowMs: number, lastMs: number): number {
  if (!Number.isFinite(nowMs) || !Number.isFinite(lastMs)) return 0;
  return Math.min(RIBBON_MAX_STEP_S, Math.max(0, (nowMs - lastMs) / 1000));
}

export function startImmortalRaf(onFrame: (now: number, dt: number) => void): () => void {
  let raf = 0;
  let last = performance.now();
  let lastCallback = last;
  let alive = true;

  const loop = (now: number) => {
    if (!alive) return;
    raf = requestAnimationFrame(loop);
    lastCallback = now;
    const dt = ribbonDeltaSeconds(now, last);
    last = now;
    if (typeof document !== 'undefined' && document.hidden) return;
    onFrame(now, dt);
  };

  const kick = () => {
    if (!alive) return;
    if (raf) cancelAnimationFrame(raf);
    raf = requestAnimationFrame(loop);
  };

  const onVisible = () => {
    if (typeof document !== 'undefined' && document.hidden) return;
    kick();
  };

  if (typeof document !== 'undefined') {
    document.addEventListener('visibilitychange', onVisible);
  }
  if (typeof window !== 'undefined') {
    window.addEventListener('pageshow', onVisible);
  }

  const watchdog =
    typeof window !== 'undefined'
      ? window.setInterval(() => {
          if (!alive) return;
          if (typeof document !== 'undefined' && document.hidden) return;
          if (performance.now() - lastCallback >= RIBBON_WATCHDOG_MS) kick();
        }, RIBBON_WATCHDOG_MS)
      : 0;

  kick();

  return () => {
    alive = false;
    if (raf) cancelAnimationFrame(raf);
    if (watchdog) window.clearInterval(watchdog);
    if (typeof document !== 'undefined') {
      document.removeEventListener('visibilitychange', onVisible);
    }
    if (typeof window !== 'undefined') {
      window.removeEventListener('pageshow', onVisible);
    }
  };
}
