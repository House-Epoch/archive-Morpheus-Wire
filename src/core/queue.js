import { cancelProviderJob, collectProviderJob, executeProviderJob } from './execution/jobs.js';

// The media job queue. Admission and the newest-request-wins rule live in SQL (mwcp_execution prepare + mwcp_usurp):
// a newer request for the same output cancels an older one still queued; one already running finishes and its result
// lands in version history in request order. This runner moves approved jobs to the provider and collects results.
//
// Story Atom down (07): the jobs already running still finish and their results are stored, with their links held;
// nothing new starts; after a minute each affected project gets a held flag. When Story Atom returns the held links and
// flags are delivered and the queue resumes.
const TRANSIENT = new Set(['REBUILD_WAITING', 'story_atom_unavailable', 'provider_unavailable', 'provider_dispatch_disabled', 'Database unavailable', 'Storage unavailable']);

// Event logging is optional: callers without a logger get a silent one.
const QUIET = { warn() {}, error: () => null };

export function queueRunner(deps) {
  const { repo, storyAtom, log = () => {} } = deps;
  const obs = deps.obs ?? QUIET;
  const ctxFor = owner => ({ ...deps, owner, identity: { owner, scopes: [] } });
  let timer = null, busy = false;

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
        catch (error) {
          log({ event: 'queue_collect_failed', job_id: r.job_id, code: error.message });
          obs.error('media.job_failed', error, { job_id: r.job_id, step: 'queue_collect' });
        }
      }
      if (storyAtom.isDown()) {
        for (const q of scan.queued) await storyAtom.noteOutage(q.owner_user_id, q.project_id).catch(() => {});
        return { collected, started, held: scan.queued.length };
      }
      for (const q of scan.queued) {
        const ctx = ctxFor(q.owner_user_id);
        try { await executeProviderJob(ctx, { project_id: q.project_id, job_id: q.job_id, expected_version: q.version }); started++; }
        catch (error) {
          log({ event: 'queue_dispatch_failed', job_id: q.job_id, code: error.message });
          if (TRANSIENT.has(error.message)) { obs.warn('media.job', { job_id: q.job_id, step: 'queue_dispatch', reason: String(error.message).slice(0, 300) }); continue; }
          obs.error('media.job_failed', error, { job_id: q.job_id, step: 'queue_dispatch' });
          // Never submitted, so nothing was spent: cancel it and flag it (01 rule 3). The item can be requested again.
          await cancelProviderJob(ctx, { project_id: q.project_id, job_id: q.job_id, expected_version: q.version })
            .catch(cancelError => obs.error('media.job_failed', cancelError, { job_id: q.job_id, step: 'queue_cancel' }));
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
