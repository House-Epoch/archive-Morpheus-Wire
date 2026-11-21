// Ported by value from the desktop studio (morpheuswire-local-electron apps/morpheus-studio/src/components/studio/
// CoverStandIn.tsx); the corner mark is the current silhouette.
import React, { useEffect, useId, useMemo, useRef, useState, type CSSProperties } from 'react';
import { useReducedMotion } from './reducedMotion';
import mark from '../../brand/morpheus-mark-gradient.svg';
import { COVER_H, COVER_PALETTE, COVER_W, coverScene } from './coverScene';

/** Up to three short lines of a title, for SVG text (which does not wrap). */
function titleLines(title: string): string[] {
  const words = title.trim().split(/\s+/).filter(Boolean);
  const lines: string[] = [];
  for (const word of words) {
    const last = lines[lines.length - 1];
    if (last !== undefined && (last + ' ' + word).length <= 16) lines[lines.length - 1] = `${last} ${word}`;
    else lines.push(word);
  }
  return lines.length > 3 ? [...lines.slice(0, 2), `${lines.slice(2).join(' ').slice(0, 15)}…`] : lines;
}

const vars = (values: Record<string, string | number>) => values as CSSProperties;

/**
 * The cover a project shows until it has real cover art: a calm, slowly moving night in the
 * Morpheus palette, seeded by the project so each card is its own and never changes. Still
 * under reduced motion, and paused while off screen.
 */
export function CoverStandIn({ seed, title, className, still = false }: {
  seed: string; title?: string; className?: string; still?: boolean;
}) {
  const scene = useMemo(() => coverScene(seed), [seed]);
  const uid = `mwc${useId().replace(/[^a-zA-Z0-9]/g, '')}`;
  const reduced = useReducedMotion();
  const ref = useRef<SVGSVGElement>(null);
  const [onScreen, setOnScreen] = useState(true);
  const moving = !still && !reduced;

  useEffect(() => {
    const node = ref.current;
    if (!node || !moving || typeof IntersectionObserver === 'undefined') return;
    const observer = new IntersectionObserver(([entry]) => setOnScreen(entry.isIntersecting), { rootMargin: '160px' });
    observer.observe(node);
    return () => observer.disconnect();
  }, [moving]);

  const { night, star } = COVER_PALETTE;
  const lines = title ? titleLines(title) : [];
  const size = lines.some((l) => l.length > 12) ? 12.5 : 14;
  const classes = ['mw-cover-art', moving ? (onScreen ? '' : 'is-paused') : 'is-still', className ?? ''].filter(Boolean).join(' ');
  return (
    <svg ref={ref} className={classes} viewBox={`0 0 ${COVER_W} ${COVER_H}`} preserveAspectRatio="xMidYMid slice"
      aria-hidden="true" focusable="false" data-testid="cover-stand-in" data-family={scene.family}>
      <defs>
        <linearGradient id={`${uid}-sky`} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor={scene.sky[0]} />
          <stop offset={(scene.horizon / COVER_H).toFixed(3)} stopColor={scene.sky[1]} />
          <stop offset="1" stopColor={scene.sky[2]} />
        </linearGradient>
        <radialGradient id={`${uid}-afterglow`}>
          <stop offset="0" stopColor={scene.afterglow.color} stopOpacity="0.85" />
          <stop offset="0.4" stopColor={scene.ramp[1]} stopOpacity="0.28" />
          <stop offset="1" stopColor={scene.ramp[1]} stopOpacity="0" />
        </radialGradient>
        {scene.glows.map((g, i) => (
          <radialGradient key={i} id={`${uid}-glow${i}`}>
            <stop offset="0" stopColor={g.color} stopOpacity="0.9" />
            <stop offset="0.45" stopColor={g.color} stopOpacity="0.32" />
            <stop offset="1" stopColor={g.color} stopOpacity="0" />
          </radialGradient>
        ))}
        {/* The mark's ramp along every line; reflected so it repeats seamlessly every 200 units as the bands drift. */}
        <linearGradient id={`${uid}-ramp`} x1="0" y1="0" x2={COVER_W / 2} y2="0" gradientUnits="userSpaceOnUse" spreadMethod="reflect">
          <stop offset="0" stopColor={scene.ramp[0]} />
          <stop offset="0.5" stopColor={scene.ramp[1]} />
          <stop offset="1" stopColor={scene.ramp[2]} />
        </linearGradient>
        {/* Each band is lit along its crest and falls into the night below. */}
        {scene.bands.map((b, i) => (
          <linearGradient key={i} id={`${uid}-band${i}`} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stopColor={b.rim} />
            <stop offset="0.09" stopColor={b.fill} />
            <stop offset="1" stopColor={night} />
          </linearGradient>
        ))}
        <radialGradient id={`${uid}-moon`} cx="0.42" cy="0.38" r="0.7">
          <stop offset="0" stopColor="#FDFCFF" />
          <stop offset="0.6" stopColor={COVER_PALETTE.periwinkle} />
          <stop offset="1" stopColor={scene.ramp[0]} stopOpacity="0.85" />
        </radialGradient>
        <radialGradient id={`${uid}-halo`}>
          <stop offset="0" stopColor={COVER_PALETTE.periwinkle} stopOpacity="0.5" />
          <stop offset="0.35" stopColor={COVER_PALETTE.periwinkle} stopOpacity="0.14" />
          <stop offset="1" stopColor={COVER_PALETTE.periwinkle} stopOpacity="0" />
        </radialGradient>
        <radialGradient id={`${uid}-vignette`} cx="0.5" cy="0.42" r="0.78">
          <stop offset="0.55" stopColor={night} stopOpacity="0" />
          <stop offset="1" stopColor={night} stopOpacity="0.85" />
        </radialGradient>
        <linearGradient id={`${uid}-floor`} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0.62" stopColor={night} stopOpacity="0" />
          <stop offset="1" stopColor={night} stopOpacity="0.9" />
        </linearGradient>
      </defs>

      <rect width={COVER_W} height={COVER_H} fill={`url(#${uid}-sky)`} />
      <ellipse className="mw-breathe" cx={COVER_W / 2} cy={scene.horizon} rx={COVER_W * 0.85} ry={64} fill={`url(#${uid}-afterglow)`}
        opacity={scene.afterglow.opacity} />
      <g style={{ mixBlendMode: 'screen' }}>
        {scene.glows.map((g, i) => (
          <g key={i} className="mw-drift" style={vars({ '--mw-dx': `${g.dx}px`, '--mw-dy': `${g.dy}px`, animationDuration: `${g.dur}s`, animationDelay: `${g.delay}s` })}>
            <circle cx={g.cx} cy={g.cy} r={g.r} fill={`url(#${uid}-glow${i})`} opacity={g.opacity} />
          </g>
        ))}
      </g>
      <g fill={star}>
        {scene.stars.map((s, i) => (
          <circle key={i} cx={s.x} cy={s.y} r={s.r} opacity={s.opacity} className={s.twinkle ? 'mw-twinkle' : undefined}
            style={s.twinkle ? vars({ '--mw-o': s.opacity, animationDuration: `${s.twinkle}s`, animationDelay: `${s.delay}s` }) : undefined} />
        ))}
      </g>
      <g className="mw-flow" style={{ animationDuration: `${scene.ribbon.dur}s`, mixBlendMode: 'screen' }} opacity={scene.ribbon.opacity}
        fill="none" stroke={`url(#${uid}-ramp)`} strokeLinecap="round">
        {/* Soft light from stacked faint strokes (no blur filter: it would repaint on every frame). */}
        {[1, 0.78, 0.58, 0.4, 0.24, 0.12].map((w) => <path key={w} d={scene.ribbon.line} strokeWidth={scene.ribbon.width * w} opacity="0.055" />)}
        <path d={scene.ribbon.line} strokeWidth="1.2" opacity="0.85" />
        <path d={scene.ribbon.twin} strokeWidth="0.6" opacity="0.55" />
      </g>
      {scene.moon ? (
        <g>
          <circle className="mw-breathe" cx={scene.moon.cx} cy={scene.moon.cy} r={scene.moon.r * 4.4} fill={`url(#${uid}-halo)`} />
          <circle cx={scene.moon.cx} cy={scene.moon.cy} r={scene.moon.r} fill={`url(#${uid}-moon)`} opacity="0.92" />
        </g>
      ) : null}
      {scene.rings ? (
        <g transform={`translate(${scene.rings.cx} ${scene.rings.cy})`}>
          <circle className="mw-breathe" r={scene.rings.items[0].rx * 0.9} fill={`url(#${uid}-halo)`} />
          {scene.rings.items.map((ring, i) => (
            <g key={i} transform={`rotate(${ring.tilt})`} opacity={ring.opacity}>
              <ellipse rx={ring.rx} ry={ring.ry} fill="none" stroke={`url(#${uid}-ramp)`} strokeWidth="0.45" opacity="0.5" />
              <ellipse className={`mw-orbit${ring.reverse ? ' is-reverse' : ''}`} rx={ring.rx} ry={ring.ry} fill="none" pathLength={100}
                stroke={`url(#${uid}-ramp)`} strokeWidth="1.1" strokeLinecap="round" strokeDasharray="14 36" style={{ animationDuration: `${ring.dur}s` }} />
            </g>
          ))}
        </g>
      ) : null}
      {scene.bands.map((b, i) => (
        <g key={i} className="mw-flow" style={{ animationDuration: `${b.dur}s` }}>
          <path d={b.d} fill={`url(#${uid}-band${i})`} />
          <path d={b.line} fill="none" stroke={`url(#${uid}-ramp)`} strokeWidth="3" opacity={b.lineOpacity * 0.16} />
          <path d={b.line} fill="none" stroke={`url(#${uid}-ramp)`} strokeWidth={0.55 + i * 0.1} opacity={b.lineOpacity} />
        </g>
      ))}
      <rect width={COVER_W} height={COVER_H} fill={`url(#${uid}-floor)`} />
      <rect width={COVER_W} height={COVER_H} fill={`url(#${uid}-vignette)`} />
      <image href={mark} x={COVER_W / 2 - 7} y={13} width={14} height={14} opacity="0.55" />
      {lines.length ? (
        <text className="mw-cover-title" x={COVER_W / 2} y={COVER_H - 26 - (lines.length - 1) * size * 1.1} textAnchor="middle" fontSize={size}>
          {lines.map((line, i) => <tspan key={i} x={COVER_W / 2} dy={i ? size * 1.1 : 0}>{line}</tspan>)}
        </text>
      ) : null}
    </svg>
  );
}
