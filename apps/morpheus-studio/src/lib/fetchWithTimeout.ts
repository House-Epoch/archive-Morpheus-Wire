// One fetch wrapper with a deadline for every Studio API client.
//
// Before 2026-09-04 only the auth wrapper had a timeout. A gateway replica
// that stalled on the event loop (docs/05-reports/2026-09-04 Production
// Audit.md, S-2/S-3, F-3) left every other request hanging for as long as
// the browser allowed — the workspace loader sat on its spinner, pollers
// piled requests behind the stuck one, and nothing ever surfaced an error
// the user could act on. A bounded request fails loudly instead.

import { assertCloudProjectSurface } from '../services/projectSurface';

export const DEFAULT_FETCH_TIMEOUT_MS = 30_000;
/** Uploads carry files; give them long enough for a slow link. */
export const UPLOAD_FETCH_TIMEOUT_MS = 180_000;
/**
 * A Morpheus chat turn runs the whole agent loop synchronously on the
 * runtime (LLM calls plus tool calls). Live on 2026-09-04 a plain turn took
 * 49 s server-side, so the 30 s default cut every reply off ("I could not
 * reach the Morpheus runtime: Request timed out after 30s") even though the
 * runtime finished and saved the answer. The gateway proxy puts no deadline
 * on this route; ten minutes covers a multi-tool turn.
 */
export const CHAT_FETCH_TIMEOUT_MS = 600_000;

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

/** Header the gateway reads as the client's correlation claim (it still mints its own id and logs both). */
export const CORRELATION_HEADER = 'x-correlation-id';

function newCorrelationClaim(): string {
  try {
    return crypto.randomUUID().replace(/-/g, '');
  } catch {
    return `${Date.now().toString(16)}${Math.random().toString(16).slice(2, 14)}`;
  }
}

/** The gateway's correlation id for a response, if it sent one. */
export function correlationIdOf(response: Pick<Response, 'headers'>): string | null {
  const value = response.headers.get(CORRELATION_HEADER);
  return value && value.trim() ? value.trim() : null;
}

/**
 * Append a short support reference to a server-fault message so the user
 * can quote it and an operator can find the exact request in the gateway
 * log (audit O-4). 4xx messages are left alone: they describe user state.
 */
export function withSupportRef(message: string, response: Pick<Response, 'headers' | 'status'>): string {
  if (response.status < 500) return message;
  const cid = correlationIdOf(response);
  if (!cid) return message;
  const ref = cid.slice(0, 8);
  return message.includes(ref) ? message : `${message} (ref ${ref})`;
}

/** Add the claim without changing the shape the caller passed (object, array or Headers). */
function withCorrelationClaim(headers: HeadersInit | undefined): HeadersInit {
  if (headers instanceof Headers) {
    const copy = new Headers(headers);
    if (!copy.has(CORRELATION_HEADER)) copy.set(CORRELATION_HEADER, newCorrelationClaim());
    return copy;
  }
  if (Array.isArray(headers)) {
    const present = headers.some(([name]) => name.toLowerCase() === CORRELATION_HEADER);
    return present ? headers : [...headers, [CORRELATION_HEADER, newCorrelationClaim()]];
  }
  const record: Record<string, string> = { ...(headers || {}) };
  const present = Object.keys(record).some((name) => name.toLowerCase() === CORRELATION_HEADER);
  if (!present) record[CORRELATION_HEADER] = newCorrelationClaim();
  return record;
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
  const assertStillCloud = assertCloudProjectSurface(describeUrl(input));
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

  const headers = withCorrelationClaim(init?.headers);

  try {
    const response = await fetch(input, { ...init, headers, signal: controller.signal });
    assertStillCloud();
    return response;
  } catch (error) {
    assertStillCloud();
    if (timedOut) {
      throw new FetchTimeoutError(describeUrl(input), timeoutMs);
    }
    throw error;
  } finally {
    clearTimeout(timer);
    callerSignal?.removeEventListener('abort', onCallerAbort);
  }
}
