import { AlertTriangle, RefreshCw } from 'lucide-react';
import { LoadingScreen } from './LoadingScreen';

// Standard loading + error surface for in-app page transitions.
//
// Project open can take 20-60 s on cold backends while the runtime
// container spawns and the scaffold hydrate pulls from Supabase. The
// workspace components render immediately on currentProject change —
// without a placeholder they were mounting empty DetailPanel /
// AgentChat / TimelineBar shells, which looked frozen.
//
// Variants:
//   <PageLoader kicker="Morpheus" title="Opening your project"
//               message="Spinning up the runtime and hydrating from Supabase." />
//     → delegates to LoadingScreen (branded toroidal ribbon splash)
//
//   <PageLoader variant="error" kicker="Morpheus" title="Couldn't load"
//               message={errorMessage} onRetry={() => retry()} />
//     → compact glass card with retry button
//
// The loading variant is full-bleed (covers the workspace chrome) so
// the user sees the same brand splash whether they're booting the
// studio, opening a project, or waiting for a cold-start hydrate.
// hintLines are appended to the rotating headline cycle so "Retry N
// — runtime still waking up" shows up with the warm tips.

interface PageLoaderProps {
  kicker?: string;
  title: string;
  message?: string;
  variant?: 'loading' | 'error';
  onRetry?: () => void;
  retryLabel?: string;
  hintLines?: string[];
}

export function PageLoader({
  kicker,
  title,
  message,
  variant = 'loading',
  onRetry,
  retryLabel = 'Retry',
  hintLines,
}: PageLoaderProps) {
  if (variant === 'loading') {
    // Build the message shown as the first headline item in the
    // LoadingScreen's rotating cycle. Project-open callers pass
    // project name via title + hint lines for retry context —
    // compose them into one short sentence instead of stacking.
    const composed = [title, message ?? null, ...(hintLines ?? [])]
      .filter(Boolean)
      .join(' · ');
    return <LoadingScreen message={composed || title} />;
  }
  return (
    <div className="page-loader" role="status" aria-live="polite" data-variant={variant}>
      <div className="page-loader-card glass-panel">
        <div className="page-loader-icon">
          <AlertTriangle size={22} aria-hidden />
        </div>
        {kicker ? <p className="page-loader-kicker">{kicker}</p> : null}
        <h2 className="page-loader-title">{title}</h2>
        {message ? <p className="page-loader-message">{message}</p> : null}
        {hintLines && hintLines.length > 0 ? (
          <ul className="page-loader-hints">
            {hintLines.map((hint) => (
              <li key={hint}>{hint}</li>
            ))}
          </ul>
        ) : null}
        {onRetry ? (
          <button type="button" className="page-loader-retry" onClick={onRetry}>
            <RefreshCw size={14} aria-hidden />
            <span>{retryLabel}</span>
          </button>
        ) : null}
      </div>
    </div>
  );
}
