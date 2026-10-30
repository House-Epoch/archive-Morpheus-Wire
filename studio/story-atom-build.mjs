// The graph build, run by Story Atom itself (PLAN-009 step 3; story-atom#43): the Studio only asks for it and reads its progress.
// story_atom_pregraph_start {project_id} answers at once with { run }; story_atom_run {run} reports { status, job, done, result?,
// error?, graph_status, graph_readback }. The Studio reports durable readback separately from workflow completion.

/** True when Story Atom offers its cloud build tool. */
export const offersBuild = tools => Array.isArray(tools) && tools.some(t => t?.name === 'story_atom_pregraph_start');

const sleepFor = (ms, signal) => new Promise(resolve => {
  const t = setTimeout(resolve, ms);
  signal?.addEventListener('abort', () => { clearTimeout(t); resolve(); }, { once: true });
});

// A poll that fails on the way is not a failed build (2026-10-30: one Railway 502 "Application failed to respond" during a Story
// Atom restart ended a build): transport failures and HTTP errors are retried for outageMs. A Story Atom tool error (rpcError),
// a refused sign-in or a stop is never retried here.
const transient = e => !e?.rpcError && e?.status !== 401 && e?.status !== 403 && e?.name !== 'AbortError';

/**
 * Starts Story Atom's build for an existing project and polls it to its end. call(name, args) -> the tool's structured result.
 * report(e) receives { type: 'build_started', run }, { type: 'build_job', job } on each new job, and { type: 'mvg' } once
 * the graph is saved. Cursor completion alone is not a saved graph. Returns { result } in the shape the Studio's run state keeps.
 * A run Story Atom marks RUN_INTERRUPTED (a deploy restarted it mid-build) is started again after graceMs, up to maxResumes times:
 * the new run picks up at Story Atom's cursor and reads every answered model call from its receipt (story-atom build_resilience).
 */
export async function runStoryAtomBuild({ call, project, retryTaskKey = null, report = () => undefined, signal, pollMs = 5000, sleep = sleepFor,
  outageMs = 60000, graceMs = 30000, maxResumes = 3, now = Date.now }) {
  const startTool = retryTaskKey ? 'story_atom_pregraph_retry' : 'story_atom_pregraph_start';
  const startArgs = retryTaskKey ? { project_id: project, task_key: retryTaskKey } : { project_id: project };
  const started = await call(startTool, startArgs);
  let run = started?.run;
  if (!run) throw new Error(startTool + ': no run');
  report({ type: 'build_started', run });
  let job = null, stage = null, downSince = null, resumes = 0;
  for (;;) {
    if (signal?.aborted) return { result: { done: false, stopped: true, run } };
    let r;
    try { r = (await call('story_atom_run', { run })) ?? {}; }
    catch (error) {
      if (signal?.aborted) continue;
      if (!transient(error)) throw error;
      if (downSince === null) { downSince = now(); report({ type: 'story_atom_unreachable', run, reason: String(error?.message ?? error).slice(0, 200) }); }
      if (now() - downSince >= outageMs) throw new Error('story_atom_unreachable: ' + String(error?.message ?? error).slice(0, 200));
      await sleep(Math.min(pollMs, 5000), signal);
      continue;
    }
    if (downSince !== null) { report({ type: 'story_atom_back', run, down_ms: now() - downSince }); downSince = null; }
    if ((r.job && r.job !== job) || (r.stage && r.stage !== stage)) {
      if (r.job) job = r.job;
      if (r.stage) stage = r.stage;
      report({ type: 'build_job', ...(job != null ? { job } : {}), ...(r.stage ? { stage: r.stage } : {}) });
    }
    if (r.status === 'failed' && r.error === 'RUN_INTERRUPTED' && resumes < maxResumes) {
      // The old process may still be finishing its last writes for a moment; the new run starts after it is gone.
      resumes++;
      report({ type: 'build_interrupted', run, resume: resumes });
      await sleep(graceMs, signal);
      if (signal?.aborted) continue;
      const again = await call('story_atom_pregraph_start', { project_id: project });
      if (!again?.run) throw new Error('story_atom_pregraph_start: no run');
      run = again.run;
      report({ type: 'build_resumed', run, resume: resumes, ...(again.already_running ? { already_running: true } : {}) });
      continue;
    }
    if (r.status === 'failed') throw new Error(String(r.error?.message ?? r.error ?? 'build_failed'));
    // The engine stopped the build (a refused sign-in, an empty quota, a spent call budget): the run ended but the build is not done.
    // The abort code and reason travel on so the Studio reports it failed.
    if (r.done && (r.result?.blocked || r.workflow_graph_status === 'blocked')) {
      return { result: { ...(r.result ?? {}), done: false, blocked: true, graph_status: 'blocked', run } };
    }
    if (r.done || r.status === 'done') {
      const graphReadback = r.graph_readback ?? r.result?.graph_readback ?? null;
      const saved = graphReadback?.status === 'saved' && Number(graphReadback?.counts?.nodes) > 0;
      if (saved) report({ type: 'mvg' });
      return { result: {
        ...(r.result ?? {}), done: Boolean(r.result?.done ?? r.done), workflow_done: true,
        graph_status: saved ? 'satisfied' : graphReadback?.status === 'empty' ? 'empty' : 'persistence_pending',
        graph_readback: graphReadback ? { status: graphReadback.status, counts: graphReadback.counts ?? {} } : null,
        run,
      } };
    }
    await sleep(pollMs, signal);
  }
}
