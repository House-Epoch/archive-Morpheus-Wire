// One fetch wrapper with a deadline for every Studio API client.
//
// Before 2026-09-04 only the auth wrapper had a timeout. A gateway replica
// that stalled on the event loop (docs/05-reports/2026-09-04 Production
// Audit.md, S-2/S-3, F-3) left every other request hanging for as long as
// the browser allowed — the workspace loader sat on its spinner, pollers
// piled requests behind the stuck one, and nothing ever surfaced an error
// the user could act on. A bounded request fails loudly instead.

export const DEFAULT_FETCH_TIMEOUT_MS = 30_000;
/** Uploads carry files; give them long enough for a slow link. */
export const UPLOAD_FETCH_TIMEOUT_MS = 180_000;

export class FetchTimeoutError extends Error {
  readonly timeoutMs: number;
  readonly url: string;

  constructor(url: string, timeoutMs: number) {
    super(`Request timed out after ${Math.round(timeoutMs / 1000)}s`);
    this.name = 'FetchTimeoutError';
    this.timeoutMs = timeoutMs;
    this.url = url;
  }
}

export function isFetchTimeoutError(error: unknown): error is FetchTimeoutError {
  return error instanceof FetchTimeoutError || (error instanceof Error && error.name === 'FetchTimeoutError');
}

function describeUrl(input: RequestInfo | URL): string {
  if (typeof input === 'string') return input;
  if (input instanceof URL) return input.toString();
  return input.url;
}

function defaultTimeoutFor(init: RequestInit | undefined): number {
  return typeof FormData !== 'undefined' && init?.body instanceof FormData
    ? UPLOAD_FETCH_TIMEOUT_MS
    : DEFAULT_FETCH_TIMEOUT_MS;
}

/**
 * `fetch` that rejects with `FetchTimeoutError` once `timeoutMs` elapses.
 * A caller-provided `init.signal` still aborts the request early and keeps
 * its own abort reason; only the deadline maps to the timeout error.
 */
export async function fetchWithTimeout(
  input: RequestInfo | URL,
  init?: RequestInit,
  timeoutMs: number = defaultTimeoutFor(init),
): Promise<Response> {
  const controller = new AbortController();
  const callerSignal = init?.signal ?? null;
  let timedOut = false;

  if (callerSignal?.aborted) {
    controller.abort(callerSignal.reason);
  }
  const onCallerAbort = () => controller.abort(callerSignal?.reason);
  callerSignal?.addEventListener('abort', onCallerAbort, { once: true });

  const timer = setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, timeoutMs);

  try {
    return await fetch(input, { ...init, signal: controller.signal });
  } catch (error) {
    if (timedOut) {
      throw new FetchTimeoutError(describeUrl(input), timeoutMs);
    }
    throw error;
  } finally {
    clearTimeout(timer);
    callerSignal?.removeEventListener('abort', onCallerAbort);
  }
}
