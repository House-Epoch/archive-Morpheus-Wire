// Browser-side error capture for the Studio: uncaught errors and unhandled rejections go to the operator's log.
import { reportClientError } from './api';

let installed = false;

/** Installs the window listeners once per page. Reports only the message, the file and line, and the page path. */
export function installErrorCapture() {
  if (installed || typeof window === 'undefined') return;
  installed = true;
  window.addEventListener('error', e => {
    const file = e.filename ? e.filename.replace(window.location.origin, '') : '';
    void reportClientError({
      kind: 'page_error',
      message: e.message || (e.error instanceof Error ? e.error.message : 'Script error'),
      where: file ? `${file}:${e.lineno}:${e.colno}` : undefined,
      path: window.location.pathname,
    });
  });
  window.addEventListener('unhandledrejection', e => {
    const reason = e.reason;
    void reportClientError({
      kind: 'unhandled_rejection',
      message: reason instanceof Error ? reason.message : typeof reason === 'string' ? reason : 'Unhandled promise rejection',
      path: window.location.pathname,
    });
  });
}
