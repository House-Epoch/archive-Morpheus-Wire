// One-line JSON logger. Railway shows the `message` attribute of a JSON line as the log text; lines without it
// (the old bare JSON.stringify(entry) output) render empty. Every line here carries `message`, `level` and the fields.
const SECRET_KEY = /(^|_|-)(token|secret|password|passwd|authorization|api[_-]?key|cookie|code_verifier|client_secret|refresh|access)(_|-|$)/i;
const BEARER = /\b(Bearer|Basic)\s+[A-Za-z0-9._~+\/=-]{8,}/gi;
const MAX_DEPTH = 4;

const scrub = text => String(text).replace(BEARER, '$1 [redacted]');

export function serializeError(error) {
  const out = { name: error.name || 'Error', message: scrub(error.message ?? '') };
  for (const k of ['code', 'status', 'category']) if (error[k] !== undefined) out[k] = plain(error[k], 1);
  if (error.stack) out.stack = scrub(error.stack).split('\n').slice(0, 8).join('\n');
  // Allowlist only: `detail`/`hint`/request bodies on DB and provider errors can carry row values, so they are never emitted;
  // a cause is kept as name/code/message when it is an Error and dropped otherwise.
  if (error.cause instanceof Error) out.cause = { name: error.cause.name, ...(error.cause.code !== undefined ? { code: plain(error.cause.code, 1) } : {}), message: scrub(error.cause.message ?? '') };
  return out;
}

// JSON-safe copy: Errors become objects (JSON.stringify gives {}), bigint/functions/cycles are handled, secret-named keys redacted.
function plain(value, depth = 0, seen = new WeakSet()) {
  if (value instanceof Error) return serializeError(value);
  if (typeof value === 'string') return scrub(value);
  if (typeof value === 'bigint') return value.toString();
  if (typeof value === 'function' || typeof value === 'symbol') return undefined;
  if (value === null || typeof value !== 'object') return value;
  if (seen.has(value)) return '[circular]';
  if (depth >= MAX_DEPTH) return '[truncated]';
  seen.add(value);
  if (Array.isArray(value)) return value.slice(0, 50).map(v => plain(v, depth + 1, seen));
  const out = {};
  for (const [k, v] of Object.entries(value)) out[k] = SECRET_KEY.test(k) ? '[redacted]' : plain(v, depth + 1, seen);
  return out;
}

// entry: a string, an Error, or an object of fields (event, job_id, route, code, error, ...). Returns one JSON line.
export function formatLine(entry, level = 'info') {
  let fields;
  if (entry instanceof Error) fields = { event: 'error', error: entry };
  else if (entry !== null && typeof entry === 'object') fields = { ...entry };
  else fields = { message: entry === undefined ? '' : String(entry) };
  const err = fields.error instanceof Error ? fields.error : fields.err instanceof Error ? fields.err : null;
  const base = typeof fields.message === 'string' && fields.message ? fields.message
    : typeof fields.msg === 'string' && fields.msg ? fields.msg
    : typeof fields.event === 'string' && fields.event ? fields.event : 'log';
  const reason = err ? err.message : typeof fields.error === 'string' ? fields.error : typeof fields.code === 'string' ? fields.code : '';
  const where = [fields.route && 'route=' + fields.route, fields.job_id && 'job_id=' + fields.job_id].filter(Boolean).join(' ');
  const message = scrub([base, reason && reason !== base && !base.includes(reason) ? ': ' + reason : '', where ? ' (' + where + ')' : ''].join(''));
  delete fields.msg;
  const safe = plain(fields);
  safe.message = message;
  return JSON.stringify({ level: fields.level ?? (err || /fail|error|refus|reject/.test(String(fields.event)) ? 'error' : level), ...safe, message });
}

export function logLine(entry, level) {
  const line = formatLine(entry, level);
  (JSON.parse(line).level === 'error' ? console.error : console.log)(line);
}
