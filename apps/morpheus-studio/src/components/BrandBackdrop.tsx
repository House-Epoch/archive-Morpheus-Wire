import { AnimatedLogo } from './MorpheusLogo';

interface BrandBackdropProps {
  /**
   * Visibility of the ribbon over the page background. Default 0.06 is
   * intentionally faint — the backdrop is brand atmosphere, not a focal
   * element. Loading / splash surfaces can pass a higher value (0.12-0.18).
   */
  opacity?: number;
  /**
   * Scale multiplier so the ribbon bleeds past the viewport edges. Defaults
   * to 1.4 for a comfortable bleed that hides the perfect-circle silhouette.
   */
  scale?: number;
  /** Animation density. 'high' is the brand-canonical pose; lower for surfaces
   *  where the backdrop is decorative. */
  density?: 'high' | 'med' | 'low';
}

/**
 * Full-bleed brand backdrop — the same AnimatedLogo torus ribbon that
 * lives on the project nav and landing hero, scaled up + faded down to
 * sit behind every page surface. Mounted once at App root so the same
 * ribbon ticks across every view (one rAF clock for the whole app).
 *
 * Design intent: every surface in the studio shares the same ambient
 * brand motion in the background, so the user always sees Morpheus
 * Wire breathing around their work without it competing for attention.
 *
 * Performance: AnimatedLogo self-animates by mutating its <path d>
 * attribute inside an immortal throttled rAF loop — no React re-renders
 * per frame. A hidden tab pauses the clock; the loop itself never dies.
 * Surfaces that need to suppress it (e.g. video preview) can override
 * z-index or visibility from their own scope.
 */
export function BrandBackdrop({
  opacity = 0.06,
  scale = 1.4,
  density = 'high',
}: BrandBackdropProps) {
  return (
    <div
      className="mw-brand-backdrop"
      aria-hidden="true"
      style={{
        position: 'fixed',
        inset: 0,
        zIndex: 0,
        pointerEvents: 'none',
        overflow: 'hidden',
        display: 'grid',
        placeItems: 'center',
      }}
    >
      <div
        style={{
          width: '120vmin',
          height: '120vmin',
          opacity,
          transform: `scale(${scale})`,
          transformOrigin: 'center center',
          mixBlendMode: 'screen',
          filter: 'blur(0.5px)',
        }}
      >
        <AnimatedLogo density={density} glow perspective size="100%" />
      </div>
    </div>
  );
}
