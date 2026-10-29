// One-line JSON failure records on stderr, so an operator's error log (stderr redirected to _loop\logs\op-3106.err.log) shows
// why a chat tool or a pre-graph start failed. A record never carries argument text, tokens or headers: only the tool or
// step name, the error's message and status, and a short upstream body, each scrubbed by safeText.

const MAX_TEXT = 500;
const defaultSink = line => console.error(line);

/** Text that is safe to log: one line, no obvious credentials, at most 500 characters. */
export function safeText(value) {
  const raw = value === undefined || value === null ? '' : typeof value === 'string' ? value : JSON.stringify(value) ?? '';
  return raw
    .replace(/[\r\n\t]+/g, ' ')
    .replace(/Bearer\s+\S+/gi, 'Bearer [redacted]')
    .replace(/((?:token|secret|password|authorization|api[_-]?key)["']?\s*[:=]\s*["']?)[^\s"',;&]+/gi, '$1[redacted]')
    .slice(0, MAX_TEXT);
}

/** The short upstream body an error carries (error.body, else its cause's message); undefined when it has none. */
export function errorBody(error) {
  const raw = error?.body ?? error?.cause?.message;
  return raw === undefined ? undefined : safeText(raw);
}

/** Writes one record as one JSON line, stamped with the time. sink defaults to stderr. */
export function logLine(record, sink = defaultSink) {
  sink(JSON.stringify({ at: new Date().toISOString(), ...record }));
}

/** The record for a chat tool that returned ok:false. step is lookup | parse | validate | handler. */
export function chatToolFailure({ tool, step, error, status, body, project, user }) {
  return {
    kind: 'chat_tool_failed', tool: safeText(tool).slice(0, 80), step, error: safeText(error), status, body: body === undefined ? undefined : safeText(body),
    project: project ?? null, user: user ?? null,
  };
}
