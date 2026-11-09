const clone = value => value == null ? value : JSON.parse(JSON.stringify(value));
const retryable = error => !error?.buildAbort && (error?.transport === true || error?.status === 429 || error?.status >= 500);

// A project-scoped durable task ledger. CAS updates persist the claim before any provider request,
// and a claim left in flight by a restart is never automatically replayed, except by the run that picks up that
// interrupted build (reclaimInFlight): there the lost call counts as an attempt and is made once more within the cap.
// retryFailed (a start after a blocked or failed build, or a retry with no task key; EJ 2026-11-05: hundreds of failed calls
// could only be retried one key at a time): every call that failed, or was left in flight, by an earlier run gets one new
// generation of two tries. Calls this run claimed itself keep the ordinary cap.
export function createProviderTaskLedger({ store, project_id, retryTaskKey = null, retryFailed = false, recoveryOnly = false, reclaimInFlight = false, sleep = ms => new Promise(resolve => setTimeout(resolve, ms)) }) {
  const keyOf = task_key => ({ project_id, task_key });
  const manualGenerations = new Map();   // task key -> the generation this run opened for it
  const usedKeys = new Set();
  const recoveryMisses = new Map();
  const ownClaims = new Set();   // keys this ledger has in flight: never reclaimed from itself
  let reclaimed = 0;

  async function claim(task_key, request_hash, callType) {
    for (;;) {
      let row = await store.get('sa_provider_tasks', keyOf(task_key));
      if (!row) {
        if (recoveryOnly) {
          recoveryMisses.set(task_key, { project_id, task_key, call_type: callType, state: 'missing', error: 'TASK_RECOVERY_CACHE_MISS' });
          throw Object.assign(new Error(`TASK_RECOVERY_CACHE_MISS:${task_key}`), { taskKey: task_key, buildAbort: true });
        }
        try {
          row = await store.insert('sa_provider_tasks', { project_id, task_key, request_hash, generation: 0,
            attempts: 1, total_attempts: 1, state: 'in_flight', result: null, error: null });
          ownClaims.add(task_key);
          return { row, cached: false };
        } catch (error) { if (error.message !== 'CONFLICT') throw error; continue; }
      }
      if (row.request_hash !== request_hash) throw Object.assign(new Error(`TASK_IDENTITY_CONFLICT:${task_key}`), { taskKey: task_key });
      if (row.state === 'succeeded') return { row, cached: true };
      if (recoveryOnly) {
        recoveryMisses.set(task_key, { ...row, call_type: callType, state: 'unavailable', error: 'TASK_RECOVERY_CACHE_MISS' });
        throw Object.assign(new Error(`TASK_RECOVERY_CACHE_MISS:${task_key}`), { taskKey: task_key, buildAbort: true });
      }
      const reclaim = reclaimInFlight && row.state === 'in_flight' && !ownClaims.has(task_key);
      // A call cut off in flight with a try left is reclaimed as that try; anything else an earlier run left failed starts over.
      const manual = retryTaskKey === task_key || (retryFailed && !ownClaims.has(task_key) && !(reclaim && row.attempts < 2));
      if (row.state === 'in_flight' && !manual && !reclaim) throw Object.assign(new Error(`TASK_AMBIGUOUS:${task_key}`), { taskKey: task_key });
      if (row.state !== 'failed' && row.state !== 'in_flight') throw Object.assign(new Error(`TASK_NOT_RETRYABLE:${task_key}`), { taskKey: task_key });
      if (row.attempts >= 2 && !manual) throw Object.assign(new Error(`TASK_RETRY_REQUIRED:${task_key}`), { taskKey: task_key });
      const newManualGeneration = manual && (manualGenerations.get(task_key) !== row.generation || row.state === 'in_flight');
      const patch = newManualGeneration
        ? { generation: row.generation + 1, attempts: 1, total_attempts: row.total_attempts + 1, state: 'in_flight', result: null, error: null }
        : { attempts: row.attempts + 1, total_attempts: row.total_attempts + 1, state: 'in_flight', error: null };
      const claimed = await store.update('sa_provider_tasks', keyOf(task_key), patch,
        { state: row.state, generation: row.generation, attempts: row.attempts, request_hash });
      if (claimed) { if (newManualGeneration) manualGenerations.set(task_key, claimed.generation); if (reclaim) reclaimed++; ownClaims.add(task_key); return { row: claimed, cached: false }; }
    }
  }

  async function finish(task_key, row, patch) {
    const saved = await store.update('sa_provider_tasks', keyOf(task_key), { ...patch, updated_at: new Date().toISOString() },
      { state: 'in_flight', generation: row.generation, attempts: row.attempts, request_hash: row.request_hash });
    if (!saved) throw Object.assign(new Error(`TASK_RECEIPT_CONFLICT:${task_key}`), { taskKey: task_key });
    return saved;
  }

  return {
    async runTask(task_key, request_hash, invoke, { callType = null } = {}) {
      usedKeys.add(task_key);
      let current;
      for (;;) {
        const claimed = await claim(task_key, request_hash, callType);
        if (claimed.cached) return clone(claimed.row.result);
        current = claimed.row;
        try {
          const result = await invoke();
          await finish(task_key, current, { state: 'succeeded', result: clone(result), error: null });
          return result;
        } catch (error) {
          await finish(task_key, current, { state: 'failed', result: null, error: String(error?.message ?? error).slice(0, 500) });
          if (!retryable(error) || current.attempts >= 2) throw Object.assign(error, { taskKey: task_key });
          if (error.retryWaitMs > 0) await sleep(error.retryWaitMs);
        }
      }
    },
    /** How many in-flight claims of an interrupted run this ledger took over (each one call made again). */
    reclaimed: () => reclaimed,
    async failures() {
      const rows = await store.list('sa_provider_tasks', { project_id }, { order: 'updated_at.asc' });
      return [...rows.filter(row => usedKeys.has(row.task_key) && ['failed', 'in_flight'].includes(row.state)), ...recoveryMisses.values()];
    },
  };
}
