// The Studio's calls to its operator (studio/server.mjs), as the signed-in person.
export type Service = 'sa' | 'mw' | 'sdk';
export type ToolResult = { content?: { type: string; text?: string }[]; structuredContent?: Record<string, unknown>; isError?: boolean; _meta?: Record<string, unknown> };

const auth = (token: string) => ({ Authorization: 'Bearer ' + token });

/** The Studio's API is not on this site: it answered with something other than its own JSON (the SPA shell) or said so. */
export class StudioUnavailable extends Error {
  readonly code = 'studio_unavailable';
  constructor() { super('studio_unavailable'); this.name = 'StudioUnavailable'; }
}
export const isStudioUnavailable = (e: unknown): e is StudioUnavailable => e instanceof StudioUnavailable;
export const isJsonAnswer = (r: Response) => (r.headers.get('content-type') || '').toLowerCase().includes('application/json');

/**
 * Reads a Studio API answer. Anything that is not JSON (the site's HTML shell, a proxy page) or a 503 saying the Studio
 * is unavailable throws StudioUnavailable, never data; any other failed answer throws its JSON error message (and its detail, when
 * the answer has one: the words a refusal tells the person).
 */
export async function studioAnswer<T>(r: Response, fallback: string): Promise<T> {
  if (!isJsonAnswer(r)) throw new StudioUnavailable();
  const body = await r.json().catch(() => ({})) as { error?: string; detail?: unknown } & Record<string, unknown>;
  if (body.error === 'studio_unavailable') throw new StudioUnavailable();
  if (!r.ok) throw Object.assign(Error(body.error || fallback), typeof body.detail === 'string' ? { detail: body.detail } : {});
  return body as T;
}

/** Calls one of a service's own tools; a tool-level error becomes a thrown Error with the service's message. */
export async function callTool<T = Record<string, unknown>>(token: string, service: Service, name: string, args: Record<string, unknown> = {}) {
  const r = await fetch('/studio-api/call', { method: 'POST', headers: { ...auth(token), 'Content-Type': 'application/json' }, body: JSON.stringify({ service, name, args }) });
  const body = await studioAnswer<ToolResult>(r, 'The Studio service did not answer.');
  if (body.isError) throw Error(body.content?.map(c => c.text).join(' ') || 'The tool failed.');
  return { data: (body.structuredContent ?? {}) as T, meta: body._meta ?? {}, text: body.content?.map(c => c.text ?? '').join('\n') ?? '' };
}

/** Reads a server-sent event stream with the person's token; resolves when it ends, rejects when it fails. */
/**
 * Reads a server-sent event stream. With idleMs, a stream that goes silent that long (no bytes at all, keep-alives
 * included) is treated as dead and the call throws, so the caller can reconnect; a proxy can hold a dead stream open.
 */
export async function readEvents(url: string, init: RequestInit & { token: string; idleMs?: number }, onEvent: (event: string, data: unknown) => void, signal: AbortSignal) {
  const { idleMs, token, ...rest } = init;
  const local = new AbortController();
  const stop = () => local.abort();
  signal.addEventListener('abort', stop);
  let idle: ReturnType<typeof setTimeout> | undefined;
  const touch = () => { if (!idleMs) return; clearTimeout(idle); idle = setTimeout(stop, idleMs); };
  try {
    touch();
    return await readFrames(url, { ...rest, token }, onEvent, local.signal, touch);
  } catch (error) {
    if (local.signal.aborted && !signal.aborted) throw Error('The live view went quiet; reconnecting.');
    throw error;
  } finally { clearTimeout(idle); signal.removeEventListener('abort', stop); }
}

async function readFrames(url: string, init: RequestInit & { token: string }, onEvent: (event: string, data: unknown) => void, signal: AbortSignal, touch: () => void) {
  const { token, ...rest } = init;
  const r = await fetch(url, { ...rest, headers: { ...(rest.headers || {}), ...auth(token) }, signal, cache: 'no-store' });
  if (!r.ok) await studioAnswer(r, 'The stream did not open.');
  // A 200 that is not an event stream is the site's page, not the Studio: never parse it as events.
  if (!r.body || !(r.headers.get('content-type') || '').toLowerCase().includes('text/event-stream')) throw new StudioUnavailable();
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

export type StudioProject = { project_id: string; identity_id?: string; name: string; source_name: string; cover_media_id: string | null; archived: boolean; added_rank?: number; created_at?: string | null; opened_at?: string | null };
/** `args` is the call's JSON arguments as sent (the chip reads its action, e.g. projects "making" is a save; N45). */
export type ChatTool = { id: string; name: string; state: 'ok' | 'failed' | 'skipped'; text?: string; structured?: Record<string, unknown> | null; args?: string };
export type ChatSegment = { text: string; tools?: undefined } | { tools: string[]; text?: undefined };
/** An uploaded chat file (POST /studio-api/attachments); the id is what the chat call sends. */
export type ChatFile = { id: string; name: string; type: string; size: number; kind: string };
export type ChatMessage = { role: 'user' | 'assistant'; content: string; tools: ChatTool[]; segments?: ChatSegment[]; attachment?: { name: string; words: number }; files?: ChatFile[];
  /** The person's press on a picture card this message records (Approve, or Not this with what to change). */
  decision?: { card: string; decision: 'approve' | 'reject' } };

/** A JSON call to the Studio's own API as the signed-in person; a failed answer throws its error message. */
export async function studio<T>(token: string, path: string, init: RequestInit = {}): Promise<T> {
  const headers: Record<string, string> = { ...auth(token) };
  if (init.body !== undefined) headers['Content-Type'] = 'application/json';
  const r = await fetch('/studio-api' + path, { ...init, headers: { ...headers, ...(init.headers as Record<string, string> | undefined) }, cache: 'no-store' });
  return studioAnswer<T>(r, 'The Studio did not answer.');
}
