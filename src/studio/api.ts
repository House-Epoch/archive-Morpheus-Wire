// The Studio's calls to its operator (studio/server.mjs), as the signed-in person.
export type Service = 'sa' | 'mw' | 'sdk';
export type ToolResult = { content?: { type: string; text?: string }[]; structuredContent?: Record<string, unknown>; isError?: boolean; _meta?: Record<string, unknown> };

/** The header that carries a call's trace id; the operator echoes it and logs every event under it. */
export const TRACE_HEADER = 'x-morpheus-trace';

/** A trace id for one call: 't' for a chat send, 'r' for every other call, then 16 random hex digits. */
export function newTrace(prefix: 't' | 'r' = 'r'): string {
  const bytes = crypto.getRandomValues(new Uint8Array(8));
  return prefix + '_' + Array.from(bytes, b => b.toString(16).padStart(2, '0')).join('');
}
/** A chat send is the one POST /chat (its stream); everything else is an 'r' trace. */
const traceKind = (path: string, method = 'GET') => method.toUpperCase() === 'POST' && path.split('?')[0] === '/chat' ? 't' : 'r';

/** A failed call to the Studio: the server's message, its status, its ref (E-…) when it gave one, and the trace it ran under. */
export class StudioError extends Error {
  readonly status: number;
  readonly ref: string | undefined;
  readonly trace: string;
  constructor(message: string, detail: { status?: number; ref?: string; trace: string }) {
    super(message);
    this.name = 'StudioError';
    this.status = detail.status ?? 0;
    this.ref = detail.ref;
    this.trace = detail.trace;
  }
}
/** The ref code of a failed Studio call, or null. */
export const refOf = (e: unknown): string | null => (e instanceof StudioError && e.ref ? e.ref : null);

const auth = (token: string) => ({ Authorization: 'Bearer ' + token });

export type ClientErrorKind = 'page_error' | 'unhandled_rejection' | 'fetch_failed' | 'render_error';
export type ClientErrorEntry = { kind: ClientErrorKind; message?: string; where?: string; path?: string; status?: number; trace?: string; ref?: string; project?: string };

let reportToken: string | undefined;
/** The person's token for the error log (sent as the bearer when present); set it whenever the session changes. */
export function setReportToken(token: string | undefined) { reportToken = token || undefined; }
let reportProject: string | undefined;
/** The open project, so page errors land in that project's debug view; set it whenever the open project changes. */
export function setReportProject(project: string | null | undefined) { reportProject = project || undefined; }

const REPORT_WINDOW_MS = 60000;
const REPORT_MAX = 20;
const reportTimes: number[] = [];
// Nothing secret or content-bearing goes out: bearer strings and JWT-shaped values are masked, the text is capped.
const scrub = (s: string, max = 500) => s.replace(/Bearer\s+\S+/gi, 'Bearer [redacted]').replace(/eyJ[\w-]+\.[\w-]+\.[\w-]+/g, '[redacted]').slice(0, max);

/**
 * Sends one client error to the operator's log and resolves to its ref, or null when it was not sent (throttled,
 * offline or refused). Never throws and never reports its own failure.
 */
export async function reportClientError(entry: ClientErrorEntry, token: string | undefined = reportToken): Promise<string | null> {
  try {
    const now = Date.now();
    while (reportTimes.length && now - reportTimes[0] > REPORT_WINDOW_MS) reportTimes.shift();
    if (reportTimes.length >= REPORT_MAX) return null;
    reportTimes.push(now);
    const body: ClientErrorEntry = { ...(reportProject ? { project: reportProject } : {}), ...entry };
    if (body.message !== undefined) body.message = scrub(String(body.message));
    if (body.where !== undefined) body.where = scrub(String(body.where), 200);
    if (body.path !== undefined) body.path = scrub(body.path.split('?')[0], 200);
    const headers: Record<string, string> = { 'Content-Type': 'application/json', [TRACE_HEADER]: newTrace('r') };
    if (token) headers.Authorization = 'Bearer ' + token;
    const r = await fetch('/studio-api/client-log', { method: 'POST', headers, body: JSON.stringify(body), keepalive: true, cache: 'no-store' });
    const out = await r.json().catch(() => ({})) as { ref?: unknown };
    return typeof out.ref === 'string' ? out.ref : null;
  } catch {
    return null;
  }
}

/** The API path (after /studio-api) without its query string: the part of a URL that is safe to log. */
const apiPath = (url: string) => url.replace(/^\/studio-api/, '').split('?')[0];
/** A failed call is reported when the network failed, the server broke (5xx) or the answer carries a ref; never a 401. */
function reportFailure(url: string, status: number, trace: string, ref?: string) {
  if (status === 401 || !(status === 0 || status >= 500 || ref)) return;
  const q = /[?&]project=([^&]+)/.exec(url) ?? /\/projects\/([^/?]+)/.exec(url);
  let project: string | undefined;
  try { project = q ? decodeURIComponent(q[1]) : undefined; } catch { project = undefined; }
  void reportClientError({ kind: 'fetch_failed', path: '/studio-api' + apiPath(url), status, trace, ref, project });
}

/**
 * Reads a server-sent event stream. With idleMs, a stream that goes silent that long (no bytes at all, keep-alives
 * included) is treated as dead and the call throws, so the caller can reconnect; a proxy can hold a dead stream open.
 * reportFailures: false leaves failure reporting to the caller (the graph stream does its own).
 */
export async function readEvents(url: string, init: RequestInit & { token: string; idleMs?: number; reportFailures?: boolean }, onEvent: (event: string, data: unknown) => void, signal: AbortSignal) {
  const { idleMs, token, reportFailures = true, ...rest } = init;
  const local = new AbortController();
  const stop = () => local.abort();
  signal.addEventListener('abort', stop);
  let idle: ReturnType<typeof setTimeout> | undefined;
  const touch = () => { if (!idleMs) return; clearTimeout(idle); idle = setTimeout(stop, idleMs); };
  try {
    touch();
    return await readFrames(url, { ...rest, token }, onEvent, local.signal, touch, reportFailures);
  } catch (error) {
    if (local.signal.aborted && !signal.aborted) throw Error('The live view went quiet; reconnecting.');
    throw error;
  } finally { clearTimeout(idle); signal.removeEventListener('abort', stop); }
}

async function readFrames(url: string, init: RequestInit & { token: string }, onEvent: (event: string, data: unknown) => void, signal: AbortSignal, touch: () => void, reportFailures: boolean) {
  const { token, ...rest } = init;
  const trace = newTrace(traceKind(apiPath(url), rest.method));
  let r: Response;
  try {
    r = await fetch(url, { ...rest, headers: { ...(rest.headers || {}), ...auth(token), [TRACE_HEADER]: trace }, signal, cache: 'no-store' });
  } catch (err) {
    if (signal.aborted) throw err;
    if (reportFailures) reportFailure(url, 0, trace);
    throw new StudioError('Could not reach the Studio server.', { trace });
  }
  if (!r.ok || !r.body) {
    const body = await r.json().catch(() => ({})) as { error?: string; ref?: string };
    const ref = typeof body.ref === 'string' ? body.ref : undefined;
    if (reportFailures) reportFailure(url, r.status, trace, ref);
    throw new StudioError(body.error || 'The stream did not open.', { status: r.status, ref, trace });
  }
  const reader = r.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  for (;;) {
    const { done, value } = await reader.read();
    if (done) return;
    touch();
    buffer += decoder.decode(value, { stream: true });
    let end;
    while ((end = buffer.indexOf('\n\n')) >= 0) {
      const frame = buffer.slice(0, end);
      buffer = buffer.slice(end + 2);
      const lines = frame.split('\n');
      const event = lines.find(l => l.startsWith('event:'))?.slice(6).trim();
      const data = lines.filter(l => l.startsWith('data:')).map(l => l.slice(5).trimStart()).join('\n');
      if (event && data) onEvent(event, JSON.parse(data));
    }
  }
}

export type StudioProject = { project_id: string; name: string; source_name: string; cover_media_id: string | null; archived: boolean; added_rank?: number; created_at?: string | null; opened_at?: string | null };
export type ChatTool = { id: string; name: string; state: 'ok' | 'failed'; text?: string; structured?: Record<string, unknown> | null };
export type ChatSegment = { text: string; tools?: undefined } | { tools: string[]; text?: undefined };
/** An uploaded chat file (POST /studio-api/attachments); the id is what the chat call sends. */
export type ChatFile = { id: string; name: string; type: string; size: number; kind: string };
export type ChatMessage = { role: 'user' | 'assistant'; content: string; tools: ChatTool[]; segments?: ChatSegment[]; attachment?: { name: string; words: number }; files?: ChatFile[] };

/** Calls one of a service's own tools; a tool-level error becomes a thrown Error with the service's message. */
export async function callTool<T = Record<string, unknown>>(token: string, service: Service, name: string, args: Record<string, unknown> = {}) {
  const body = await studioCall<ToolResult>(token, '/call', { method: 'POST', body: JSON.stringify({ service, name, args }) }, 'The Studio service did not answer.');
  if (body.isError) throw Error(body.content?.map(c => c.text).join(' ') || 'The tool failed.');
  return { data: (body.structuredContent ?? {}) as T, meta: body._meta ?? {}, text: body.content?.map(c => c.text ?? '').join('\n') ?? '' };
}

/** A JSON call to the Studio's own API as the signed-in person; a failed answer throws a StudioError with its message and ref. */
export async function studio<T>(token: string, path: string, init: RequestInit = {}): Promise<T> {
  return studioCall<T>(token, path, init, 'The Studio did not answer.');
}

/** studio() with the message to use when a failed answer carries none. */
export async function studioCall<T>(token: string, path: string, init: RequestInit, fallback: string): Promise<T> {
  const trace = newTrace(traceKind(path, init.method));
  const headers: Record<string, string> = { ...auth(token), [TRACE_HEADER]: trace };
  if (init.body !== undefined) headers['Content-Type'] = 'application/json';
  const url = '/studio-api' + path;
  let r: Response;
  try {
    r = await fetch(url, { ...init, headers: { ...headers, ...(init.headers as Record<string, string> | undefined) }, cache: 'no-store' });
  } catch (err) {
    if (init.signal?.aborted) throw err;
    reportFailure(url, 0, trace);
    throw new StudioError('Could not reach the Studio server.', { trace });
  }
  const body = await r.json().catch(() => ({})) as { error?: string; ref?: string } & Record<string, unknown>;
  const ref = typeof body.ref === 'string' ? body.ref : undefined;
  if (!r.ok) {
    reportFailure(url, r.status, trace, ref);
    throw new StudioError(body.error || fallback, { status: r.status, ref, trace });
  }
  return body as T;
}
