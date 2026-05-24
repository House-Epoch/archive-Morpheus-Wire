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
  // Optional override that replaces the first rotating-headline item. Used by
  // the access boot flow to display auth progress ("Verifying whitelist…")
  // while the rest of the cycle continues after the first dwell.
  message?: string;
  headlineItems?: HeadlineItem[];
  compact?: boolean;
  showProgress?: boolean;
  bottomNote?: string;
  showBackButton?: boolean;
  onBack?: () => void;
  backLabel?: string;
  // Total expected duration in seconds for the ambient progress line. The
  // line fills to 100 % over this window. 34 s matches the loader's original
  // "warming the wire" arc.
  totalDurationSeconds?: number;
}

type HeadlineKind = 'title' | 'snippet' | 'tip';
export interface HeadlineItem {
  kind: HeadlineKind;
  kicker?: string;
  text: string;
}

const HEADLINE_DEFAULT: HeadlineItem[] = [
  { kind: 'title', text: 'Dream it. <em>Prompt it.</em> See it.' },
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
    kicker: 'Private beta',
    text: 'Request access with a sample page.',
  },
];

export function LoadingScreen({
  message,
  headlineItems,
  compact = false,
  showProgress = true,
  bottomNote = 'Dream · Connect · Build',
  showBackButton,
  onBack,
  backLabel = 'Back',
  totalDurationSeconds = 34,
}: LoadingScreenProps) {
  // Build the headline cycle. If a `message` is provided, prepend it as the
  // first title so the dwell opens with the authentication context the caller
  // asked us to show — then fall through to the rotating tips.
  const headline = useMemo<HeadlineItem[]>(() => {
    const base = headlineItems && headlineItems.length > 0 ? headlineItems : HEADLINE_DEFAULT;
    if (!message) return base;
    return [{ kind: 'title', text: escapeHtml(message) }, ...base];
  }, [headlineItems, message]);

  const [hlIdx, setHlIdx] = useState(0);
  const [progress, setProgress] = useState(0);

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

  // Ambient progress. The line fills over totalDurationSeconds then caps at 100 %.
  useEffect(() => {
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
  }, [totalDurationSeconds]);

  const shouldShowBackButton = showBackButton ?? !compact;
  const handleBack = () => {
    if (onBack) {
      onBack();
      return;
    }
    if (window.history.length > 1) {
      window.history.back();
    }
  };

  const loader = (
    <section
      className={`mw-loader ${compact ? 'mw-loader-compact' : ''}`.trim()}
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

          {showProgress ? (
            <div className="mw-loader-progress" role="presentation">
              <div className="mw-loader-progress-fill" style={{ width: `${(progress * 100).toFixed(1)}%` }} />
            </div>
          ) : null}
        </main>

        <footer className="mw-loader-bottom">
          <div className="mw-loader-bottom-note">{bottomNote}</div>
          <div className="mw-loader-bottom-right">
            <span>
              <span className="mw-loader-bottom-dot" /> Guided build
            </span>
            <span>Private beta</span>
          </div>
        </footer>
      </div>
    </section>
  );

  return compact || typeof document === 'undefined' ? loader : createPortal(loader, document.body);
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
