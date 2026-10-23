// PREGRAPH. Stage 1: one single-shot, tool-free worker per 25-word time point through cli-route (rolling pool, cap
// configurable, default 10). Each worker fills the real Story Atom extract form; the answer is saved by job id the moment
// it returns; Story Atom applies them strictly in order as the only writer. Stage 2: one agent runs Story Atom's own loop
// (cleanup, L5, living stage, validator) through the project's local Story Atom MCP.
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { sa, cr, ROOTS } from './deps.mjs';

export const STAGE1_DEFAULTS = { provider: 'codex', model: 'gpt-6-luna', effort: 'medium', cap: 10 };
const ALLOWED_EFFORT = new Set(['medium', 'high', 'xhigh']);   // the app never offers low/minimal

const readForms = text => { const s = text.indexOf('{'), e = text.lastIndexOf('}'); if (s < 0 || e <= s) return null; try { return JSON.parse(text.slice(s, e + 1)); } catch { return null; } };

export async function runStage1(rt, { providers, model, effort, cap, limit, router, emit = () => {}, signal } = {}) {
  const { extractJobsFor, applyInOrder } = await sa('service/sa/local-extract.mjs');
  const { WorkerPool } = await cr('scheduler/worker-pool.js');
  const pid = rt.saProjectId();
  if (!pid) throw Object.assign(new Error('NO_SOURCE'), { status: 409 });
  const prov = providers?.length ? providers : [STAGE1_DEFAULTS.provider];
  const mdl = model || STAGE1_DEFAULTS.model;
  const eff = ALLOWED_EFFORT.has(effort) ? effort : STAGE1_DEFAULTS.effort;
  const outDir = path.join(rt.dir, '.morpheus', 'stage1');
  fs.mkdirSync(outDir, { recursive: true });
  const scratch = fs.mkdtempSync(path.join(os.tmpdir(), 'morpheus-stage1-'));   // empty working folder for workers

  let jobs = await extractJobsFor(rt.store, pid);
  const total = (await rt.store.list('sa_time_points', { project_id: pid })).length;
  const alreadyExtracted = total - jobs.length;
  if (Number(limit) > 0) jobs = jobs.slice(0, Number(limit));   // the next N points in order (a later run continues from there)
  const filled = new Map();
  // resume: answers already saved for points not yet applied are used as-is (no second model call)
  for (const j of jobs) { try { const s = JSON.parse(fs.readFileSync(path.join(outDir, j.time_point + '.json'), 'utf8')); if (s.forms) filled.set(j.time_point, s.forms); } catch {} }
  const todo = jobs.filter(j => !filled.has(j.time_point));
  const byTp = new Map(jobs.map(j => [j.time_point, j]));
  let applied = alreadyExtracted, thisRun = 0, written = 0, rejected = 0, live = 0, peak = 0;
  emit({ type: 'stage1_start', total, remaining: jobs.length, from_saved: filled.size, cap: cap || STAGE1_DEFAULTS.cap, provider: prov, model: mdl, effort: eff });

  let chain = Promise.resolve();
  const drain = () => (chain = chain.then(async () => {
    const r = await applyInOrder(rt.store, pid, filled);
    for (const a of r.applied) { applied++; thisRun++; written += a.written; rejected += a.rejected; }
    if (r.applied.length) emit({ type: 'stage1_progress', applied, this_run: thisRun, total, written, rejected, live, graph_changed: true });
  }));
  drain();

  const pool = new WorkerPool({
    providers: prov, maxConcurrent: cap || STAGE1_DEFAULTS.cap, progressFile: path.join(outDir, 'pool.json'),
    onEvent: e => { if (e.type !== 'start' && e.type !== 'done') emit({ type: 'stage1_pool', ...e }); },
    executor: async (item, provider) => {
      if (signal?.aborted) return { ok: false, error: 'cancelled' };
      live++; peak = Math.max(peak, live);
      try {
        const { instructions, ...payload } = byTp.get(item.id);
        const r = await router.call({ id: 'stage1-' + provider, provider, mode: 'single-call', model: provider === STAGE1_DEFAULTS.provider ? mdl : undefined,
          reasoningEffort: provider === STAGE1_DEFAULTS.provider ? eff : undefined, isolated: true, toolless: true, cwd: scratch, systemInstruction: instructions }, JSON.stringify(payload));
        if (r.status !== 'ok') return { ok: false, needsAuth: r.status === 'needs_auth', error: r.error?.message };
        const forms = readForms(r.text);
        fs.writeFileSync(path.join(outDir, item.id + '.json'), JSON.stringify({ job: item.id, provider, saved_at: new Date().toISOString(), forms, raw: forms ? undefined : r.text }));
        if (!forms) return { ok: false, error: 'unreadable form' };
        filled.set(item.id, forms); drain();
        return { ok: true };
      } catch (e) { return { ok: false, error: String(e?.message ?? e) }; } finally { live--; }
    },
  });
  const res = await pool.run(todo.map(j => ({ id: j.time_point, input: '' })));
  for (const f of res.flagged) filled.set(f.id ?? f, null);   // flagged: empty submit keeps order; the gap stays visible as a flag
  drain(); await chain;
  fs.rmSync(scratch, { recursive: true, force: true });
  const summary = { type: 'stage1_done', total, applied, this_run: thisRun, written, rejected, flagged: res.flagged.length, peak_live: peak };
  emit(summary);
  return summary;
}

/** Stage 2: the chosen model runs Story Atom's own loop to SATISFIED (or a real blocker) through the local MCP. */
export async function runStage2(rt, { provider, model, effort, router, emit = () => {} } = {}) {
  const { localMcpServers } = await cr('project/local-mcp.js');
  const pid = rt.saProjectId();
  if (!pid) throw Object.assign(new Error('NO_SOURCE'), { status: 409 });
  const mcpServers = { 'story-atom': localMcpServers({ projectDir: rt.dir, storyAtomRoot: ROOTS.storyAtom, morpheusRoot: ROOTS.morpheus })['story-atom'] };
  emit({ type: 'stage2_start', provider, model: model || null });
  // A model session can hang on its provider stream with no output and no graph writes. Work runs in bounded rounds:
  // a round is aborted after IDLE_MS with neither CLI output nor a change in the job, and the next round resumes from
  // the saved graph. The loop ends at done, after two rounds in a row without progress, or after MAX_ROUNDS.
  const IDLE_MS = 12 * 60 * 1000, ROUND_MS = 90 * 60 * 1000, MAX_ROUNDS = 12;
  const mark = async () => {
    const j = await rt.pass.currentJob(rt.store, pid);
    let v = j.validation; try { if (typeof v === 'string') v = JSON.parse(v); } catch {}
    return { j, key: JSON.stringify([j.stage, Boolean(j.done), j.job?.id ?? j.job?.job_id ?? null, v?.rejects ?? null, v?.checked ?? null]) };
  };
  let last = (await mark()).key, lastActivity = Date.now(), ctl = null;
  const timer = setInterval(async () => {
    try {
      const { j, key } = await mark();
      if (key !== last) { last = key; lastActivity = Date.now(); }
      emit({ type: 'stage2_progress', stage: j.stage, job: j.job, graph_changed: true });
      if (ctl && !ctl.signal.aborted && Date.now() - lastActivity > IDLE_MS) { emit({ type: 'stage2_idle_abort', idle_min: IDLE_MS / 60000 }); ctl.abort(); }
    } catch {}
  }, 5000);
  const build = { id: 'stage2-' + provider, provider, mode: 'single-call', model, reasoningEffort: effort, isolated: true, mcpServers, cwd: rt.dir, timeoutMs: ROUND_MS,
      systemInstruction: 'You are running the Story Atom graph workflow for one local project. Use only the story-atom tools. Follow the Story Atom skill exactly (read story_atom_skill first). '
        + 'Every write must be supported by the source text of the time points it names: read the source before linking. '
        + 'A parent (born_from), speaker, owner or merge must be the one the text shows. Never assign a default or catch-all parent, '
        + 'never credit lines to a speaker the text does not show, and never link everything to one node to satisfy the validator: '
        + 'an unsupported link is worse than an open flag. When the text cannot settle it, leave the node flagged and say so.' };
  const prompt = `Continue project ${pid} with story_atom_next and story_atom_submit until the graph returns done:true, or stop at a real blocker. The extract stage is already complete. `
      + 'Do each job exactly as its own instructions say, window by window. Story Atom has no merge operation, and none is needed: when two nodes are the same person, place '
      + 'or thing under different names, keep the fuller one, point the references the text supports at it through the normal forms, then retire the other with node_retire '
      + '(naming the kept node as its replacement). A duplicate you cannot resolve from the text stays as an open flag and the loop continues; it is never a reason to stop. '
      + 'Some nodes are extraction errors rather than story elements: placeholders (unknown, unspecified, here, below), a body part or a group of characters filed as a prop or location, '
      + 'or the same object filed under the wrong kind (a desk as a location when a desk prop exists). Do not give such a node a parent to clear its flag. Remove it from the time points '
      + 'that reference it through the time_point form, then retire it with node_retire, naming the correct node as replacement when one exists. '
      + 'Report the final counts, which nodes you retired as duplicates, and the flags you left open.';
  const resume = ' An earlier session already did part of this work and was stopped. Call story_atom_next for the current job and continue from it; do not redo accepted work.';
  const rounds = [];
  let r = null, stale = 0;
  try {
    for (let round = 1; round <= MAX_ROUNDS; round++) {
      const before = (await mark()).key;
      ctl = new AbortController(); lastActivity = Date.now();
      try {
        r = await router.call(build, { userInput: prompt + (round > 1 ? resume : ''), signal: ctl.signal, onStdoutChunk: () => { lastActivity = Date.now(); } });
      } catch (err) { r = { status: ctl.signal.aborted ? 'aborted_idle' : 'failed', error: String(err?.message || err) }; }
      if (ctl.signal.aborted && r.status !== 'aborted_idle') r = { ...r, status: 'aborted_idle' };
      ctl = null;
      const { j, key } = await mark();
      const progressed = key !== before;
      rounds.push({ round, status: r.status, progressed });
      emit({ type: 'stage2_round', round, status: r.status, stage: j.stage, done: Boolean(j.done), progressed });
      if (j.done) break;
      stale = progressed ? 0 : stale + 1;
      if (stale >= 2) break;
    }
    const j = await rt.pass.currentJob(rt.store, pid);
    const out = { type: 'stage2_done', status: r?.status, stage: j.stage, done: Boolean(j.done), rounds, text: r?.text?.slice(0, 4000), error: r?.error };
    emit(out);
    return out;
  } finally { clearInterval(timer); }
}
