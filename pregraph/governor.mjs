// CALL GOVERNOR (incident 2026-10-29: one local pregraph build fired 454 provider calls in bursts and kept firing on 401s).
// One governor per build; every provider HTTP attempt of that build goes through send(). It enforces:
//   - at most maxInFlight attempts in flight (a queue, never a wave); until the build's first ok answer only ONE is in flight
//     (warm-up), so a bad key or an empty quota costs one request, not a wave of maxInFlight;
//   - a call budget per build: the attempt past `budget` aborts the whole build ('budget_exhausted');
//   - retries only for 429, 5xx and network errors, at most maxRetries per call, exponential backoff + jitter, Retry-After honored;
//   - no retry on 400/404/other 4xx (the Response goes back to the caller); 401/403 abort the whole build ('auth_failed');
//     an empty quota (429 insufficient_quota) aborts it too ('quota_exhausted');
//   - one allow-listed model per build: any other model is refused before it is sent ('model_not_allowed').
// After an abort every queued and later send() rejects at once without a request. Nothing is persisted: a restart starts empty.
//   createGovernor(opts) -> { send(model, attempt, onRetry?), abort(code, message), signal, aborted, reason, stats() }
//     attempt(signal) -> Promise<Response>; send resolves with the Response (ok or non-retryable) or rejects with a BuildAbort /
//     the last network error / a GovernorGaveUp carrying the last Response. onRetry(e) hears this call's own retries
//     ({ attempt, wait_ms, status, code, headers }), so the caller can report its rate-limit waits.
const env = process.env;
const num = (v, d) => { const n = Number(v); return v !== undefined && v !== '' && Number.isFinite(n) ? n : d; };

// Nik 2026-10-29: 1000 text calls at a time, one retry; the budget is the runaway guardrail (a 6334-word script needs ~600 calls).
// Nik 2026-11-05: 2000 at a time, so a feature script's one-call-per-moment waves (1,055 moments) go out in one wave.
export const GOVERNOR_DEFAULTS = Object.freeze({
  maxInFlight: Math.max(1, num(env.PREGRAPH_MAX_IN_FLIGHT, 2000)),
  budget: Math.max(1, num(env.PREGRAPH_CALL_BUDGET, 5000)),
  maxRetries: Math.max(0, Math.min(3, num(env.PREGRAPH_MAX_RETRIES, 1))),
  warmup: true,
  baseMs: 1000,
  maxWaitMs: 30000,
  // A Retry-After longer than this is not waited out: the call gives up instead of holding a slot for minutes.
  maxRetryAfterMs: 60000,
  jitterMs: 500,
});

/** Aborts the whole build. code: auth_failed | quota_exhausted | budget_exhausted | model_not_allowed | aborted. */
export class BuildAbort extends Error {
  constructor(code, message) { super(message); this.name = 'BuildAbort'; this.code = code; this.buildAbort = true; this.transport = false; }
}
/** A retryable failure that used up its retries; .status and .response are the last answer. */
export class GovernorGaveUp extends Error {
  constructor(status, response, attempts) { super(`http ${status}: gave up after ${attempts} attempts`); this.name = 'GovernorGaveUp'; this.status = status; this.response = response; this.attempts = attempts; this.transport = false; }
}

export const isAuthStatus = s => s === 401 || s === 403;
export const isRetryableStatus = s => s === 429 || (s >= 500 && s <= 599);

/** The wait before retry `n` (0-based): Retry-After when the answer gave one, else base * 2^n capped; plus jitter. null = do not wait that long. */
export function backoffMs(n, headers, { baseMs, maxWaitMs, maxRetryAfterMs, jitterMs }, random = Math.random) {
  const raMs = Number(headers?.get?.('retry-after-ms')) || (Number(headers?.get?.('retry-after')) * 1000) || 0;
  if (raMs > maxRetryAfterMs) return null;
  const base = raMs || Math.min(maxWaitMs, baseMs * 2 ** n);
  return Math.round(base + random() * jitterMs);
}

export function createGovernor(opts = {}) {
  const o = { ...GOVERNOR_DEFAULTS, ...Object.fromEntries(Object.entries(opts).filter(([, v]) => v !== undefined)) };
  const models = o.models ? new Set([].concat(o.models).filter(Boolean)) : null;
  const sleep = o.sleep ?? (ms => new Promise(r => setTimeout(r, ms)));
  const random = o.random ?? Math.random;
  const ctl = new AbortController();
  let reason = null, inFlight = 0, peak = 0, calls = 0, retries = 0, warm = !o.warmup;
  const cap = () => (warm ? o.maxInFlight : 1);
  const queue = [];
  const statuses = {};

  const abort = (code, message = code) => {
    if (reason) return reason;
    reason = new BuildAbort(code, message);
    ctl.abort(reason);
    while (queue.length) queue.shift().reject(reason);
    o.onAbort?.(reason);
    return reason;
  };
  // An outside abort (the build's own signal) stops the governor too.
  if (o.signal) { if (o.signal.aborted) abort('aborted', 'build stopped'); else o.signal.addEventListener('abort', () => abort('aborted', 'build stopped'), { once: true }); }

  const acquire = () => {
    if (reason) return Promise.reject(reason);
    if (inFlight < cap()) { inFlight++; peak = Math.max(peak, inFlight); return Promise.resolve(); }
    return new Promise((resolve, reject) => queue.push({ resolve: () => { inFlight++; peak = Math.max(peak, inFlight); resolve(); }, reject }));
  };
  // Starts as many queued calls as the cap allows (after warm-up opens it, that is up to maxInFlight at once).
  const release = () => { inFlight--; while (queue.length && !reason && inFlight < cap()) queue.shift().resolve(); };
  // A backoff wait that ends early when the build aborts.
  const wait = ms => new Promise((resolve, reject) => {
    if (reason) return reject(reason);
    const onAbort = () => reject(reason);
    ctl.signal.addEventListener('abort', onAbort, { once: true });
    sleep(ms).then(() => { ctl.signal.removeEventListener('abort', onAbort); reason ? reject(reason) : resolve(); });
  });

  async function send(model, attempt, onRetry) {
    if (reason) throw reason;
    if (models && !models.has(String(model ?? '').replace(/^openai\//, ''))) throw abort('model_not_allowed', `model ${model} is not allow-listed for this build`);
    for (let n = 0; ; n++) {
      await acquire();
      let res, netError = null, code = null;
      try {
        if (reason) throw reason;
        if (calls >= o.budget) throw abort('budget_exhausted', `call budget of ${o.budget} reached; build stopped`);
        calls++;
        o.onCall?.({ n: calls, model, retry: n });
        try { res = await attempt(ctl.signal); } catch (e) { if (reason) throw reason; netError = e; }
        if (res) {
          statuses[res.status] = (statuses[res.status] ?? 0) + 1;
          if (res.ok) { warm = true; return res; }
          // A final answer aborts the build BEFORE the slot is released, so no queued call starts after it.
          if (isAuthStatus(res.status) || res.status === 429) {
            code = await Promise.resolve().then(() => (res.clone ? res.clone() : res).json()).then(b => b?.error?.code ?? b?.error ?? null, () => null);
            if (code === 'spend_cap_reached') throw abort('budget_exhausted', 'local provider call cap reached; build stopped');
            if (code === 'insufficient_quota') throw abort('quota_exhausted', 'provider quota is empty; build stopped');
            if (isAuthStatus(res.status)) throw abort('auth_failed', `provider answered ${res.status}; build stopped (sign in to Connect and start again)`);
          }
          // Any other final answer (a 400 included) proves the key and quota work: warm-up is over.
          if (!isRetryableStatus(res.status)) { warm = true; return res; }
        }
      } finally { release(); }
      const ms = n < o.maxRetries ? backoffMs(n, res?.headers, o, random) : null;
      if (ms === null) { if (netError) throw netError; throw new GovernorGaveUp(res.status, res, n + 1); }
      retries++;
      o.onRetry?.({ attempt: n + 1, wait_ms: ms, status: res?.status ?? null, error: netError?.message ?? null });
      onRetry?.({ attempt: n + 1, wait_ms: ms, status: res?.status ?? null, code: typeof code === 'string' ? code : null, headers: res?.headers ?? null });
      await res?.body?.cancel?.().catch(() => {});
      await wait(ms);
    }
  }

  // The budget only ever grows (pregraph raises it to the script's size once the time points are known).
  const raise = n => { const v = Math.floor(Number(n)); if (Number.isFinite(v) && v > o.budget) o.budget = v; return o.budget; };

  return {
    send, abort, raise, signal: ctl.signal,
    get aborted() { return !!reason; },
    get reason() { return reason; },
    stats: () => ({ calls, retries, peak_in_flight: peak, in_flight: inFlight, budget: o.budget, max_in_flight: o.maxInFlight, warm, statuses: { ...statuses }, ...(reason ? { aborted: reason.code } : {}) }),
  };
}
