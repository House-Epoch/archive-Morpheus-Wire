import { useEffect, useMemo, useState } from 'react';
import { createPortal } from 'react-dom';
import { ChevronLeft } from 'lucide-react';
import { MorpheusRibbonAnimation } from './MorpheusRibbonAnimation';

// Boot / access loading screen — ported from the brand Loading.html.
// Renders an atmospheric night canvas with:
//   • a 3D toroidal ribbon at centre (echo "slinky" layers, pose-triggered
//     light sweep at the M/W poses, variable phase speed)
//   • a rotating headline that cycles title / snippet / tip items
//   • an ambient progress line + short user-facing status note
//
// The ribbon + light sweep live in MorpheusRibbonAnimation so the exact same
// brand motion can be reused in loaders, heroes, and logo slots.

interface LoadingScreenProps {
  // Kept for backward-compatible call sites. Loader headline copy is generic
  // by design and does not render caller-provided status, project, or path text.
  message?: string;
  // Caller-provided status ("Opening Project X" + detail) rendered in the
  // headline slot above the progress line, REPLACING the rotating generic
  // copy for the duration of the load. Unlike the rotating headline (which
  // injects HTML and stays generic by design), this renders as escaped
  // plain text, so it is the sanctioned slot for per-load status copy.
  statusNote?: string | { kicker?: string; title: string; detail?: string };
  headlineItems?: HeadlineItem[];
  compact?: boolean;
  showProgress?: boolean;
  bottomNote?: string;
  showBackButton?: boolean;
  onBack?: () => void;
  backLabel?: string;
  // Total expected duration in seconds for the ambient progress line. The
  // line fills to 100 % over this window. 34 s matches the loader's original
  // "warming the wire" arc. Only used when `progress` is not supplied.
  totalDurationSeconds?: number;
  // Controlled progress (0..1). When provided, the bar reflects this real
  // value (e.g. boot milestones: config → session → bootstrap) instead of
  // the ambient time-based fill — a fake bar that always advances to 100 %
  // masks a genuinely stuck load. Omit for indeterminate waits (lazy-chunk
  // Suspense fallbacks) where no real signal exists.
  progress?: number;
  // When a boot takes longer than expected, surface a recoverable retry
  // affordance instead of leaving the user staring at a bar that never
  // resolves. `onRetry` re-runs the stalled step.
  showSlowNotice?: boolean;
  onRetry?: () => void;
  slowNoticeText?: string;
}

type HeadlineKind = 'title' | 'snippet' | 'tip';
export interface HeadlineItem {
  kind: HeadlineKind;
  kicker?: string;
  text: string;
}

const HEADLINE_DEFAULT: HeadlineItem[] = [
  { kind: 'snippet', kicker: 'Start', text: 'Bring a <em>script</em>, outline, image, or clear scene.' },
  {
    kind: 'tip',
    kicker: 'First pass',
    text: 'Review the story shape before anything locks.',
  },
  { kind: 'snippet', kicker: 'Reference', text: 'Guide faces, places, wardrobe, mood, and texture.' },
  {
    kind: 'tip',
    kicker: 'Trust your eye',
    text: 'Approve what works. Regenerate what misses.',
  },
  { kind: 'snippet', kicker: 'Frames', text: 'Scan and refine every composed frame.' },
  {
    kind: 'tip',
    kicker: 'Control',
    text: 'Composition, action, and mood stay editable.',
  },
  { kind: 'snippet', kicker: 'Timeline', text: 'Shape pacing before the final render.' },
  {
    kind: 'tip',
    kicker: 'Prompt',
    text: 'Say it plainly: closer, warmer, stranger, quieter.',
  },
  { kind: 'snippet', kicker: 'Review', text: 'Follow the strongest image. Tune from there.' },
  {
    kind: 'tip',
    kicker: 'Make it yours',
    text: 'Stay faithful, push further, or dream wider.',
  },
  { kind: 'title', text: 'Bring a <em>script</em>. Leave with a production.' },
  {
    kind: 'tip',
    kicker: 'When it clicks',
    text: 'Share the film when the cut feels ready.',
  },
  {
    kind: 'tip',
    kicker: 'Credits',
    text: 'You only spend when you render.',
  },
];

export function LoadingScreen({
  statusNote,
  headlineItems,
  compact = false,
  showProgress = true,
  bottomNote = 'Dream · Connect · Create',
  showBackButton,
  onBack,
  backLabel = 'Back',
  totalDurationSeconds = 34,
  progress: controlledProgress,
  showSlowNotice = false,
  onRetry,
  slowNoticeText = 'This is taking longer than expected.',
}: LoadingScreenProps) {
  const isControlled = typeof controlledProgress === 'number';
  const status = typeof statusNote === 'string' ? { title: statusNote } : statusNote;
  // Keep loader copy generic: caller-provided status/project/path strings are
  // intentionally ignored, and the remaining safe items shuffle per mount.
  const headline = useMemo<HeadlineItem[]>(() => {
    const base = headlineItems && headlineItems.length > 0 ? headlineItems : HEADLINE_DEFAULT;
    return shuffleHeadlineItems(base);
  }, [headlineItems]);

  const [hlIdx, setHlIdx] = useState(0);
  const [progress, setProgress] = useState(0);
  const activeHeadlineIndex = headline.length > 0 ? hlIdx % headline.length : 0;

  // Rotating headline — title dwell is longer, tips the longest (they need
  // reading time). Snippets flick by fastest. Idle while a caller status
  // occupies the headline slot.
  useEffect(() => {
    if (statusNote) {
      return;
    }
    const item = headline[activeHeadlineIndex];
    const dwell = item.kind === 'title' ? 5200 : item.kind === 'snippet' ? 4200 : 6400;
    const timer = window.setTimeout(() => {
      setHlIdx((i) => (i + 1) % headline.length);
    }, dwell);
    return () => window.clearTimeout(timer);
  }, [activeHeadlineIndex, headline, statusNote]);

  // Ambient progress. The line fills over totalDurationSeconds then caps at
  // 100 %. Skipped entirely when the caller supplies a real `progress` value
  // — we don't want a time-based animation fighting the milestone signal.
  useEffect(() => {
    if (isControlled) {
      return;
    }
    const start = performance.now();
    let raf = 0;
    const tick = (now: number) => {
      const elapsed = (now - start) / 1000;
      const pct = Math.min(1, elapsed / totalDurationSeconds);
      setProgress(pct);
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [totalDurationSeconds, isControlled]);

  const shownProgress = isControlled
    ? Math.min(1, Math.max(0, controlledProgress as number))
    : progress;

  // Only show Back when the caller named a destination. The old default
  // (`history.back()` whenever the splash was full-bleed) reopened the
  // previous project from the history stack instead of the directory.
  const shouldShowBackButton = showBackButton ?? Boolean(onBack);
  const handleBack = () => {
    onBack?.();
  };

  const loader = (
    <section
      className={`mw-loader ${compact ? 'mw-loader-compact' : ''}`.trim()}
      data-morpheus-app-rendered="loading"
      aria-label="Loading Morpheus Wire"
      aria-live="polite"
    >
      {/* The faint full-bleed BrandBackdrop ribbon was removed —
          it competed with the centered featured ribbon for attention.
          Now the only animated brand element on this screen is the
          large hero ribbon below; the bg layers (vignette/grid/noise)
          stay so the night surface still has depth without a second
          breathing animation. */}
      <div className="mw-loader-bg-vignette" aria-hidden />
      <div className="mw-loader-bg-grid" aria-hidden />
      <div className="mw-loader-bg-noise" aria-hidden />

      {shouldShowBackButton ? (
        <button type="button" className="nav-back-btn mw-loader-back" onClick={handleBack} aria-label={backLabel}>
          <ChevronLeft size={18} aria-hidden />
          <span className="nav-back-text">{backLabel}</span>
        </button>
      ) : null}

      <div className="mw-loader-shell">
        <main className="mw-loader-stage">
          <MorpheusRibbonAnimation className="mw-loader-ribbon" auraClassName="mw-loader-ribbon-aura" />

          <div className="mw-loader-headline" aria-live="polite">
            {status ? (
              <div className="mw-loader-hl-item is-on" role="status">
                {status.kicker ? <div className="mw-loader-hl-kicker">{status.kicker}</div> : null}
                <p className="mw-loader-hl-line">{status.title}</p>
                {status.detail ? <p className="mw-loader-hl-line is-tip">{status.detail}</p> : null}
              </div>
            ) : (
              headline.map((item, i) => (
                <div
                  key={`${item.kind}-${i}-${item.text.slice(0, 24)}`}
                  className={`mw-loader-hl-item ${i === activeHeadlineIndex ? 'is-on' : ''}`}
                >
                  {item.kicker ? <div className="mw-loader-hl-kicker">{item.kicker}</div> : null}
                  <p
                    className={`mw-loader-hl-line ${item.kind === 'tip' ? 'is-tip' : ''}`}
                    dangerouslySetInnerHTML={{ __html: item.text }}
                  />
                </div>
              ))
            )}
          </div>

          {showProgress ? (
            <div className="mw-loader-progress" role="presentation">
              <div className="mw-loader-progress-fill" style={{ width: `${(shownProgress * 100).toFixed(1)}%` }} />
            </div>
          ) : null}

          {showSlowNotice ? (
            <div className="mw-loader-slow" role="status">
              <span className="mw-loader-slow-text">{slowNoticeText}</span>
              {onRetry ? (
                <button type="button" className="mw-loader-slow-retry" onClick={onRetry}>
                  Retry
                </button>
              ) : null}
            </div>
          ) : null}
        </main>

        <footer className="mw-loader-bottom">
          <div className="mw-loader-bottom-note">{bottomNote}</div>
          <div className="mw-loader-bottom-right">
            <span>
              <span className="mw-loader-bottom-dot" /> Guided project
            </span>
            <span>Open beta</span>
          </div>
        </footer>
      </div>
    </section>
  );

  return compact || typeof document === 'undefined' ? loader : createPortal(loader, document.body);
}

function shuffleHeadlineItems(items: HeadlineItem[]): HeadlineItem[] {
  const shuffled = [...items];
  for (let i = shuffled.length - 1; i > 0; i -= 1) {
    const j = Math.floor(Math.random() * (i + 1));
    [shuffled[i], shuffled[j]] = [shuffled[j], shuffled[i]];
  }
  return shuffled;
}
