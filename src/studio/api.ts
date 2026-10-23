// The Studio's calls to its operator (studio/server.mjs), as the signed-in person.
export type Service = 'sa' | 'mw' | 'sdk';
export type ToolResult = { content?: { type: string; text?: string }[]; structuredContent?: Record<string, unknown>; isError?: boolean; _meta?: Record<string, unknown> };

const auth = (token: string) => ({ Authorization: 'Bearer ' + token });

/** Calls one of a service's own tools; a tool-level error becomes a thrown Error with the service's message. */
export async function callTool<T = Record<string, unknown>>(token: string, service: Service, name: string, args: Record<string, unknown> = {}) {
  const r = await fetch('/studio-api/call', { method: 'POST', headers: { ...auth(token), 'Content-Type': 'application/json' }, body: JSON.stringify({ service, name, args }) });
  const body = await r.json().catch(() => ({})) as ToolResult & { error?: string };
  if (!r.ok) throw Error(body.error || 'The Studio service did not answer.');
  if (body.isError) throw Error(body.content?.map(c => c.text).join(' ') || 'The tool failed.');
  return { data: (body.structuredContent ?? {}) as T, meta: body._meta ?? {}, text: body.content?.map(c => c.text ?? '').join('\n') ?? '' };
}

/** Reads a server-sent event stream with the person's token; resolves when it ends, rejects when it fails. */
export async function readEvents(url: string, init: RequestInit & { token: string }, onEvent: (event: string, data: unknown) => void, signal: AbortSignal) {
  const r = await fetch(url, { ...init, headers: { ...(init.headers || {}), ...auth(init.token) }, signal, cache: 'no-store' });
  if (!r.ok || !r.body) {
    const body = await r.json().catch(() => ({})) as { error?: string };
    throw Error(body.error || 'The stream did not open.');
  }
  const reader = r.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  for (;;) {
    const { done, value } = await reader.read();
    if (done) return;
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

export type StudioProject = { project_id: string; name: string; source_name: string; cover_media_id: string | null; archived: boolean };
export type ChatTool = { id: string; name: string; state: 'ok' | 'failed'; text?: string; structured?: Record<string, unknown> | null };
export type ChatMessage = { role: 'user' | 'assistant'; content: string; tools: ChatTool[] };

/** A JSON call to the Studio's own API as the signed-in person; a failed answer throws its error message. */
export async function studio<T>(token: string, path: string, init: RequestInit = {}): Promise<T> {
  const headers: Record<string, string> = { ...auth(token) };
  if (init.body !== undefined) headers['Content-Type'] = 'application/json';
  const r = await fetch('/studio-api' + path, { ...init, headers: { ...headers, ...(init.headers as Record<string, string> | undefined) }, cache: 'no-store' });
  const body = await r.json().catch(() => ({})) as { error?: string } & Record<string, unknown>;
  if (!r.ok) throw Error(body.error || 'The Studio did not answer.');
  return body as T;
}
