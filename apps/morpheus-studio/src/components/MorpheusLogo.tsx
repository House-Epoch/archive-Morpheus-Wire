import { useEffect, useState } from 'react';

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
  time?: number;
  density?: Density;
  glow?: boolean;
  perspective?: boolean;
  includeText?: boolean;
  strokeMul?: number;
  size?: number | string;
}

// Animated toroidal ribbon logo — faithful to the brand file. `perspective`
// defaults to false (flat 2D projection). When `includeText` is true the
// wordmark + tagline render to the right of the icon and the SVG widens to
// fit.
export function AnimatedLogo({
  time = 0,
  density = 'high',
  glow = true,
  perspective = false,
  includeText = false,
  strokeMul = 1,
  size = 100,
}: AnimatedLogoProps) {
  const N = density === 'high' ? 24 : density === 'med' ? 16 : 10;
  const strokeWidth = (density === 'high' ? 0.5 : 0.4) * strokeMul;
  const opacity = density === 'high' ? 0.55 : 0.85;
  const stepsPerWrap = 60;
  const totalSteps = N * stepsPerWrap;
  const pts: string[] = [];

  for (let i = 0; i <= totalSteps; i++) {
    const v = (i / totalSteps) * 2 * Math.PI * N;
    const u = v;
    const X_core = 40 * Math.sin(u);
    const Y_core = -15 * Math.cos(u) + 26 * Math.cos(3 * u) - 12 * Math.cos(2 * u);
    const Z_core = 16 * Math.sin(2 * u);
    const sweep = Math.sin(v / N);
    const delta = 0.35 * sweep;
    const Y_obj = Y_core * Math.cos(delta) - Z_core * Math.sin(delta);
    const Z_obj = Y_core * Math.sin(delta) + Z_core * Math.cos(delta);
    const rot = time * 0.8;
    let Y_proj = Y_obj * Math.cos(rot) - Z_obj * Math.sin(rot);
    const Z_proj = Y_obj * Math.sin(rot) + Z_obj * Math.cos(rot);
    let X_proj = X_core;
    if (perspective) {
      const focalLength = 150;
      const scale = focalLength / (focalLength + Z_proj);
      X_proj *= scale;
      Y_proj *= scale;
    }
    pts.push(`${50 + X_proj},${50 + Y_proj}`);
  }

  const viewBoxWidth = includeText ? 380 : 100;
  const widthStyle =
    typeof size === 'number'
      ? includeText
        ? size * (380 / 100)
        : size
      : '100%';
  const heightStyle = typeof size === 'number' ? size : '100%';

  return (
    <svg
      viewBox={`0 0 ${viewBoxWidth} 100`}
      style={{ width: widthStyle, height: heightStyle, overflow: 'visible' }}
      xmlns="http://www.w3.org/2000/svg"
      aria-hidden={includeText ? undefined : true}
    >
      <defs>
        <linearGradient id="mwGrad" x1="0%" y1="50%" x2="100%" y2="50%">
          <stop offset="0%" stopColor={MW_COLORS.primary} />
          <stop offset="100%" stopColor={MW_COLORS.dream} />
        </linearGradient>
        {glow && (
          <filter id="mwGlow" x="-30%" y="-30%" width="160%" height="160%">
            <feGaussianBlur stdDeviation="1.5" result="b" />
            <feMerge>
              <feMergeNode in="b" />
              <feMergeNode in="SourceGraphic" />
            </feMerge>
          </filter>
        )}
      </defs>
      <g
        filter={glow ? 'url(#mwGlow)' : undefined}
        style={{ mixBlendMode: 'screen' }}
      >
        <path
          d={`M ${pts.join(' L ')} Z`}
          fill="none"
          stroke="url(#mwGrad)"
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
}

// Hook: requestAnimationFrame-driven clock in seconds. Pauses when `running`
// is false (still iterates rAF but doesn't bump state — keeps the effect
// subscription clean so consumers can toggle pause without remount).
export function useTime(running = true) {
  const [t, setT] = useState(0);
  useEffect(() => {
    let raf = 0;
    let last = performance.now();
    const loop = (now: number) => {
      const dt = (now - last) / 1000;
      last = now;
      if (running) setT((p) => p + dt);
      raf = requestAnimationFrame(loop);
    };
    raf = requestAnimationFrame(loop);
    return () => cancelAnimationFrame(raf);
  }, [running]);
  return t;
}

interface WordmarkProps {
  size?: number;
  density?: Density;
  glow?: boolean;
  tagline?: string;
}

// Icon + wordmark side-by-side. Used in the nav brand slot. Wordmark text is
// CSS-styled via .wordmark so the component stays layout-agnostic; tagline
// is optional and only renders when non-empty.
export function Wordmark({ size = 34, density = 'high', glow = true, tagline }: WordmarkProps) {
  const t = useTime(true);
  return (
    <div className="mw-wordmark">
      <div className="mw-wordmark-mark" style={{ width: size, height: size }}>
        <AnimatedLogo time={t} density={density} glow={glow} perspective={false} size={size} />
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
}
