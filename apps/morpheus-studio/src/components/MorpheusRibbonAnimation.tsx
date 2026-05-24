import { useEffect, useId, useMemo, useRef, type CSSProperties } from 'react';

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

export function generateMorpheusRibbonPath(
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
  const total = wrapCount * stepsPerWrap;
  const pts: string[] = [];
  for (let i = 0; i <= total; i++) {
    const v = (i / total) * 2 * Math.PI * wrapCount;
    const u = v;
    const xCore = 40 * Math.sin(u);
    const yCore = -15 * Math.cos(u) + 26 * Math.cos(3 * u) - 12 * Math.cos(2 * u);
    const zCore = 16 * Math.sin(2 * u);
    const sweep = Math.sin(v / wrapCount);
    const delta = 0.35 * sweep;
    const yObj = yCore * Math.cos(delta) - zCore * Math.sin(delta);
    const zObj = yCore * Math.sin(delta) + zCore * Math.cos(delta);
    const rot = time * 0.8;
    let yProj = yObj * Math.cos(rot) - zObj * Math.sin(rot);
    const zProj = yObj * Math.sin(rot) + zObj * Math.cos(rot);
    let xProj = xCore;
    if (perspective) {
      const focalLength = 150;
      const scale = focalLength / (focalLength + zProj);
      xProj *= scale;
      yProj *= scale;
    }
    pts.push(`${(50 + xProj).toFixed(3)},${(50 + yProj).toFixed(3)}`);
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
  const ribbonBaseRef = useRef<SVGPathElement | null>(null);
  const ribbonTraceRef = useRef<SVGPathElement | null>(null);
  const ribbonTrace2Ref = useRef<SVGPathElement | null>(null);
  const ribbonTraceGradRef = useRef<SVGLinearGradientElement | null>(null);
  const echoRefs = useRef<(SVGPathElement | null)[]>([]);
  const echoConfig = useMemo(() => buildEchoConfig(Math.max(0, echoCount)), [echoCount]);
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

    const pathOptions = { perspective, wrapCount, stepsPerWrap };
    const frame = (now: number) => {
      const dtReal = Math.min(0.05, (now - lastNow) / 1000);
      lastNow = now;
      const speedFactor = 0.08 + Math.pow(Math.sin(phase), 2);
      phase += baseOmega * speedFactor * dtReal;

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

      const traceOn = nearPose ? 1 : 0;
      traceOpacity += (traceOn - traceOpacity) * Math.min(1, dtReal * 6);
      ribbonTraceRef.current?.setAttribute('opacity', (0.95 * traceOpacity).toFixed(3));
      ribbonTrace2Ref.current?.setAttribute('opacity', (0.55 * traceOpacity).toFixed(3));
      const t2 = ribbonTrace2Ref.current;
      if (t2) {
        t2.style.transform = `translate(${(Math.sin(t * 0.7) * 1.5).toFixed(3)}px, ${(
          Math.cos(t * 0.7) * 1.5
        ).toFixed(3)}px)`;
      }

      raf = requestAnimationFrame(frame);
    };
    raf = requestAnimationFrame(frame);
    return () => cancelAnimationFrame(raf);
  }, [
    baseOmega,
    echoConfig,
    echoPhaseStep,
    perspective,
    poseDelaySeconds,
    stepsPerWrap,
    sweepDurationSeconds,
    wrapCount,
  ]);

  return (
    <div className={className} style={style} aria-hidden={ariaLabel ? undefined : true} aria-label={ariaLabel}>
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
