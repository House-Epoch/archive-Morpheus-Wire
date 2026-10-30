// The graph build, run by Story Atom itself (PLAN-009 step 3; story-atom#43): the Studio only asks for it and reads its progress.
// story_atom_pregraph_start {project_id} answers at once with { run }; story_atom_run {run} reports { status, job, done, result?,
// error?, graph_status, graph_readback }. The Studio reports durable readback separately from workflow completion.

/** True when Story Atom offers its cloud build tool. */
export const offersBuild = tools => Array.isArray(tools) && tools.some(t => t?.name === 'story_atom_pregraph_start');

const sleepFor = (ms, signal) => new Promise(resolve => {
  const t = setTimeout(resolve, ms);
  signal?.addEventListener('abort', () => { clearTimeout(t); resolve(); }, { once: true });
});

/**
 * Starts Story Atom's build for an existing project and polls it to its end. call(name, args) -> the tool's structured result.
 * report(e) receives { type: 'build_started', run }, { type: 'build_job', job } on each new job, and { type: 'mvg' } once
 * the graph is saved. Cursor completion alone is not a saved graph. Returns { result } in the shape the Studio's run state keeps.
 */
export async function runStoryAtomBuild({ call, project, retryTaskKey = null, report = () => undefined, signal, pollMs = 5000, sleep = sleepFor }) {
  const startTool = retryTaskKey ? 'story_atom_pregraph_retry' : 'story_atom_pregraph_start';
  const startArgs = retryTaskKey ? { project_id: project, task_key: retryTaskKey } : { project_id: project };
  const started = await call(startTool, startArgs);
  const run = started?.run;
  if (!run) throw new Error(startTool + ': no run');
  report({ type: 'build_started', run });
  let job = null, stage = null;
  for (;;) {
    if (signal?.aborted) return { result: { done: false, stopped: true, run } };
    const r = (await call('story_atom_run', { run })) ?? {};
    if ((r.job && r.job !== job) || (r.stage && r.stage !== stage)) {
      if (r.job) job = r.job;
      if (r.stage) stage = r.stage;
      report({ type: 'build_job', ...(job != null ? { job } : {}), ...(r.stage ? { stage: r.stage } : {}) });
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
