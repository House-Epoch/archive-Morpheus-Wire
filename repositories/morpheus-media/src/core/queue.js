import { randomUUID } from 'node:crypto';
import { cancelProviderJob, collectProviderJob, executeProviderJob, readProviderJob } from './execution/jobs.js';
import { frameOneDone, prepareWaveItem } from './tools/execution.js';
import { blockedBy, blockedSentence } from './execution/review.js';

// The media job queue. Admission and the newest-request-wins rule live in SQL (mwcp_execution prepare + mwcp_usurp):
// a newer request for the same output cancels an older one still queued; one already running finishes and its result
// lands in version history in request order. This runner moves approved jobs to the provider and collects results.
//
// Story Atom down (07): the jobs already running still finish and their results are stored, with their links held;
// nothing new starts; after a minute each affected project gets a held flag. When Story Atom returns the held links and
// flags are delivered and the queue resumes.
const TRANSIENT = new Set(['REBUILD_WAITING', 'story_atom_unavailable', 'provider_unavailable', 'provider_dispatch_disabled', 'Database unavailable', 'Storage unavailable']);
// A timed-out submit may or may not have reached the provider, so it is never cancelled as "nothing was spent": it stays queued for the next tick.
// The wave refusals a waiting item's flag may name; any other error is reported as "internal error" (blind audit 6).
const WAVE_REFUSALS = new Set(['WAVE_ITEM_USED', 'WAVE_NOT_APPROVED', 'WAVE_UNKNOWN', 'WAVE_ITEM_UNKNOWN', 'WAVE_ITEM_MISMATCH', 'WAVE_BUDGET_EXCEEDED', 'idempotency_conflict', 'parent_not_ready']);
const TIMED_OUT = /timed out|timeout|ETIMEDOUT|ECONNRESET/i;
export const transientDispatch = message => TRANSIENT.has(message) || TIMED_OUT.test(String(message ?? ''));

// A wave job prepared before its parent image was stored never runs as it is. Loop 8: it was cancelled as a failure and never came
// back once the parent landed. It is kept instead and, at most once a minute, its missing parents are looked up; only when every one is
// stored is its wave item prepared again. The new job supersedes the waiting one in SQL (mwcp_usurp: same output_key), so nothing here
// cancels a job: a waiting item is never lost, and no job is made while a parent is still missing (blind audit, 99e1627).
export async function requeueWaiting(ctx, q, { tried, now = Date.now() } = {}) {
  if (tried && now - (tried.get(q.job_id) ?? 0) < 60000) return { skipped: 'recent' };
  tried?.set(q.job_id, now);
  const old = (await readProviderJob(ctx, { project_id: q.project_id, job_id: q.job_id })).data;
  if (!old.wave_id || !old.item_key) return { skipped: 'not_a_wave_item' };
  // A parent that failed (or that this wave never makes) never lands: the job is settled as blocked, with its reason, and waits for
  // the review of the wave (review.js blockedBy), instead of being looked up every minute forever.
  const blocked = await (async () => {
    const wave = await ctx.repo.wave(ctx.owner, 'read', { project_id: q.project_id, wave_id: old.wave_id });
    return blockedBy(ctx, q.project_id, wave, await ctx.repo.execution(ctx.owner, 'read', { project_id: q.project_id, job_id: q.job_id }));
  })().catch(() => null);
  // A parent no job of this wave makes may still come from another wave: only a parent that failed here settles the job as blocked.
  if (blocked?.reason === 'parent_failed') return { blocked };
  for (const w of old.waiting_parent ?? []) {
    // A board frame waiting for its frame 1 in the same wave: ready once frame 1's latest job is final.
    if (w.wave_id && w.item) {
      if (!frameOneDone(await ctx.repo.wave(ctx.owner, 'read', { project_id: q.project_id, wave_id: w.wave_id }), w.item)) return { waiting: w.step + ' of ' + w.node };
      continue;
    }
    const links = (await ctx.repo.media(ctx.owner, 'node_links', { project_id: q.project_id, node: w.node })).links ?? [];
    if (!links.some(l => l.slot === w.slot && !l.is_stale)) return { waiting: w.step + ' of ' + w.node };
  }
  // A fresh key per re-prepare attempt: the spec changes as parents land, so reusing one key across attempts is a
  // same-key/different-spec idempotency_conflict, not a retry. The new job still supersedes by output in SQL.
  const fresh = (await prepareWaveItem(ctx, { project_id: q.project_id, wave_id: old.wave_id, item: old.item_key, provider: old.native ? undefined : old.provider,
    idempotency_key: ('reprep_' + q.job_id + '_' + randomUUID().slice(0, 8)).slice(0, 100) })).data;
  tried?.delete(q.job_id);
  return { replaced_by: fresh.job_id, state: fresh.state };
}

export function queueRunner(deps) {
  const { repo, storyAtom, log = () => {} } = deps;
  const ctxFor = owner => ({ ...deps, owner, identity: { owner, scopes: [] } });
  let timer = null, busy = false;
  const tried = new Map(), timeouts = new Map(), flagged = new Set();

  async function tick() {
    if (busy) return { skipped: 'busy' };
    // Dispatch switched off (PROVIDER_DISPATCH_ENABLED): leave every job as it is.
    if (!deps.config.executionEnabled) return { skipped: 'dispatch_disabled' };
    busy = true;
    try {
      if (storyAtom.enabled) await storyAtom.probe();
      const scan = await repo.queueScan(20);
      let collected = 0, started = 0;
      for (const r of scan.running) {
        try { await collectProviderJob(ctxFor(r.owner_user_id), { project_id: r.project_id, job_id: r.job_id, wait_seconds: 0 }); collected++; }
        catch (error) { log({ event: 'queue_collect_failed', job_id: r.job_id, code: error.message }); }
      }
      if (storyAtom.isDown()) {
        for (const q of scan.queued) await storyAtom.noteOutage(q.owner_user_id, q.project_id).catch(() => {});
        return { collected, started, held: scan.queued.length };
      }
      for (const q of scan.queued) {
        const ctx = ctxFor(q.owner_user_id);
        try { await executeProviderJob(ctx, { project_id: q.project_id, job_id: q.job_id, expected_version: q.version }); started++; }
        catch (error) {
          if (error.message === 'parent_not_ready') {
            const r = await requeueWaiting(ctx, q, { tried }).catch(e => ({ error: e.message }));
            if (!r.skipped && !r.blocked) log({ event: 'queue_parent_waiting', job_id: q.job_id, ...r });
            if (r.blocked && !flagged.has(q.job_id)) {
              flagged.add(q.job_id);
              log({ event: 'queue_parent_blocked', job_id: q.job_id, reason: r.blocked.reason, parent_job_id: r.blocked.parent_job_id ?? null });
              await storyAtom.raiseFlag(q.owner_user_id, { project_id: q.project_id, kind: 'provider_failure', node: r.blocked.node ?? null,
                message: 'Job ' + q.job_id + ' is blocked. ' + blockedSentence(r.blocked) + ' Review the wave (review_results) and redo both.' }).catch(() => {});
            }
            // A re-prepare the wave refuses (the item's jobs used up, say) would otherwise retry quietly forever: flag it once (blind audit).
            if (r.error && !flagged.has(q.job_id)) {
              flagged.add(q.job_id);
              await storyAtom.raiseFlag(q.owner_user_id, { project_id: q.project_id, kind: 'provider_failure', node: null,
                message: 'An approved media job (' + q.job_id + ') is waiting for its parent picture and could not be prepared again (' + (WAVE_REFUSALS.has(r.error) ? r.error : 'internal error') + '). Nothing was spent.' }).catch(() => {});
            }
            continue;
          }
          log({ event: 'queue_dispatch_failed', job_id: q.job_id, code: error.message });
          // Failures before the durable claim are retried on later ticks. Once claimed, executeProviderJob records ambiguity and returns;
          // queue scans no longer include that job, so an unknown provider outcome is never blindly resubmitted.
          const timedOut = !TRANSIENT.has(error.message) && transientDispatch(error.message);
          if (timedOut) timeouts.set(q.job_id, (timeouts.get(q.job_id) ?? 0) + 1);
          if (transientDispatch(error.message) && !(timedOut && timeouts.get(q.job_id) > 10)) continue;
          timeouts.delete(q.job_id);
          // Never submitted, so nothing was spent: cancel it and flag it (01 rule 3). The item can be requested again.
          await cancelProviderJob(ctx, { project_id: q.project_id, job_id: q.job_id, expected_version: q.version }).catch(() => {});
          await storyAtom.raiseFlag(q.owner_user_id, { project_id: q.project_id, kind: 'provider_failure', node: null,
            message: 'An approved media job (' + q.job_id + ') could not be submitted (' + error.message + '). Nothing was spent.' }).catch(() => {});
        }
      }
      if (storyAtom.enabled && !storyAtom.isDown()) await storyAtom.flush();
      return { collected, started, held: 0 };
    } finally { busy = false; }
  }
  return {
    tick,
    start(intervalMs = 5000) { if (!timer) { timer = setInterval(() => { void tick().catch(error => log({ event: 'queue_tick_failed', code: error.message })); }, intervalMs); timer.unref?.(); } },
    stop() { if (timer) { clearInterval(timer); timer = null; } },
  };
}
