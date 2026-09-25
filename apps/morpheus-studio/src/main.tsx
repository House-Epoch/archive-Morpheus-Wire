import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.tsx'
import { ErrorBoundary, reportClientError } from './components/ErrorBoundary'
import { Toaster } from './components/ui/sonner'
import { PackageSmokeStudio } from './components/PackageSmokeStudio'
import { DesktopApp } from './DesktopApp'

// Global handlers for the two classes of error that previously
// disappeared into the browser console with no user feedback and no
// server-side trace:
//
//   1. window.onerror — uncaught synchronous throws + script load
//      failures
//   2. unhandledrejection — fire-and-forget Promise rejections
//      (`void fetch(...).catch(...)` patterns that forget the catch)
//
// Both forward to the durable `/api/client-errors` sink the React
// ErrorBoundary uses, so every uncaught client error is queryable. The handlers are
// installed before React mounts so we catch errors during the initial
// render phase too.
if (typeof window !== 'undefined') {
  window.addEventListener('error', (event) => {
    const error = event.error instanceof Error ? event.error : null;
    void reportClientError({
      kind: 'window_error',
      message: error?.message ?? event.message ?? 'Unknown window error',
      stack: error?.stack ?? null,
      source: event.filename ?? null,
      lineno: event.lineno ?? null,
      colno: event.colno ?? null,
    });
  });
  window.addEventListener('unhandledrejection', (event) => {
    const reason = event.reason;
    const message =
      reason instanceof Error
        ? reason.message
        : typeof reason === 'string'
          ? reason
          : 'Unhandled promise rejection';
    const stack = reason instanceof Error ? reason.stack : null;
    void reportClientError({
      kind: 'unhandled_rejection',
      message,
      stack: stack ?? null,
    });
  });
}

// The package-smoke studio is a CI fixture; only a local surface may mount
// it (audit F-7: on production anyone could open it with ?package-smoke=1).
const isLocalSurface = /^(localhost|127\.0\.0\.1|\[::1\]|.+\.localhost)$/i.test(window.location.hostname);
const packageSmoke = isLocalSurface && new URL(window.location.href).searchParams.get('package-smoke') === '1';

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <ErrorBoundary>
      {window.morpheusDesktop ? <DesktopApp /> : packageSmoke ? <PackageSmokeStudio /> : <App />}
      {/* Toaster is mounted at the root so toast.error/.success calls
          from any component bubble up regardless of whether the
          component is inside an auth gate, modal, or workspace. */}
      <Toaster position="top-right" richColors closeButton />
    </ErrorBoundary>
  </StrictMode>,
)
