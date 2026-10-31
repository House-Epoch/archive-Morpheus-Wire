// Skill: graph-enrichment. The Studio side only: it asks Story Atom to enrich the built graph (look, wardrobe, condition continuity,
// locations, motion) and follows the run to its end. The engine, its prompts and every graph write live in Story Atom
// (story_atom_enrich_start); nothing here reads, checks or corrects what it wrote.
// client.call(name, args) -> the tool's structured result (the Studio wraps its Story Atom session with unwrap).

export const GRAPH_ENRICHMENT = {
  name: 'graph-enrichment',
  description: 'Fills the built story graph with what the source shows or implies: each cast member\'s look, outfits, condition changes, how places look scene by scene, and how people move. Runs in the background after the build; rerun or read status on request.',
  input_schema: {
    type: 'object',
    properties: {
      project_id: { type: 'string' },
      action: { type: 'string', enum: ['start', 'status'] },
      force: { type: 'boolean', description: 'Run again after an earlier enrichment finished.' },
    },
    required: ['project_id', 'action'],
  },
};

const invalid = () => Object.assign(new Error('invalid_request'), { code: 'invalid_request' });
const sleepFor = (ms, signal) => new Promise(resolve => {
  const t = setTimeout(resolve, ms);
  signal?.addEventListener('abort', () => { clearTimeout(t); resolve(); }, { once: true });
});
// A failed poll is not a failed run: transport errors are retried for outageMs (same rule as studio/story-atom-build.mjs).
const transient = e => !e?.rpcError && e?.status !== 401 && e?.status !== 403 && e?.name !== 'AbortError';

/** The pre-graph's terminal status that starts enrichment: only a saved, confirmed graph ('done'), nothing else, unless switched off. */
export const shouldAutostartEnrichment = ({ status, env = {} } = {}) => status === 'done' && env.GRAPH_ENRICH_AUTOSTART !== '0';

/**
 * Starts the enrichment run for a project and polls story_atom_run to its end (every pollMs).
 * Returns { status: 'done'|'blocked'|'stopped', run, enrichment, already_done? }; throws on a failed run. report(e) gets
 * { type: 'enrich_started', run, status }, { type: 'enrich_progress', stage } and the outage / resume events.
 * A run Story Atom marks RUN_INTERRUPTED (a deploy restarted it) is started again after graceMs, up to maxResumes times.
 */
export async function startEnrichment({ client, project_id, force = false, report = () => undefined, signal, pollMs = 5000, sleep = sleepFor,
  outageMs = 60000, graceMs = 30000, maxResumes = 3, now = Date.now } = {}) {
  if (!client || typeof client.call !== 'function' || typeof project_id !== 'string' || !project_id) throw invalid();
  const startArgs = { project_id, ...(force ? { force: true } : {}) };
  const started = await client.call('story_atom_enrich_start', startArgs);
  let run = started?.run;
  if (!run) throw new Error('story_atom_enrich_start: no run');
  report({ type: 'enrich_started', run, status: started.status ?? 'running' });
  const already = started.status === 'done' && !force;
  let downSince = null, resumes = 0, stage = null;
  for (;;) {
    if (signal?.aborted) return { status: 'stopped', run, enrichment: null };
    let r;
    try { r = (await client.call('story_atom_run', { run })) ?? {}; }
    catch (error) {
      if (signal?.aborted) continue;
      if (!transient(error)) throw error;
      if (downSince === null) { downSince = now(); report({ type: 'enrich_unreachable', run, reason: String(error?.message ?? error).slice(0, 200) }); }
      if (now() - downSince >= outageMs) throw new Error('story_atom_unreachable: ' + String(error?.message ?? error).slice(0, 200));
      await sleep(Math.min(pollMs, 5000), signal);
      continue;
    }
    if (downSince !== null) { report({ type: 'enrich_back', run, down_ms: now() - downSince }); downSince = null; }
    if (r.stage && r.stage !== stage) { stage = r.stage; report({ type: 'enrich_progress', stage }); }
    if (r.status === 'failed' && r.error === 'RUN_INTERRUPTED' && resumes < maxResumes) {
      resumes++;
      report({ type: 'enrich_interrupted', run, resume: resumes });
      await sleep(graceMs, signal);
      if (signal?.aborted) continue;
      const again = await client.call('story_atom_enrich_start', startArgs);
      if (!again?.run) throw new Error('story_atom_enrich_start: no run');
      run = again.run;
      report({ type: 'enrich_resumed', run, resume: resumes });
      continue;
    }
    if (r.status === 'failed') throw new Error(String(r.error?.message ?? r.error ?? 'enrichment_failed'));
    if (r.done && r.result?.blocked) return { status: 'blocked', run, enrichment: r.result?.enrichment ?? null, reason: r.result?.abort ?? r.result?.reason ?? null };
    if (r.done || r.status === 'done') return { status: 'done', run, enrichment: r.result?.enrichment ?? null, ...(already ? { already_done: true } : {}) };
    await sleep(pollMs, signal);
  }
}

/** One read of a run for the chat: { status, run, enrichment, error }. No polling. */
export async function enrichmentStatus({ client, run } = {}) {
  if (!client || typeof client.call !== 'function' || typeof run !== 'string' || !run) throw invalid();
  const r = (await client.call('story_atom_run', { run })) ?? {};
  const status = r.status === 'failed' ? 'failed' : r.done || r.status === 'done' ? 'done' : 'running';
  return { status, run, enrichment: r.result?.enrichment ?? null, ...(status === 'failed' ? { error: String(r.error?.message ?? r.error ?? 'enrichment_failed') } : {}) };
}

/**
 * The chat's entry (skill tool, action run): ctx.enrichment is bound to this person by studio/skill-ops.mjs skillToolCtx.
 * input { action: 'start'|'status', force? }; the project is the chat's open project. start answers at once (the run goes on
 * in the background and the chat gets a notice when it ends).
 */
export async function graphEnrichment({ ctx, action, force, project_id } = {}) {
  const project = project_id ?? ctx?.project;
  if (!ctx?.enrichment || typeof project !== 'string' || !project) throw invalid();
  if (action === 'start') return ctx.enrichment.start(project, { force: force === true });
  if (action === 'status') return ctx.enrichment.status(project);
  throw invalid();
}
