// The graph build, run by Story Atom itself (PLAN-009 step 3; story-atom#43): the Studio only asks for it and reads its progress.
// story_atom_pregraph_start {project_id} answers at once with { run }; story_atom_run {run} reports { status, job, done, result?,
// error?, graph_status, graph_readback }. The Studio reports durable readback separately from workflow completion.

/** True when Story Atom offers its build tool (the deployed tool's presence; the Studio's own engine copy runs otherwise). */
export const offersBuild = tools => Array.isArray(tools) && tools.some(t => t?.name === 'story_atom_pregraph_start');

const sleepFor = (ms, signal) => new Promise(resolve => {
  const t = setTimeout(resolve, ms);
  signal?.addEventListener('abort', () => { clearTimeout(t); resolve(); }, { once: true });
});

const readbackOf = r => r?.graph_readback ?? r?.result?.graph_readback ?? null;
const isSaved = gb => gb?.status === 'saved' && Number(gb?.counts?.nodes) > 0;

export const REPOLL_DELAYS_MS = [3000, 6000, 12000, 24000, 30000];

/**
 * Starts Story Atom's build for an existing project and polls it to its end. call(name, args) -> the tool's structured result.
 * report(e) receives { type: 'build_started', run }, { type: 'build_job', job } on each new job, and { type: 'mvg' } once
 * the graph is saved. Cursor completion alone is not a saved graph. When the run is done but the readback is not saved, story_atom_run is re-polled with backoff (repollDelaysMs) first; an
 * unsaved readback with workflow_graph_status 'satisfied' is persistence_pending, never 'empty'. Returns { result } in the shape the Studio's run state keeps.
 */
export async function runStoryAtomBuild({ call, project, report = () => undefined, signal, pollMs = 5000, sleep = sleepFor, repollDelaysMs = REPOLL_DELAYS_MS }) {
  const started = await call('story_atom_pregraph_start', { project_id: project });
  const run = started?.run;
  if (!run) throw new Error('story_atom_pregraph_start: no run');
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
    if (r.done || r.status === 'done') {
      let last = r;
      let graphReadback = readbackOf(last);
      // The readback can lag the run (eventual consistency): re-poll with backoff before trusting an unsaved readback.
      for (let i = 0; i < repollDelaysMs.length && !isSaved(graphReadback); i++) {
        await sleep(repollDelaysMs[i], signal);
        if (signal?.aborted) return { result: { done: false, stopped: true, run } };
        last = (await call('story_atom_run', { run })) ?? {};
        if (last.status === 'failed') throw new Error(String(last.error?.message ?? last.error ?? 'build_failed'));
        graphReadback = readbackOf(last) ?? graphReadback;
      }
      const saved = isSaved(graphReadback);
      const workflowStatus = last.workflow_graph_status ?? last.result?.workflow_graph_status ?? r.workflow_graph_status ?? r.result?.workflow_graph_status ?? null;
      if (saved) report({ type: 'mvg' });
      return { result: {
        ...(last.result ?? r.result ?? {}), done: Boolean((last.result ?? r.result)?.done ?? last.done ?? r.done), workflow_done: true,
        graph_status: saved ? 'satisfied'
          : workflowStatus === 'satisfied' ? 'persistence_pending'
          : graphReadback?.status === 'empty' ? 'empty' : 'persistence_pending',
        ...(workflowStatus != null ? { workflow_graph_status: workflowStatus } : {}),
        graph_readback: graphReadback ? { status: graphReadback.status, counts: graphReadback.counts ?? {} } : null,
        run,
      } };
    }
    await sleep(pollMs, signal);
  }
}
