import { AlertTriangle, Loader2, RefreshCw } from 'lucide-react';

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
//
//   <PageLoader variant="error" kicker="Morpheus" title="Couldn't load"
//               message={errorMessage} onRetry={() => retry()} />
//
// Uses the same visual language as AccessLoadingScreen (glass card,
// centered, subtle spinner) so every long-running transition in the
// app feels like the same idea.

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
  const isError = variant === 'error';
  return (
    <div className="page-loader" role="status" aria-live="polite" data-variant={variant}>
      <div className="page-loader-card glass-panel">
        <div className="page-loader-icon">
          {isError ? (
            <AlertTriangle size={22} aria-hidden />
          ) : (
            <Loader2 size={22} className="page-loader-spinner" aria-hidden />
          )}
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
        {isError && onRetry ? (
          <button type="button" className="page-loader-retry" onClick={onRetry}>
            <RefreshCw size={14} aria-hidden />
            <span>{retryLabel}</span>
          </button>
        ) : null}
      </div>
    </div>
  );
}
