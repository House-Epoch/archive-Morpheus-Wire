// PARALLEL EXTRACT SENDER (D-parallel) - the caller side of the open extract windows (pass.mjs). Every window in the
// issued extract job's windows.open goes to the model at once (a pool capped by SA_EXTRACT_PARALLEL; unset or 0 = all),
// and each window is submitted as soon as its own answer is in. A 429 waits and retries THAT window only (the server's
// retry-after when given, else exponential with jitter); every other window keeps going. Story Atom stages each submit
// and merges the set in time point order when the last window lands, so arrival order never changes the graph.
// The model call, source read and submit are the caller's (injected): Story Atom itself holds no model client.
export const EXTRACT_PARALLEL = Math.max(0, Math.floor(Number(process.env.SA_EXTRACT_PARALLEL) || 0));

const defaultSleep = ms => new Promise(resolve => { const t = setTimeout(resolve, ms); t.unref?.(); });
const isRateLimit = e => e?.status === 429 || e?.code === 'rate_limited';

/** How long to wait before retry `attempt` (0-based) of a rate-limited window. */
export function backoffMs(error, attempt, { baseWaitMs = 1000, maxWaitMs = 60000, jitterMs = 500, random = Math.random } = {}) {
  const given = Number(error?.retryAfterMs);
  const wait = Number.isFinite(given) && given > 0 ? given : baseWaitMs * 2 ** attempt;
  return Math.round(Math.min(maxWaitMs, wait) + random() * jitterMs);
}

/**
 * Send every open extract window of `job` (a story_atom_next reply at stage extract).
 *   source(windowJob)            -> the window's source text ("[time_point_0001] ..." lines)
 *   answer({job, window, source, instructions, forms}) -> the filled forms; throw {status: 429, retryAfterMs?} when rate limited
 *   submit(windowJob, forms)     -> the story_atom_submit reply
 *   report(event)                -> {type: 'window', job, state: answered|submitted|rate_limited|failed, ...} per window
 * Returns {windows: [{job, ok, attempts, error?}], merged: the reply that ran the merge, or null}.
 */
export async function sendExtractWindows({ job, source, answer, submit, parallel = EXTRACT_PARALLEL, report = () => {},
  sleep = defaultSleep, maxRetries = 8, backoff = {} }) {
  const open = [...(job?.windows?.open ?? [])];
  const limit = parallel > 0 ? Math.min(parallel, open.length) : open.length;
  const results = new Array(open.length);
  let merged = null, at = 0;

  const one = async (windowJob, i) => {
    let attempts = 0;
    try {
      const text = await source(windowJob);
      let forms;
      for (;;) {
        attempts++;
        try { forms = await answer({ job: windowJob, window: i + 1, source: text, instructions: job.instructions, forms: job.forms }); break; }
        catch (e) {
          if (!isRateLimit(e) || attempts > maxRetries) throw e;
          const ms = backoffMs(e, attempts - 1, backoff);
          report({ type: 'window', job: windowJob, state: 'rate_limited', attempt: attempts, wait_ms: ms });
          await sleep(ms);
        }
      }
      report({ type: 'window', job: windowJob, state: 'answered', attempts });
      const reply = await submit(windowJob, forms ?? {});
      if (reply?.accepted === false && !reply?.already_applied) throw new Error(reply.problem || 'submit refused');
      if (reply?.windows?.merged) merged = reply;
      report({ type: 'window', job: windowJob, state: 'submitted', attempts, staged: reply?.windows?.staged ?? null, of: reply?.windows?.of ?? open.length });
      results[i] = { job: windowJob, ok: true, attempts };
    } catch (e) {
      report({ type: 'window', job: windowJob, state: 'failed', attempts, error: String(e?.message ?? e).slice(0, 300) });
      results[i] = { job: windowJob, ok: false, attempts, error: String(e?.message ?? e) };
    }
  };
  await Promise.all(Array.from({ length: limit }, async () => { while (at < open.length) { const i = at++; await one(open[i], i); } }));
  return { windows: results, merged };
}
