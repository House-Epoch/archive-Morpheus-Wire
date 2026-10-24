// Observability: one structured JSON line per backend step, tied together by a trace id (a chat turn or one request).
// The same file lives in each service (Studio operator, Story Atom, Morpheus Wire) so trace.mjs can read all of them.
//   events go to <OBS_LOG_DIR or ./logs>/events.jsonl, rotated at OBS_LOG_MAX_BYTES (default 10 MB, OBS_LOG_KEEP files kept);
//   OBS_STDOUT=1 also prints each line (hosted services, where stdout is the log).
// A trace id arrives in the x-morpheus-trace header (browser -> operator -> Story Atom / Morpheus Wire) or is made here.
// Every error shown to a person carries a short ref code (E-XXXXXX) that finds its full record: node tools/trace.mjs <ref>.
// Never logged: tokens, keys, passwords, cookies (by key name and by value shape), file or script contents (only sizes).
import { AsyncLocalStorage } from 'node:async_hooks';
import { appendFileSync, mkdirSync, readdirSync, renameSync, statSync, unlinkSync } from 'node:fs';
import { randomBytes } from 'node:crypto';
import path from 'node:path';

export const TRACE_HEADER = 'x-morpheus-trace';
export const TRACE_RE = /^[a-z]{1,3}_[A-Za-z0-9]{8,40}$/;
export const REF_RE = /^E-[0-9A-HJKMNP-TV-Z]{6}$/;
const B32 = '0123456789ABCDEFGHJKMNPQRSTVWXYZ';
const SECRET_KEY = /(authorization|token|secret|password|passwd|jwt|cookie|api_?key|apikey|credential|bearer|private)/i;
const CONTENT_KEY = /^(text|content|bytes|source|script|body_text|prompt|messages|file|data_base64|html)$/i;
const SECRET_VALUE = /(eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]*|Bearer\s+\S+|sk-[A-Za-z0-9_-]{12,}|xai-[A-Za-z0-9_-]{12,})/g;

const als = new AsyncLocalStorage();
const rand = n => { const b = randomBytes(n); let s = ''; for (const x of b) s += B32[x & 31]; return s; };
export const newTrace = (prefix = 'r') => prefix + '_' + randomBytes(8).toString('hex');
export const newRef = () => 'E-' + rand(6);
export const validTrace = id => typeof id === 'string' && TRACE_RE.test(id) ? id : null;

/** A string with anything secret-shaped masked and its length capped. */
export function scrub(value, max = 600) {
  const s = String(value ?? '').replace(SECRET_VALUE, '[redacted]');
  return s.length > max ? s.slice(0, max) + '…[' + s.length + ' chars]' : s;
}

/** A copy safe to log: secret keys masked, content keys replaced by their size, strings scrubbed, depth and width capped. */
export function redact(value, depth = 0) {
  if (value === null || value === undefined) return value;
  if (typeof value === 'string') return scrub(value);
  if (typeof value !== 'object') return value;
  if (Buffer.isBuffer(value)) return '[' + value.length + ' bytes]';
  if (depth > 4) return '[depth]';
  if (Array.isArray(value)) return value.slice(0, 30).map(v => redact(v, depth + 1));
  const out = {};
  for (const [k, v] of Object.entries(value).slice(0, 60)) {
    // Counts and flags are never secrets (prompt_tokens, has_token); only string or object values under a secret key are masked.
    if (SECRET_KEY.test(k) && typeof v !== 'number' && typeof v !== 'boolean') out[k] = v ? '[redacted]' : v;
    else if (CONTENT_KEY.test(k) && v != null) out[k] = '[omitted ' + (typeof v === 'string' ? v.length + ' chars' : Buffer.isBuffer(v) ? v.length + ' bytes' : typeof v) + ']';
    else out[k] = redact(v, depth + 1);
  }
  return out;
}

/** The running request's context: { trace, user, project, run }. Empty outside a request. */
export const context = () => als.getStore() || {};
/** Runs fn with these context fields added (trace kept unless given). */
export function withContext(fields, fn) { return als.run({ ...context(), ...fields }, fn); }
/** Adds fields to the running context in place (who the person is, once known). */
export function setContext(fields) { const s = als.getStore(); if (s) Object.assign(s, fields); }
/** Outbound headers that carry the trace to the next service. */
export const traceHeaders = () => { const t = context().trace; return t ? { [TRACE_HEADER]: t } : {}; };

/** A short, stack-light description of an error: message, status, code, the first in-repo frames (file:line only). */
export function errorFields(error) {
  if (!error || typeof error !== 'object') return { error: scrub(error, 300) };
  const frames = String(error.stack || '').split('\n').slice(1).map(l => l.trim()).filter(l => !l.includes('node:') && !l.includes('node_modules')).slice(0, 3)
    .map(l => (l.match(/([^\\/()\s]+\.m?[jt]s:\d+)/) || [])[1]).filter(Boolean);
  return { error: scrub(error.message || String(error), 600), ...(error.status ? { status: error.status } : {}), ...(error.code ? { code: String(error.code) } : {}),
    ...(error.step ? { step: String(error.step) } : {}), ...(frames.length ? { at: frames } : {}) };
}

/**
 * The logger for one service. service: short name ('op' operator, 'sa' Story Atom, 'mw' Morpheus Wire).
 * dir: where events.jsonl goes. Write failures are reported once on stderr and never break a request.
 */
export function createObs({ service, dir = process.env.OBS_LOG_DIR || path.resolve('logs'), maxBytes = Number(process.env.OBS_LOG_MAX_BYTES) || 10485760,
  keep = Number(process.env.OBS_LOG_KEEP) || 5, stdout = process.env.OBS_STDOUT === '1', now = () => new Date() } = {}) {
  const file = path.join(dir, 'events.jsonl');
  let size = -1, warned = false;
  const recent = [];
  function rotate() {
    const stamp = now().toISOString().replace(/[:.]/g, '-');
    renameSync(file, path.join(dir, 'events.' + stamp + '.jsonl'));
    const old = readdirSync(dir).filter(f => /^events\..+\.jsonl$/.test(f)).sort();
    for (const f of old.slice(0, Math.max(0, old.length - keep))) unlinkSync(path.join(dir, f));
    size = 0;
  }
  function write(line) {
    try {
      if (size < 0) { mkdirSync(dir, { recursive: true }); try { size = statSync(file).size; } catch { size = 0; } }
      if (size > 0 && size + line.length > maxBytes) rotate();
      appendFileSync(file, line);
      size += Buffer.byteLength(line);
    } catch (error) {
      if (!warned) { warned = true; process.stderr.write(JSON.stringify({ obs: 'log_write_failed', service, error: error.message }) + '\n'); }
    }
    if (stdout) process.stdout.write(line);
  }
  /** One event. lvl: info | warn | error. Context (trace, user, project, run) is added unless fields override it. */
  function event(ev, fields = {}, lvl = 'info') {
    const c = context();
    const rec = { ts: now().toISOString(), svc: service, lvl, ev, ...(c.trace ? { trace: c.trace } : {}), ...(c.user ? { user: c.user } : {}),
      ...(c.project ? { project: c.project } : {}), ...(c.run ? { run: c.run } : {}), ...redact(fields) };
    write(JSON.stringify(rec) + '\n');
    if (lvl === 'error') { recent.push(rec); if (recent.length > 500) recent.shift(); }
    return rec;
  }
  /** An error event with a new ref code; returns the ref (shown to the person, found by trace.mjs). */
  function error(ev, err, fields = {}) {
    const ref = fields.ref && REF_RE.test(fields.ref) ? fields.ref : newRef();
    event(ev, { ref, ...errorFields(err), ...fields }, 'error');
    return ref;
  }
  return {
    service, file, event, error,
    info: (ev, f) => event(ev, f, 'info'),
    warn: (ev, f) => event(ev, f, 'warn'),
    /** Error records kept in memory since start (newest last), for the owner's debug view. */
    recentErrors: () => recent.slice(),
    /**
     * Express/Connect middleware: takes or makes the trace id, echoes it in the response header, runs the request in its
     * context and logs one 'http' line when the response finishes (warn for 4xx, error-level lines are written where the
     * error is handled). skip(req) leaves quiet paths (health) out.
     */
    http({ prefix = 'r', skip = () => false } = {}) {
      return (req, res, next) => {
        const incoming = validTrace(req.headers?.[TRACE_HEADER]);
        const trace = incoming || newTrace(prefix);
        res.setHeader?.(TRACE_HEADER, trace);
        const started = Date.now();
        const store = { trace };
        res.on?.('finish', () => {
          if (skip(req) && res.statusCode < 400) return;
          als.run(store, () => event('http', { method: req.method, path: String(req.originalUrl || req.url || '').split('?')[0].slice(0, 200), status: res.statusCode,
            ms: Date.now() - started, ...(incoming ? { from: 'header' } : {}), ...(res.locals?.ref ? { ref: res.locals.ref } : {}) }, res.statusCode >= 500 ? 'warn' : res.statusCode >= 400 ? 'warn' : 'info'));
        });
        als.run(store, next);
      };
    },
  };
}
