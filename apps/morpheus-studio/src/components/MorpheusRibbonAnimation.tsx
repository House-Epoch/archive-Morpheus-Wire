import { useEffect, useId, useMemo, useRef, type CSSProperties } from 'react';
import { useReducedMotion } from '../lib/reducedMotion';

const DEFAULT_ECHO_COUNT = 7;
const DEFAULT_WRAP_COUNT = 24;
const DEFAULT_STEPS_PER_WRAP = 90;
const TAU = Math.PI * 2;

interface EchoConfig {
  delay: number;
  distance: number;
}

export interface MorpheusRibbonAnimationProps {
  className?: string;
  auraClassName?: string;
  style?: CSSProperties;
  perspective?: boolean;
  showAura?: boolean;
  echoCount?: number;
  wrapCount?: number;
  stepsPerWrap?: number;
  baseOmega?: number;
  poseDelaySeconds?: number;
  sweepDurationSeconds?: number;
  echoPhaseStep?: number;
  ariaLabel?: string;
}

function buildEchoConfig(count: number): EchoConfig[] {
  return Array.from({ length: count }, (_, i) => {
    const sign = i % 2 === 0 ? -1 : 1;
    const step = Math.ceil((i + 1) / 2);
    return { delay: sign * step, distance: step };
  });
}

interface RibbonGeometry {
  x: Float64Array;
  yObj: Float64Array;
  zObj: Float64Array;
}

// The core curve is time-independent — only the closing Y/Z rotation moves
// per frame. Precompute it once per (wrapCount, stepsPerWrap) so a frame is a
// rotate-and-serialise pass rather than eight trig calls per point. This is
// the treatment MorpheusLogo.ribbonGeometry already had; this component draws
// TEN paths of 2161 points per frame and never got it, which cost ~6.7ms of
// main-thread JS per frame — 40% of a second at the uncapped 60fps it ran at.
const GEOMETRY_CACHE = new Map<string, RibbonGeometry>();

function ribbonGeometry(wrapCount: number, stepsPerWrap: number): RibbonGeometry {
  const key = `${wrapCount}:${stepsPerWrap}`;
  const cached = GEOMETRY_CACHE.get(key);
  if (cached) return cached;
  const total = wrapCount * stepsPerWrap;
  const x = new Float64Array(total + 1);
  const yObj = new Float64Array(total + 1);
  const zObj = new Float64Array(total + 1);
  for (let i = 0; i <= total; i++) {
    const v = (i / total) * TAU * wrapCount;
    const u = v;
    const xCore = 40 * Math.sin(u);
    const yCore = -15 * Math.cos(u) + 26 * Math.cos(3 * u) - 12 * Math.cos(2 * u);
    const zCore = 16 * Math.sin(2 * u);
    const delta = 0.35 * Math.sin(v / wrapCount);
    const cd = Math.cos(delta);
    const sd = Math.sin(delta);
    x[i] = xCore;
    yObj[i] = yCore * cd - zCore * sd;
    zObj[i] = yCore * sd + zCore * cd;
  }
  const geometry = { x, yObj, zObj };
  GEOMETRY_CACHE.set(key, geometry);
  return geometry;
}

function generateMorpheusRibbonPath(
  time: number,
  {
    perspective = true,
    wrapCount = DEFAULT_WRAP_COUNT,
    stepsPerWrap = DEFAULT_STEPS_PER_WRAP,
  }: {
    perspective?: boolean;
    wrapCount?: number;
    stepsPerWrap?: number;
  } = {},
): string {
  const geometry = ribbonGeometry(wrapCount, stepsPerWrap);
  const rot = time * 0.8;
  const cos = Math.cos(rot);
  const sin = Math.sin(rot);
  const count = geometry.x.length;
  const pts: string[] = new Array(count);
  for (let i = 0; i < count; i++) {
    let xProj = geometry.x[i];
    let yProj = geometry.yObj[i] * cos - geometry.zObj[i] * sin;
    if (perspective) {
      const zProj = geometry.yObj[i] * sin + geometry.zObj[i] * cos;
      const scale = 150 / (150 + zProj);
      xProj *= scale;
      yProj *= scale;
    }
    // 2dp on a 0-100 viewBox is already sub-pixel at any size this renders
    // at, and trims ~13% off a 34KB path string ten times a frame.
    pts[i] = `${(50 + xProj).toFixed(2)},${(50 + yProj).toFixed(2)}`;
  }
  return `M ${pts.join(' L ')} Z`;
}

export function MorpheusRibbonAnimation({
  className = 'mw-ribbon-animation',
  auraClassName = 'mw-ribbon-animation-aura',
  style,
  perspective = true,
  showAura = true,
  echoCount = DEFAULT_ECHO_COUNT,
  wrapCount = DEFAULT_WRAP_COUNT,
  stepsPerWrap = DEFAULT_STEPS_PER_WRAP,
  baseOmega = 0.8,
  poseDelaySeconds = 1.2,
  sweepDurationSeconds = 1.1,
  echoPhaseStep = 0.09,
  ariaLabel,
}: MorpheusRibbonAnimationProps) {
  const rootRef = useRef<HTMLDivElement | null>(null);
  const ribbonBaseRef = useRef<SVGPathElement | null>(null);
  const ribbonTraceRef = useRef<SVGPathElement | null>(null);
  const ribbonTrace2Ref = useRef<SVGPathElement | null>(null);
  const ribbonTraceGradRef = useRef<SVGLinearGradientElement | null>(null);
  const echoRefs = useRef<(SVGPathElement | null)[]>([]);
  const echoConfig = useMemo(() => buildEchoConfig(Math.max(0, echoCount)), [echoCount]);
  const reducedMotion = useReducedMotion();
  // Rendered as every path's `d` so the ribbon is drawn by the first paint.
  // Geometry used to arrive only from the rAF loop, which meant any moment the
  // loop was not running — first paint, a tab that mounted in the background,
  // the visibility gate below, reduced motion — rendered *nothing*. A blank
  // frame reads as a broken ribbon; a still one reads as a still one.
  const openingPose = useMemo(
    () => generateMorpheusRibbonPath(0, { perspective, wrapCount, stepsPerWrap }),
    [perspective, wrapCount, stepsPerWrap],
  );
  const instanceId = useId().replace(/:/g, '');
  const baseGradientId = `mwRibbonBase-${instanceId}`;
  const traceGradientId = `mwRibbonTrace-${instanceId}`;
  const glowFilterId = `mwRibbonGlow-${instanceId}`;
  const bloomFilterId = `mwRibbonBloom-${instanceId}`;

  useEffect(() => {
    let raf = 0;
    const t0 = performance.now();
    let phase = 0;
    let lastNow = performance.now();
    let poseT = 0;
    let armed = true;
    let delay = 0;
    let traceOpacity = 0;

    // Reduced motion: the paths already render `openingPose` from JSX, so
    // there is nothing to draw and nothing to animate.
    if (reducedMotion) return;

    const pathOptions = { perspective, wrapCount, stepsPerWrap };

    // Ten path rebuilds plus two Gaussian-blur filter passes is far too much
    // to run every vsync; 30fps is indistinguishable here and halves the bill.
    const FRAME_MS = 1000 / 30;
    let lastDraw = 0;
    let visible = true;

    const frame = (now: number) => {
      raf = requestAnimationFrame(frame);
      const dtReal = Math.min(0.05, (now - lastNow) / 1000);
      lastNow = now;
      // Scrolled out of view or tab in the background: keep the clock honest
      // (lastNow already advanced) but do no work.
      if (!visible || document.hidden) return;

      // --- Simulation: cheap, runs every tick so the pose timing stays true
      const speedFactor = 0.08 + Math.pow(Math.sin(phase), 2);
      phase += baseOmega * speedFactor * dtReal;

      const pmod = ((phase % TAU) + TAU) % TAU;
      const poseDist = Math.min(
        Math.abs(pmod - 0),
        Math.abs(pmod - Math.PI),
        Math.abs(pmod - TAU),
      );
      const nearPose = poseDist < 0.55;
      if (nearPose) {
        delay += dtReal;
        if (delay > poseDelaySeconds) {
          poseT = Math.min(1.25, poseT + dtReal / sweepDurationSeconds);
        }
        armed = false;
      } else if (!armed) {
        poseT = 0;
        delay = 0;
        armed = true;
      }

      const traceOn = nearPose ? 1 : 0;
      traceOpacity += (traceOn - traceOpacity) * Math.min(1, dtReal * 6);

      // --- Drawing: expensive, throttled
      if (now - lastDraw < FRAME_MS) return;
      lastDraw = now;

      const t = (now - t0) / 1000;
      const phaseToTime = baseOmega || 0.8;
      const ribbonTime = phase / phaseToTime;
      const d = generateMorpheusRibbonPath(ribbonTime, pathOptions);
      ribbonBaseRef.current?.setAttribute('d', d);
      ribbonTraceRef.current?.setAttribute('d', d);
      ribbonTrace2Ref.current?.setAttribute('d', d);

      const breath = 0.55 + 0.45 * Math.sin(phase * 2 - Math.PI / 2);
      const phaseStep = echoPhaseStep * breath;
      for (let i = 0; i < echoConfig.length; i++) {
        const cfg = echoConfig[i];
        const echoPath = echoRefs.current[i];
        if (!echoPath) continue;
        const echoPhase = phase + cfg.delay * phaseStep;
        const echoTime = echoPhase / phaseToTime;
        echoPath.setAttribute('d', generateMorpheusRibbonPath(echoTime, pathOptions));
        const dist = Math.abs(cfg.delay);
        const sw = (0.45 - dist * 0.04) * (0.75 + 0.35 * breath);
        echoPath.setAttribute('stroke-width', sw.toFixed(3));
      }

      const sx1 = -50 + poseT * 200;
      const sx2 = sx1 + 50;
      const sy1 = -50 + poseT * 200;
      const sy2 = sy1 + 50;
      const grad = ribbonTraceGradRef.current;
      if (grad) {
        grad.setAttribute('x1', String(sx1));
        grad.setAttribute('y1', String(sy1));
        grad.setAttribute('x2', String(sx2));
        grad.setAttribute('y2', String(sy2));
      }

      ribbonTraceRef.current?.setAttribute('opacity', (0.95 * traceOpacity).toFixed(3));
      ribbonTrace2Ref.current?.setAttribute('opacity', (0.55 * traceOpacity).toFixed(3));
      const t2 = ribbonTrace2Ref.current;
      if (t2) {
        t2.style.transform = `translate(${(Math.sin(t * 0.7) * 1.5).toFixed(3)}px, ${(
          Math.cos(t * 0.7) * 1.5
        ).toFixed(3)}px)`;
      }
    };

    // Off-screen loaders and landing heroes should not be burning the main
    // thread the studio needs — the ribbon is the heaviest thing on the page.
    const observer =
      typeof IntersectionObserver !== 'undefined' && rootRef.current
        ? new IntersectionObserver((entries) => {
            visible = entries.some((entry) => entry.isIntersecting);
          })
        : null;
    if (observer && rootRef.current) observer.observe(rootRef.current);

    raf = requestAnimationFrame(frame);
    return () => {
      cancelAnimationFrame(raf);
      observer?.disconnect();
    };
  }, [
    baseOmega,
    echoConfig,
    echoPhaseStep,
    perspective,
    poseDelaySeconds,
    reducedMotion,
    stepsPerWrap,
    sweepDurationSeconds,
    wrapCount,
  ]);

  return (
    <div ref={rootRef} className={className} style={style} aria-hidden={ariaLabel ? undefined : true} aria-label={ariaLabel}>
      {showAura ? <div className={auraClassName} aria-hidden /> : null}
      <svg viewBox="0 0 100 100" shapeRendering="geometricPrecision">
        <defs>
          <linearGradient id={baseGradientId} x1="0%" y1="50%" x2="100%" y2="50%" gradientUnits="userSpaceOnUse">
            <stop offset="0%" stopColor="#7B5CFF" stopOpacity={0.38} />
            <stop offset="100%" stopColor="#4DC9FF" stopOpacity={0.38} />
          </linearGradient>
          <linearGradient ref={ribbonTraceGradRef} id={traceGradientId} gradientUnits="userSpaceOnUse" x1="0" y1="0" x2="1" y2="0">
            <stop offset="0%" stopColor="#7B5CFF" stopOpacity={0} />
            <stop offset="45%" stopColor="#B3B5FF" stopOpacity={0.25} />
            <stop offset="50%" stopColor="#ffffff" stopOpacity={1} />
            <stop offset="55%" stopColor="#4DC9FF" stopOpacity={0.95} />
            <stop offset="100%" stopColor="#4DC9FF" stopOpacity={0} />
          </linearGradient>
          <filter id={glowFilterId} x="-20%" y="-20%" width="140%" height="140%">
            <feGaussianBlur stdDeviation="1.4" result="b" />
            <feMerge>
              <feMergeNode in="b" />
              <feMergeNode in="SourceGraphic" />
            </feMerge>
          </filter>
          <filter id={bloomFilterId} x="-30%" y="-30%" width="160%" height="160%">
            <feGaussianBlur stdDeviation="2.6" result="b" />
            <feMerge>
              <feMergeNode in="b" />
              <feMergeNode in="SourceGraphic" />
            </feMerge>
          </filter>
        </defs>
        <g style={{ mixBlendMode: 'screen' }}>
          <g>
            {echoConfig.map((cfg, i) => {
              const sw = 0.45 - cfg.distance * 0.04;
              const op = 0.42 - cfg.distance * 0.07;
              return (
                <path
                  key={i}
                  ref={(el) => {
                    echoRefs.current[i] = el;
                  }}
                  d={openingPose}
                  fill="none"
                  stroke={`url(#${baseGradientId})`}
                  strokeWidth={sw.toFixed(2)}
                  opacity={op.toFixed(2)}
                  strokeLinejoin="round"
                  strokeLinecap="round"
                  vectorEffect="non-scaling-stroke"
                  filter={`url(#${glowFilterId})`}
                />
              );
            })}
          </g>
          <path
            ref={ribbonBaseRef}
            d={openingPose}
            fill="none"
            stroke={`url(#${baseGradientId})`}
            strokeWidth={0.55}
            opacity={0.6}
            strokeLinejoin="round"
            strokeLinecap="round"
            filter={`url(#${glowFilterId})`}
            vectorEffect="non-scaling-stroke"
          />
          <path
            ref={ribbonTraceRef}
            d={openingPose}
            fill="none"
            stroke={`url(#${traceGradientId})`}
            strokeWidth={1.2}
            opacity={0.95}
            strokeLinejoin="round"
            strokeLinecap="round"
            filter={`url(#${bloomFilterId})`}
            vectorEffect="non-scaling-stroke"
          />
          <path
            ref={ribbonTrace2Ref}
            d={openingPose}
            fill="none"
            stroke={`url(#${traceGradientId})`}
            strokeWidth={0.8}
            opacity={0.55}
            strokeLinejoin="round"
            strokeLinecap="round"
            filter={`url(#${glowFilterId})`}
            vectorEffect="non-scaling-stroke"
          />
        </g>
      </svg>
    </div>
  );
}
