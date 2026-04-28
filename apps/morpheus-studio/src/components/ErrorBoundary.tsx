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
            Morpheus Wire hit an unexpected error.
          </h1>
          <p style={{ fontSize: '14px', opacity: 0.8, marginBottom: '16px' }}>
            The studio has been kept alive so you can recover. Try reloading
            the page; if the error keeps happening, the message below will
            help us diagnose the cause.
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
 * Best-effort POST to the gateway's `/auth/telemetry` endpoint. That
 * endpoint already accepts arbitrary JSON payloads from the auth flows;
 * reusing it for client-side error reporting keeps us from having to
 * stand up a new route. Falls back to console-only if the network is
 * unreachable so error reporting never breaks the page further.
 */
export async function reportClientError(payload: ClientErrorPayload): Promise<void> {
  try {
    const body = JSON.stringify({
      event: `client_${payload.kind}`,
      message: payload.message.slice(0, 500),
      errorMessage: payload.message.slice(0, 500),
      context: {
        kind: payload.kind,
        stack: payload.stack ? payload.stack.slice(0, 4000) : null,
        componentStack: payload.componentStack ? payload.componentStack.slice(0, 2000) : null,
        source: payload.source ?? null,
        lineno: payload.lineno ?? null,
        colno: payload.colno ?? null,
        href: typeof window !== 'undefined' ? window.location.href : null,
        userAgent: typeof navigator !== 'undefined' ? navigator.userAgent.slice(0, 200) : null,
      },
    });
    await fetch('/auth/telemetry', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body,
      keepalive: true,
    });
  } catch {
    // Telemetry must never break the UX — swallow the network error.
  }
}
