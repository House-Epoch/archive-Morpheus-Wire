// The graph build, run by Story Atom itself (PLAN-009 step 3; story-atom#43): the Studio only asks for it and reads its progress.
// story_atom_pregraph_start {project_id} answers at once with { run }; story_atom_run {run} reports { status, job, done, result?,
// error?, graph_status }. The Studio holds no engine code for this path: it reports what Story Atom says, as it says it.

/** True when Story Atom offers its build tool (the deployed tool's presence; the Studio's own engine copy runs otherwise). */
export const offersBuild = tools => Array.isArray(tools) && tools.some(t => t?.name === 'story_atom_pregraph_start');

const sleepFor = (ms, signal) => new Promise(resolve => {
  const t = setTimeout(resolve, ms);
  signal?.addEventListener('abort', () => { clearTimeout(t); resolve(); }, { once: true });
});

/**
 * Starts Story Atom's build for an existing project and polls it to its end. call(name, args) -> the tool's structured result.
 * report(e) receives { type: 'build_started', run }, { type: 'build_job', job } on each new job, and { type: 'mvg' } once
 * the graph is satisfied. Returns { result } in the shape the Studio's run state keeps: { done, graph_status, time_points, ... }.
 */
export async function runStoryAtomBuild({ call, project, report = () => undefined, signal, pollMs = 5000, sleep = sleepFor }) {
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
      if (r.graph_status === 'satisfied') report({ type: 'mvg' });
      return { result: { ...(r.result ?? {}), done: Boolean(r.result?.done ?? r.done), graph_status: r.graph_status ?? null, run } };
    }
    await sleep(pollMs, signal);
  }
}
