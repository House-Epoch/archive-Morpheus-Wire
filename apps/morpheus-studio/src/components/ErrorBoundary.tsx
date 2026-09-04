import { getClientBuild, getClientUserId } from '../lib/clientIdentity';
import { Component, type ErrorInfo, type ReactNode } from 'react';

interface ErrorBoundaryProps {
  children: ReactNode;
}

interface ErrorBoundaryState {
  error: Error | null;
  errorInfo: ErrorInfo | null;
}

/**
 * Top-level React error boundary that catches render-phase exceptions
 * anywhere in the tree. Without this, an uncaught render error
 * white-screens the entire app with zero user feedback (the bundle is
 * still loaded, but `<App />` is replaced by an empty root in
 * production). The boundary keeps the page alive, surfaces the failure
 * to the user with a recovery action, and forwards the error to the
 * server-side telemetry sink so the failure is queryable in the
 * `screenwire_pipeline_events` table.
 */
/**
 * A failed `React.lazy` dynamic import (stale chunk 404 after a rolling
 * deploy) rejects permanently in the module cache — "Try again" re-renders
 * the same rejected import and can never succeed. Detect it so the UI can
 * steer the user to the only fix: a reload that picks up the new bundle.
 */
export function isStaleChunkError(error: Error): boolean {
  const message = `${error.name} ${error.message}`;
  return /ChunkLoadError|Failed to fetch dynamically imported module|Importing a module script failed|error loading dynamically imported module/i.test(
    message,
  );
}

/**
 * A stale chunk is not the user's problem to solve: the only fix is a reload,
 * so do it for them, once. The guard is per tab (sessionStorage) and expires,
 * so a genuinely broken deploy still ends on the explanatory screen instead
 * of a reload loop, and the next deploy can auto-recover again.
 */
const STALE_CHUNK_RELOAD_KEY = 'mw:stale-chunk-reload-at';
const STALE_CHUNK_RELOAD_WINDOW_MS = 60_000;

export function shouldAutoReloadForStaleChunk(now: number = Date.now()): boolean {
  try {
    const raw = window.sessionStorage.getItem(STALE_CHUNK_RELOAD_KEY);
    const last = raw ? Number(raw) : Number.NaN;
    if (Number.isFinite(last) && now - last < STALE_CHUNK_RELOAD_WINDOW_MS) {
      return false;
    }
    window.sessionStorage.setItem(STALE_CHUNK_RELOAD_KEY, String(now));
    return true;
  } catch {
    // Storage unavailable (private mode, blocked): never loop, show the screen.
    return false;
  }
}

export class ErrorBoundary extends Component<ErrorBoundaryProps, ErrorBoundaryState> {
  state: ErrorBoundaryState = { error: null, errorInfo: null };

  static getDerivedStateFromError(error: Error): Partial<ErrorBoundaryState> {
    return { error };
  }

  componentDidCatch(error: Error, errorInfo: ErrorInfo): void {
    this.setState({ errorInfo });
    // Forward to console for local-dev visibility plus the telemetry
    // endpoint so the failure lands in screenwire_pipeline_events with
    // the full component stack.
    console.error('[ErrorBoundary] React render error:', error, errorInfo);
    void reportClientError({
      kind: 'react_render',
      message: error.message,
      stack: error.stack ?? null,
      componentStack: errorInfo.componentStack ?? null,
    });
    // Live 2026-09-04 04:05: five "Failed to fetch dynamically imported
    // module" reports in one minute, one per rolling deploy, each a user
    // staring at a "new version available" screen. Reload once, silently.
    if (isStaleChunkError(error) && shouldAutoReloadForStaleChunk()) {
      window.location.reload();
    }
  }

  handleReset = (): void => {
    this.setState({ error: null, errorInfo: null });
  };

  handleReload = (): void => {
    window.location.reload();
  };

  render(): ReactNode {
    if (!this.state.error) {
      return this.props.children;
    }
    const staleChunk = isStaleChunkError(this.state.error);
    return (
      <div
        role="alert"
        style={{
          minHeight: '100vh',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          padding: '32px',
          background: 'var(--background, #0B0E14)',
          color: 'var(--foreground, #E5E7EB)',
          fontFamily: 'system-ui, sans-serif',
        }}
      >
        <div style={{ maxWidth: '560px', width: '100%' }}>
          <h1 style={{ fontSize: '20px', fontWeight: 600, marginBottom: '8px' }}>
            {staleChunk
              ? 'A new version of Morpheus Wire is available.'
              : 'Morpheus Wire hit an unexpected error.'}
          </h1>
          <p style={{ fontSize: '14px', opacity: 0.8, marginBottom: '16px' }}>
            {staleChunk
              ? 'The studio was updated while this tab was open, so part of the app could not load. Reload the page to pick up the new version.'
              : 'The studio has been kept alive so you can recover. Try reloading the page; if the error keeps happening, the message below will help us diagnose the cause.'}
          </p>
          <pre
            style={{
              background: 'rgba(255, 255, 255, 0.04)',
              border: '1px solid rgba(255, 255, 255, 0.08)',
              borderRadius: '8px',
              padding: '12px 16px',
              fontSize: '12px',
              overflowX: 'auto',
              marginBottom: '16px',
              whiteSpace: 'pre-wrap',
            }}
          >
            {this.state.error.message}
          </pre>
          <div style={{ display: 'flex', gap: '8px' }}>
            <button
              type="button"
              onClick={this.handleReload}
              style={{
                padding: '8px 16px',
                borderRadius: '6px',
                border: 'none',
                background: 'var(--accent, #4DC9FF)',
                color: '#0B0E14',
                fontWeight: 600,
                cursor: 'pointer',
              }}
            >
              Reload page
            </button>
            {!staleChunk && (
              <button
                type="button"
                onClick={this.handleReset}
                style={{
                  padding: '8px 16px',
                  borderRadius: '6px',
                  border: '1px solid rgba(255, 255, 255, 0.12)',
                  background: 'transparent',
                  color: 'inherit',
                  cursor: 'pointer',
                }}
              >
                Try again
              </button>
            )}
          </div>
        </div>
      </div>
    );
  }
}

interface ClientErrorPayload {
  kind: 'react_render' | 'window_error' | 'unhandled_rejection';
  message: string;
  stack?: string | null;
  componentStack?: string | null;
  source?: string | null;
  lineno?: number | null;
  colno?: number | null;
}

/**
 * Best-effort POST to the gateway's durable client-error sink. Falls back
 * to console-only if the network is unreachable so reporting cannot make
 * the original UI failure worse.
 */
export async function reportClientError(payload: ClientErrorPayload): Promise<void> {
  try {
    const body = JSON.stringify({
      error_message: payload.message.slice(0, 2000),
      error_stack: payload.stack ? payload.stack.slice(0, 10000) : null,
      component_stack: payload.componentStack ? payload.componentStack.slice(0, 5000) : null,
      url: typeof window !== 'undefined' ? window.location.href : null,
      user_id: getClientUserId(),
      metadata: {
        build: getClientBuild(),
        kind: payload.kind,
        source: payload.source ?? null,
        lineno: payload.lineno ?? null,
        colno: payload.colno ?? null,
      },
    });
    await fetch('/api/client-errors', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body,
      keepalive: true,
    });
  } catch {
    // Telemetry must never break the UX — swallow the network error.
  }
}
