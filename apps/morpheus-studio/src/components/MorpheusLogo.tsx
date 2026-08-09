import { memo, useEffect, useId, useMemo, useRef } from 'react';
import { useReducedMotion } from '../lib/reducedMotion';

export const MW_COLORS = {
  primary: '#7B5CFF',
  dream: '#4DC9FF',
  ethereal: '#B3B5FF',
  night: '#0B0E14',
  slate: '#151B25',
  cloud: '#F4F6FA',
  magenta: '#FF5CA7',
} as const;

type Density = 'high' | 'med' | 'low';

interface AnimatedLogoProps {
  /** Initial rotation phase in seconds (also the static pose when `animate` is false). */
  time?: number;
  density?: Density;
  glow?: boolean;
  perspective?: boolean;
  includeText?: boolean;
  strokeMul?: number;
  size?: number | string;
  /** Self-drive the rotation. Default true. */
  animate?: boolean;
}

interface RibbonGeometry {
  x: Float64Array;
  yObj: Float64Array;
  zObj: Float64Array;
}

// The ribbon's core curve is time-independent — only the final Y/Z rotation
// changes per frame. Precompute it once per density so each animation frame
// is a single rotate-and-serialize pass instead of a full re-derivation.
const GEOMETRY_CACHE = new Map<Density, RibbonGeometry>();

function ribbonGeometry(density: Density): RibbonGeometry {
  const cached = GEOMETRY_CACHE.get(density);
  if (cached) return cached;
  const N = density === 'high' ? 24 : density === 'med' ? 16 : 10;
  const stepsPerWrap = 60;
  const totalSteps = N * stepsPerWrap;
  const x = new Float64Array(totalSteps + 1);
  const yObj = new Float64Array(totalSteps + 1);
  const zObj = new Float64Array(totalSteps + 1);
  for (let i = 0; i <= totalSteps; i++) {
    const v = (i / totalSteps) * 2 * Math.PI * N;
    const u = v;
    const X_core = 40 * Math.sin(u);
    const Y_core = -15 * Math.cos(u) + 26 * Math.cos(3 * u) - 12 * Math.cos(2 * u);
    const Z_core = 16 * Math.sin(2 * u);
    const sweep = Math.sin(v / N);
    const delta = 0.35 * sweep;
    x[i] = X_core;
    yObj[i] = Y_core * Math.cos(delta) - Z_core * Math.sin(delta);
    zObj[i] = Y_core * Math.sin(delta) + Z_core * Math.cos(delta);
  }
  const geometry = { x, yObj, zObj };
  GEOMETRY_CACHE.set(density, geometry);
  return geometry;
}

function ribbonPath(geometry: RibbonGeometry, time: number, perspective: boolean): string {
  const rot = time * 0.8;
  const cos = Math.cos(rot);
  const sin = Math.sin(rot);
  const parts: string[] = new Array(geometry.x.length);
  for (let i = 0; i < geometry.x.length; i++) {
    let X_proj = geometry.x[i];
    let Y_proj = geometry.yObj[i] * cos - geometry.zObj[i] * sin;
    if (perspective) {
      const Z_proj = geometry.yObj[i] * sin + geometry.zObj[i] * cos;
      const scale = 150 / (150 + Z_proj);
      X_proj *= scale;
      Y_proj *= scale;
    }
    parts[i] = `${(50 + X_proj).toFixed(2)},${(50 + Y_proj).toFixed(2)}`;
  }
  return `M ${parts.join(' L ')} Z`;
}

// Animated toroidal ribbon logo — faithful to the brand file. `perspective`
// defaults to false (flat 2D projection). When `includeText` is true the
// wordmark + tagline render to the right of the icon and the SVG widens to
// fit.
//
// Animation model: the rotation is driven OUTSIDE React by mutating the
// <path d> attribute in a requestAnimationFrame loop (throttled to ~30fps,
// paused while the tab is hidden or the logo is scrolled out of view). The
// previous implementation ticked a 60fps setState through React, which
// re-rendered the whole subtree every frame — on busy pages (admin console,
// recharts dashboards) the render queue saturated and the ribbon froze.
export const AnimatedLogo = memo(function AnimatedLogo({
  time = 0,
  density = 'high',
  glow = true,
  perspective = false,
  includeText = false,
  strokeMul = 1,
  size = 100,
  animate = true,
}: AnimatedLogoProps) {
  const pathRef = useRef<SVGPathElement | null>(null);
  const svgRef = useRef<SVGSVGElement | null>(null);
  const reducedMotion = useReducedMotion();

  const strokeWidth = (density === 'high' ? 0.5 : 0.4) * strokeMul;
  const opacity = density === 'high' ? 0.55 : 0.85;

  useEffect(() => {
    if (!animate || reducedMotion) return;
    const path = pathRef.current;
    const svg = svgRef.current;
    if (!path || !svg) return;

    const geometry = ribbonGeometry(density);
    let raf = 0;
    let running = true;
    let visible = true;
    let last = performance.now();
    let clock = time;
    let lastDraw = 0;
    const FRAME_MS = 1000 / 30;
    // The browser stops firing rAF entirely while the tab is backgrounded or
    // the window is occluded, so the first frame after the user comes back
    // carries the whole gap as its delta. Advancing `clock` by that raw value
    // teleported the ribbon to an unrelated rotation — the "it broke" jump.
    // Cap the step so a resume looks like a resume.
    const MAX_STEP_S = 0.05;

    const loop = (now: number) => {
      raf = requestAnimationFrame(loop);
      const dt = Math.min(MAX_STEP_S, (now - last) / 1000);
      last = now;
      if (!running || !visible || document.hidden) return;
      clock += dt;
      if (now - lastDraw < FRAME_MS) return;
      lastDraw = now;
      path.setAttribute('d', ribbonPath(geometry, clock, perspective));
    };

    const observer = typeof IntersectionObserver !== 'undefined'
      ? new IntersectionObserver((entries) => {
          visible = entries.some((entry) => entry.isIntersecting);
        })
      : null;
    observer?.observe(svg);

    raf = requestAnimationFrame(loop);
    return () => {
      running = false;
      cancelAnimationFrame(raf);
      observer?.disconnect();
    };
  }, [animate, density, perspective, reducedMotion, time]);

  const viewBoxWidth = includeText ? 380 : 100;
  const widthStyle =
    typeof size === 'number'
      ? includeText
        ? size * (380 / 100)
        : size
      : '100%';
  const heightStyle = typeof size === 'number' ? size : '100%';
  const instanceId = useId().replace(/:/g, '');
  const gradientId = `mwGrad-${instanceId}`;
  const glowId = `mwGlow-${instanceId}`;
  // Navigation subscribes to the whole store, so it re-renders on every
  // worker poll. Without this memo each of those renders rebuilt the opening
  // pose — 1441 points into a ~20KB string — only for React to discard it,
  // since the rAF loop owns `d` from mount onwards.
  const initialPath = useMemo(
    () => ribbonPath(ribbonGeometry(density), time, perspective),
    [density, time, perspective],
  );

  return (
    <svg
      ref={svgRef}
      viewBox={`0 0 ${viewBoxWidth} 100`}
      style={{ width: widthStyle, height: heightStyle, overflow: 'visible' }}
      xmlns="http://www.w3.org/2000/svg"
      aria-hidden={includeText ? undefined : true}
    >
      <defs>
        <linearGradient id={gradientId} x1="0%" y1="50%" x2="100%" y2="50%">
          <stop offset="0%" stopColor={MW_COLORS.primary} />
          <stop offset="100%" stopColor={MW_COLORS.dream} />
        </linearGradient>
        {glow && (
          <filter id={glowId} x="-30%" y="-30%" width="160%" height="160%">
            <feGaussianBlur stdDeviation="1.5" result="b" />
            <feMerge>
              <feMergeNode in="b" />
              <feMergeNode in="SourceGraphic" />
            </feMerge>
          </filter>
        )}
      </defs>
      <g
        filter={glow ? `url(#${glowId})` : undefined}
        style={{ mixBlendMode: 'screen' }}
      >
        <path
          ref={pathRef}
          d={initialPath}
          fill="none"
          stroke={`url(#${gradientId})`}
          strokeWidth={strokeWidth}
          opacity={opacity}
          strokeLinejoin="round"
        />
      </g>
      {includeText && (
        <g style={{ fontFamily: "'Poppins', 'Manrope', sans-serif" }} transform="translate(110, 0)">
          <text y="58" fontSize="28" fill={MW_COLORS.cloud} fontWeight={500}>
            Morpheus
            <tspan fontWeight={300}>Wire</tspan>
            <tspan fill={MW_COLORS.primary} fontWeight={600}>.io</tspan>
          </text>
          <text y="78" fontSize="8" fill={MW_COLORS.primary} fontWeight={600} letterSpacing={4.5}>
            DREAM. CONNECT. BUILD.
          </text>
        </g>
      )}
    </svg>
  );
});

interface WordmarkProps {
  size?: number;
  density?: Density;
  glow?: boolean;
  tagline?: string;
}

// Icon + wordmark side-by-side. Used in the nav brand slot. Wordmark text is
// CSS-styled via .wordmark so the component stays layout-agnostic; tagline
// is optional and only renders when non-empty. The icon self-animates (see
// AnimatedLogo) so this component never re-renders for motion.
export const Wordmark = memo(function Wordmark({ size = 34, density = 'high', glow = true, tagline }: WordmarkProps) {
  return (
    <div className="mw-wordmark">
      <div className="mw-wordmark-mark" style={{ width: size, height: size }}>
        <AnimatedLogo density={density} glow={glow} perspective={false} size={size} />
      </div>
      <div className="mw-wordmark-copy">
        <div className="mw-wordmark-name">
          Morpheus<em>Wire</em>
          <span className="mw-wordmark-tld">.io</span>
        </div>
        {tagline ? <div className="mw-wordmark-tagline">{tagline}</div> : null}
      </div>
    </div>
  );
})
