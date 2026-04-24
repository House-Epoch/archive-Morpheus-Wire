import { useEffect, useMemo, useRef, useState } from 'react';

// Boot / access loading screen — ported from the brand Loading.html.
// Renders an atmospheric night canvas with:
//   • a 3D toroidal ribbon at centre (echo "slinky" layers, pose-triggered
//     light sweep at the M/W poses, variable phase speed)
//   • a rotating headline that cycles title / snippet / tip items
//   • an ambient progress line + latency ticker
//
// The ribbon + light sweep is driven by an imperative rAF loop that mutates
// path `d` attrs and gradient coords directly, matching the original HTML's
// perf profile. React only renders the static SVG shell once. The rotating
// headline + progress bar use React state (~4 updates/sec is cheap).

interface LoadingScreenProps {
  // Optional override that replaces the first rotating-headline item. Used by
  // the access boot flow to display auth progress ("Verifying whitelist…")
  // while the rest of the cycle continues after the first dwell.
  message?: string;
  // Visible latency / build marker. Defaults to the production host so the
  // screen looks grounded even in dev.
  hostLabel?: string;
  // Total expected duration in seconds for the ambient progress line. The
  // line fills to 100 % over this window. 34 s matches the loader's original
  // "warming the wire" arc.
  totalDurationSeconds?: number;
}

type HeadlineKind = 'title' | 'snippet' | 'tip';
interface HeadlineItem {
  kind: HeadlineKind;
  kicker?: string;
  text: string;
}

const HEADLINE_DEFAULT: HeadlineItem[] = [
  { kind: 'title', text: 'Dream. <em>Connect.</em> Build.' },
  { kind: 'snippet', kicker: 'Upload', text: 'Drop in a <em>script</em>, treatment, outline, or reference pack.' },
  {
    kind: 'tip',
    kicker: 'Step 01',
    text: 'Morpheus ingests pages, dialogue, scene headings, and visual references before it draws.',
  },
  { kind: 'snippet', kicker: 'Extract', text: 'The agent reads the material end to end and builds a structured brief.' },
  {
    kind: 'tip',
    kicker: 'Step 02',
    text: 'Cast, locations, scenes, and beats become a production map you can audit.',
  },
  { kind: 'snippet', kicker: 'Reference', text: 'Characters and settings render as a reference pack for approval.' },
  {
    kind: 'tip',
    kicker: 'Step 03',
    text: 'Approve the takes that match your vision; regenerate what does not.',
  },
  { kind: 'snippet', kicker: 'Storyboard', text: 'Approved references become shot-by-shot boards: framing, action, mood.' },
  {
    kind: 'tip',
    kicker: 'Step 04',
    text: 'Reorder panels and re-render any frame in place without leaving the studio.',
  },
  { kind: 'snippet', kicker: 'Timeline', text: 'Panels land on a timeline with pacing and story beats preserved.' },
  {
    kind: 'tip',
    kicker: 'Step 05',
    text: 'Trim, rearrange, and preview the cut while the build keeps its context.',
  },
  { kind: 'title', text: 'Bring a <em>script</em>. Leave with a production.' },
  {
    kind: 'tip',
    kicker: 'Export',
    text: 'Render the final video, a PDF lookbook for the pitch, or hand the project to production untouched.',
  },
  {
    kind: 'tip',
    kicker: 'Private beta',
    text: 'Request access with a sample page. Invitations usually follow within a week.',
  },
];

const ECHO_COUNT = 7;
const TAU = Math.PI * 2;

// Shared ribbon path formula. Mirrors the torus+fold parametrisation used
// by AnimatedLogo and the original Loading.html script — see MorpheusLogo
// for the same math at lower density.
function generatePath(time: number, perspective = true): string {
  const N = 24;
  const stepsPerWrap = 90;
  const total = N * stepsPerWrap;
  const pts: string[] = [];
  for (let i = 0; i <= total; i++) {
    const v = (i / total) * 2 * Math.PI * N;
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
      const f = 150;
      const s = f / (f + Z_proj);
      X_proj *= s;
      Y_proj *= s;
    }
    pts.push(`${(50 + X_proj).toFixed(3)},${(50 + Y_proj).toFixed(3)}`);
  }
  return `M ${pts.join(' L ')} Z`;
}

// Echo slinky config — every echo leads or trails the primary phase by
// `delay × step` radians, so the bundle fans out and pulls back on breath.
const ECHO_CONFIG = Array.from({ length: ECHO_COUNT }, (_, i) => {
  const sign = i % 2 === 0 ? -1 : 1;
  const step = Math.ceil((i + 1) / 2);
  return { delay: sign * step, distance: step };
});

export function LoadingScreen({
  message,
  hostLabel = 'morpheuswire.io',
  totalDurationSeconds = 34,
}: LoadingScreenProps) {
  // Build the headline cycle. If a `message` is provided, prepend it as the
  // first title so the dwell opens with the authentication context the caller
  // asked us to show — then fall through to the rotating tips.
  const headline = useMemo<HeadlineItem[]>(() => {
    if (!message) return HEADLINE_DEFAULT;
    return [{ kind: 'title', text: escapeHtml(message) }, ...HEADLINE_DEFAULT];
  }, [message]);

  const [hlIdx, setHlIdx] = useState(0);
  const [progress, setProgress] = useState(0);
  const [latencyMs, setLatencyMs] = useState(38);

  const ribbonBaseRef = useRef<SVGPathElement | null>(null);
  const ribbonTraceRef = useRef<SVGPathElement | null>(null);
  const ribbonTrace2Ref = useRef<SVGPathElement | null>(null);
  const ribbonTraceGradRef = useRef<SVGLinearGradientElement | null>(null);
  const markPathRef = useRef<SVGPathElement | null>(null);
  const echoRefs = useRef<(SVGPathElement | null)[]>([]);

  // Imperative rAF loop — path data changes up to 60× per second; routing
  // this through React state would trigger a reconcile per frame for
  // ~15 000 path points and stutter on mid-tier GPUs.
  useEffect(() => {
    let raf = 0;
    const t0 = performance.now();
    let phase = 0;
    let lastNow = performance.now();
    let poseT = 0;
    let armed = true;
    let delay = 0;
    let traceOpacity = 0;

    const frame = (now: number) => {
      const dtReal = Math.min(0.05, (now - lastNow) / 1000);
      lastNow = now;
      // Variable phase speed: dwells on the M (phase≈0) / W (phase≈π) poses,
      // accelerates through the mid-transit.
      const baseOmega = 0.8;
      const speedFactor = 0.08 + Math.pow(Math.sin(phase), 2);
      phase += baseOmega * speedFactor * dtReal;

      const t = (now - t0) / 1000;
      const ribbonTime = phase / 0.8;
      const d = generatePath(ribbonTime);
      ribbonBaseRef.current?.setAttribute('d', d);
      ribbonTraceRef.current?.setAttribute('d', d);
      ribbonTrace2Ref.current?.setAttribute('d', d);
      markPathRef.current?.setAttribute('d', generatePath(ribbonTime * 0.8));

      // Echo slinky: each echo phase-shifts from the primary, and the
      // shift scales with a slow sine "breath" so the bundle expands/
      // contracts in sync with the rotation dwell.
      const breath = 0.55 + 0.45 * Math.sin(phase * 2 - Math.PI / 2);
      const phaseStep = 0.09 * breath;
      for (let i = 0; i < ECHO_CONFIG.length; i++) {
        const cfg = ECHO_CONFIG[i];
        const echoPath = echoRefs.current[i];
        if (!echoPath) continue;
        const echoPhase = phase + cfg.delay * phaseStep;
        const echoTime = echoPhase / 0.8;
        echoPath.setAttribute('d', generatePath(echoTime));
        const dist = Math.abs(cfg.delay);
        const sw = (0.45 - dist * 0.04) * (0.75 + 0.35 * breath);
        echoPath.setAttribute('stroke-width', sw.toFixed(3));
      }

      // Pose-triggered light sweep: arm when near the M/W pose, delay
      // slightly past arrival so the sweep feels like a held breath, then
      // walk a bright gradient across the ribbon. Fade traces in/out with
      // the pose proximity so the colour pulse isn't perpetual.
      const pmod = ((phase % TAU) + TAU) % TAU;
      const poseDist = Math.min(
        Math.abs(pmod - 0),
        Math.abs(pmod - Math.PI),
        Math.abs(pmod - TAU),
      );
      const nearPose = poseDist < 0.55;
      if (nearPose) {
        delay += dtReal;
        if (delay > 1.2) {
          poseT = Math.min(1.25, poseT + dtReal / 1.1);
        }
        armed = false;
      } else if (!armed) {
        poseT = 0;
        delay = 0;
        armed = true;
      }
      const sweepP = poseT;
      const sx1 = -50 + sweepP * 200;
      const sx2 = sx1 + 50;
      const sy1 = -50 + sweepP * 200;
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
  }, []);

  // Rotating headline — title dwell is longer, tips the longest (they need
  // reading time). Snippets flick by fastest.
  useEffect(() => {
    const item = headline[hlIdx];
    const dwell = item.kind === 'title' ? 5200 : item.kind === 'snippet' ? 4200 : 6400;
    const timer = window.setTimeout(() => {
      setHlIdx((i) => (i + 1) % headline.length);
    }, dwell);
    return () => window.clearTimeout(timer);
  }, [hlIdx, headline]);

  // Ambient progress + latency ticker. The progress line fills over
  // totalDurationSeconds then caps at 100 %; latency is a cosmetic wiggle so
  // the "lat XXms" pill feels alive while the real network work lands.
  useEffect(() => {
    const start = performance.now();
    let raf = 0;
    const tick = (now: number) => {
      const elapsed = (now - start) / 1000;
      const pct = Math.min(1, elapsed / totalDurationSeconds);
      setProgress(pct);
      setLatencyMs(32 + Math.round(Math.sin(elapsed * 2) * 6 + Math.random() * 3));
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [totalDurationSeconds]);

  return (
    <section className="mw-loader" aria-label="Loading Morpheus Wire" aria-live="polite">
      <div className="mw-loader-bg-vignette" aria-hidden />
      <div className="mw-loader-bg-grid" aria-hidden />
      <div className="mw-loader-bg-noise" aria-hidden />

      <div className="mw-loader-shell">
        <header className="mw-loader-topbar">
          <div className="mw-loader-mark">
            <svg
              width={24}
              height={24}
              viewBox="0 0 100 100"
              shapeRendering="geometricPrecision"
              style={{ overflow: 'visible' }}
            >
              <defs>
                <linearGradient id="mwLoaderMarkGrad" x1="0%" y1="50%" x2="100%" y2="50%">
                  <stop offset="0%" stopColor="#7B5CFF" />
                  <stop offset="100%" stopColor="#4DC9FF" />
                </linearGradient>
              </defs>
              <g style={{ mixBlendMode: 'screen' }}>
                <path
                  ref={markPathRef}
                  fill="none"
                  stroke="url(#mwLoaderMarkGrad)"
                  strokeWidth={0.5}
                  opacity={0.7}
                  strokeLinejoin="round"
                />
              </g>
            </svg>
            <span className="mw-loader-mark-word">
              <span className="mw-loader-mark-bold">Morpheus</span>
              <span className="mw-loader-mark-thin">Wire</span>
              <span className="mw-loader-mark-tld">.io</span>
            </span>
          </div>
          <div className="mw-loader-build">
            <span className="mw-loader-build-dot" />
            <span>{hostLabel}</span>
          </div>
        </header>

        <main className="mw-loader-stage">
          <div className="mw-loader-ribbon">
            <div className="mw-loader-ribbon-aura" aria-hidden />
            <svg viewBox="0 0 100 100" shapeRendering="geometricPrecision">
              <defs>
                <linearGradient id="mwLoaderRibbonBase" x1="0%" y1="50%" x2="100%" y2="50%" gradientUnits="userSpaceOnUse">
                  <stop offset="0%" stopColor="#7B5CFF" stopOpacity={0.38} />
                  <stop offset="100%" stopColor="#4DC9FF" stopOpacity={0.38} />
                </linearGradient>
                <linearGradient ref={ribbonTraceGradRef} id="mwLoaderRibbonTrace" gradientUnits="userSpaceOnUse" x1="0" y1="0" x2="1" y2="0">
                  <stop offset="0%" stopColor="#7B5CFF" stopOpacity={0} />
                  <stop offset="45%" stopColor="#B3B5FF" stopOpacity={0.25} />
                  <stop offset="50%" stopColor="#ffffff" stopOpacity={1} />
                  <stop offset="55%" stopColor="#4DC9FF" stopOpacity={0.95} />
                  <stop offset="100%" stopColor="#4DC9FF" stopOpacity={0} />
                </linearGradient>
                <filter id="mwLoaderRibbonGlow" x="-20%" y="-20%" width="140%" height="140%">
                  <feGaussianBlur stdDeviation="1.4" result="b" />
                  <feMerge>
                    <feMergeNode in="b" />
                    <feMergeNode in="SourceGraphic" />
                  </feMerge>
                </filter>
                <filter id="mwLoaderRibbonBloom" x="-30%" y="-30%" width="160%" height="160%">
                  <feGaussianBlur stdDeviation="2.6" result="b" />
                  <feMerge>
                    <feMergeNode in="b" />
                    <feMergeNode in="SourceGraphic" />
                  </feMerge>
                </filter>
              </defs>
              <g style={{ mixBlendMode: 'screen' }}>
                <g>
                  {ECHO_CONFIG.map((cfg, i) => {
                    const sw = 0.45 - cfg.distance * 0.04;
                    const op = 0.42 - cfg.distance * 0.07;
                    return (
                      <path
                        key={i}
                        ref={(el) => {
                          echoRefs.current[i] = el;
                        }}
                        fill="none"
                        stroke="url(#mwLoaderRibbonBase)"
                        strokeWidth={sw.toFixed(2)}
                        opacity={op.toFixed(2)}
                        strokeLinejoin="round"
                        strokeLinecap="round"
                        vectorEffect="non-scaling-stroke"
                        filter="url(#mwLoaderRibbonGlow)"
                      />
                    );
                  })}
                </g>
                <path
                  ref={ribbonBaseRef}
                  fill="none"
                  stroke="url(#mwLoaderRibbonBase)"
                  strokeWidth={0.55}
                  opacity={0.6}
                  strokeLinejoin="round"
                  strokeLinecap="round"
                  filter="url(#mwLoaderRibbonGlow)"
                  vectorEffect="non-scaling-stroke"
                />
                <path
                  ref={ribbonTraceRef}
                  fill="none"
                  stroke="url(#mwLoaderRibbonTrace)"
                  strokeWidth={1.2}
                  opacity={0.95}
                  strokeLinejoin="round"
                  strokeLinecap="round"
                  filter="url(#mwLoaderRibbonBloom)"
                  vectorEffect="non-scaling-stroke"
                />
                <path
                  ref={ribbonTrace2Ref}
                  fill="none"
                  stroke="url(#mwLoaderRibbonTrace)"
                  strokeWidth={0.8}
                  opacity={0.55}
                  strokeLinejoin="round"
                  strokeLinecap="round"
                  filter="url(#mwLoaderRibbonGlow)"
                  vectorEffect="non-scaling-stroke"
                />
              </g>
            </svg>
          </div>

          <div className="mw-loader-headline" aria-live="polite">
            {headline.map((item, i) => (
              <div
                key={`${item.kind}-${i}-${item.text.slice(0, 24)}`}
                className={`mw-loader-hl-item ${i === hlIdx ? 'is-on' : ''}`}
              >
                {item.kicker ? <div className="mw-loader-hl-kicker">{item.kicker}</div> : null}
                <p
                  className={`mw-loader-hl-line ${item.kind === 'tip' ? 'is-tip' : ''}`}
                  dangerouslySetInnerHTML={{ __html: item.text }}
                />
              </div>
            ))}
          </div>

          <div className="mw-loader-progress" role="presentation">
            <div className="mw-loader-progress-fill" style={{ width: `${(progress * 100).toFixed(1)}%` }} />
          </div>
        </main>

        <footer className="mw-loader-bottom">
          <div className="mw-loader-bottom-note">Dream · Connect · Build</div>
          <div className="mw-loader-bottom-right">
            <span>
              <span className="mw-loader-bottom-dot" /> lat {latencyMs}ms
            </span>
            <span>v4.2.11</span>
          </div>
        </footer>
      </div>
    </section>
  );
}

// `message` is formatted with <em> tags in the default data, but values that
// come from the caller (auth state text) should be treated as plain strings.
function escapeHtml(s: string): string {
  return s
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}
