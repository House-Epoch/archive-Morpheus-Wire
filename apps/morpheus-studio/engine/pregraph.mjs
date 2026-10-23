// PREGRAPH. Stage 1 is Story Atom's own extract job, fanned out: one lean, tool-free single call per time point through
// cli-route's WorkerPool (rolling pool, cap configurable, default 10). Each call gets Story Atom's job verbatim (instructions,
// source, forms) and returns forms; replies are saved per time point and applied progressively, in order, by Story Atom's
// single writer (applyInOrder). Stage 2 is Story Atom's own loop run by the chat-selected model through the local MCP.
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { sa, cr, ROOTS } from './deps.mjs';

const { lightest } = await cr('models.js');
export const STAGE1_CAP = 10;
/** Time points run on a provider's lightest model at its lowest effort (cli-route models.js). A provider with none (kimi) uses its own default model, no effort override. */
export const lightestFor = provider => { const l = lightest(provider); return { model: l?.model, effort: l?.effort }; };

const pct = (sorted, q) => (sorted.length ? sorted[Math.min(sorted.length - 1, Math.ceil(q * sorted.length) - 1)] : 0);
const readJson = f => { try { return JSON.parse(fs.readFileSync(f, 'utf8')); } catch { return null; } };

/** The first complete JSON object in t (string-aware brace matching), or null. Transport only: trailing text such as a
 *  stray extra '}' (gpt-6-luna often ends a full reply with one) is ignored; the object's content is untouched. */
function firstObject(t) {
  const a = t.indexOf('{');
  if (a < 0) return null;
  let depth = 0, inStr = false, esc = false;
  for (let i = a; i < t.length; i++) {
    const c = t[i];
    if (inStr) { if (esc) esc = false; else if (c === '\\') esc = true; else if (c === '"') inStr = false; continue; }
    if (c === '"') inStr = true;
    else if (c === '{') depth++;
    else if (c === '}' && --depth === 0) { try { return JSON.parse(t.slice(a, i + 1)); } catch { return null; } }
  }
  return null;
}

/** Reply -> forms. Accepts {forms:{...}} or a bare {<kind>: [...]}; tolerates a code fence, surrounding prose or trailing characters. Null when unreadable. */
export function parseForms(text) {
  let t = String(text ?? '').trim();
  const fence = t.match(/```(?:json)?\s*([\s\S]*?)```/i);
  if (fence) t = fence[1].trim();
  let o = null;
  try { o = JSON.parse(t); } catch {
    const a = t.indexOf('{'), z = t.lastIndexOf('}');
    if (a >= 0 && z > a) { try { o = JSON.parse(t.slice(a, z + 1)); } catch { o = firstObject(t); } }
  }
  if (!o || typeof o !== 'object' || Array.isArray(o)) return null;
  return o.forms && typeof o.forms === 'object' && !Array.isArray(o.forms) ? o.forms : o;
}

export async function runStage1(rt, { providers, model, effort, source = 'explicit', cap, limit, router, emit = () => {}, signal } = {}) {
  const { extractJobsFor, applyInOrder } = await sa('service/sa/local-extract.mjs');
  const { WorkerPool } = await cr('scheduler/worker-pool.js');
  const pid = rt.saProjectId();
  if (!pid) throw Object.assign(new Error('NO_SOURCE'), { status: 409 });
  if (!providers?.length) throw Object.assign(new Error('NO_PROVIDER'), { status: 409 });   // the caller derives it (chat selection) or passes an explicit override
  const prov = providers;
  // the conversation's selection runs the time points as given (null model/effort = that CLI's own default); only the
  // default floor (nothing selected) or an extra provider uses the lowest-effort default
  const pick = p => {
    const l = lightestFor(p);
    if (p !== prov[0]) return l;
    return source === 'default_floor' ? { model: model || l.model, effort: effort || l.effort } : { model: model ?? undefined, effort: effort ?? undefined };
  };
  const outDir = path.join(rt.dir, '.morpheus', 'stage1');
  fs.mkdirSync(outDir, { recursive: true });
  const tokensFile = path.join(outDir, 'tokens.jsonl');

  const total = (await rt.store.list('sa_time_points', { project_id: pid })).length;
  const allJobs = await extractJobsFor(rt.store, pid);
  const alreadyExtracted = total - allJobs.length;
  let jobs = allJobs;
  if (Number(limit) > 0) jobs = jobs.slice(0, Number(limit));   // the next N points in order (a later run continues from there)
  if (!jobs.length) {   // everything is already extracted: nothing to do
    const out = { type: 'stage1_done', total, applied: alreadyExtracted, this_run: 0, written: 0, rejected: 0, flagged: 0, peak_live: 0, nothing_to_do: true, graph_changed: true };
    emit(out); return out;
  }

  const filled = new Map();   // time_point -> forms | null (null = flagged, submitted empty so the cursor moves)
  const byTp = new Map(jobs.map(j => [j.time_point, j]));
  for (const j of jobs) {   // resume: saved replies are reused as-is (no second call)
    const s = readJson(path.join(outDir, j.time_point + '.json'));
    if (s && s.forms && !s.flagged) filled.set(j.time_point, s.forms);
  }
  const todo = jobs.filter(j => !filled.has(j.time_point));
  const pc = pick(prov[0]);
  emit({ type: 'stage1_start', total, remaining: jobs.length, from_saved: jobs.length - todo.length, cap: cap || STAGE1_CAP, provider: prov[0], providers: prov, model: pc.model ?? null, effort: pc.effort ?? null, source });

  const scratch = fs.mkdtempSync(path.join(os.tmpdir(), 'morpheus-stage1-'));   // empty working folder for workers
  const calls = [];
  const cancelled = new Set();
  const flaggedSet = new Set();
  let live = 0, peak = 0, appliedRun = 0, written = 0, rejected = 0, done = false;
  // single ordered writer: every save (or flag) chains one applyInOrder, so the graph grows live and in order
  let chain = Promise.resolve();
  const drain = () => (chain = chain.then(async () => {
    const ap = await applyInOrder(rt.store, pid, filled, { written_by: 'morpheus-stage1' });
    if (ap.done) done = true;
    if (ap.applied?.length) {
      appliedRun += ap.applied.length;
      written += ap.applied.reduce((n, a) => n + (a.written || 0), 0);
      rejected += ap.applied.reduce((n, a) => n + (a.rejected || 0), 0);
      emit({ type: 'stage1_progress', applied: alreadyExtracted + appliedRun, total, live, graph_changed: true });
    }
  }).catch(err => { emit({ type: 'stage1_apply_error', error: String(err?.message ?? err) }); }));
  try {
    try { fs.rmSync(path.join(outDir, 'pool.json'), { force: true }); } catch {}   // saved replies are the resume record; a flagged point gets a fresh try next run
    await drain();   // saved replies from an earlier run go in first
    const pool = new WorkerPool({
      providers: prov, maxConcurrent: cap || STAGE1_CAP, maxAttemptsPerItem: 5, progressFile: path.join(outDir, 'pool.json'),
      onEvent: e => {
        if (e.type === 'flagged') {   // retries exhausted: submit this point empty so the gap is visible and the cursor moves
          flaggedSet.add(e.id); filled.set(e.id, null);
          try { fs.writeFileSync(path.join(outDir, e.id + '.json'), JSON.stringify({ time_point: e.id, saved_at: new Date().toISOString(), flagged: true, forms: null, error: e.error ?? null })); } catch {}
          drain();
        }
        if (e.type !== 'start' && e.type !== 'done') emit({ type: 'stage1_pool', ...e });
      },
      executor: async (item, provider, attempt) => {
        // a cancelled run finishes every remaining item at once (marked cancelled, never saved) so the pool drains without retries
        if (signal?.aborted) { cancelled.add(item.id); return { ok: true }; }
        const job = byTp.get(item.id), c = pick(provider), t0 = Date.now();
        live++; peak = Math.max(peak, live);
        let ok = false, usage = null;
        try {
          let r;
          try {
            r = await router.call({ id: 'stage1-' + provider, provider, mode: 'single-call', lean: true, toolless: true, isolated: true, cwd: scratch,
              model: c.model, reasoningEffort: c.effort, systemInstruction: job.instructions + '\n\n' + job.transport },
              { userInput: JSON.stringify({ project_id: pid, job: job.job, time_point: job.time_point, source: job.source, forms: job.forms }), signal });
          } catch (err) {
            if (signal?.aborted) { cancelled.add(item.id); return { ok: true }; }
            return { ok: false, error: String(err?.message ?? err) };
          }
          usage = r.usage ?? null;
          if (signal?.aborted) { cancelled.add(item.id); return { ok: true }; }
          if (r.status !== 'ok') return { ok: false, needsAuth: r.status === 'needs_auth', error: r.error?.message ?? r.status };
          const forms = parseForms(r.text);
          if (!forms) return { ok: false, error: 'unreadable reply' };
          fs.writeFileSync(path.join(outDir, item.id + '.json'), JSON.stringify({ time_point: item.id, provider, model: c.model, effort: c.effort, attempt, saved_at: new Date().toISOString(), flagged: false, forms }));
          filled.set(item.id, forms);
          ok = true;
          await drain();
          return { ok: true };
        } finally {
          live--;
          if (!cancelled.has(item.id)) {
            const rec = { time_point: item.id, provider, model: c.model ?? null, effort: c.effort ?? null, attempt, input: usage?.input ?? null, cached: usage?.cached ?? null, output: usage?.output ?? null, ms: Date.now() - t0, ok };
            calls.push(rec);
            try { fs.appendFileSync(tokensFile, JSON.stringify(rec) + '\n'); } catch { /* log only */ }
          }
        }
      },
    });
    await pool.run(todo.map(j => ({ id: j.time_point, input: '' })));
    await drain();
    if (signal?.aborted) {   // saved replies are kept for the next run
      const out = { type: 'stage1_cancelled', applied: alreadyExtracted + appliedRun, total, remaining: jobs.length - appliedRun, graph_changed: true };
      emit(out); return out;
    }

    const inputs = calls.map(c => c.input).filter(n => typeof n === 'number').sort((a, b) => a - b);
    const by_provider = {};
    for (const c of calls) { const b = (by_provider[c.provider] ??= { calls: 0, input: 0, cached: 0, output: 0 }); b.calls++; b.input += c.input ?? 0; b.cached += c.cached ?? 0; b.output += c.output ?? 0; }
    const tokens = { jobs: todo.length, calls: calls.length, p50_input: pct(inputs, 0.5), p95_input: pct(inputs, 0.95), max_input: inputs.length ? inputs[inputs.length - 1] : 0, over_cap: inputs.filter(n => n > 1000).length,
      // total = input + output per call; over_cap counts are information only
      ...(() => { const t = calls.filter(c => typeof c.input === 'number').map(c => c.input + (c.output ?? 0)).sort((a, b) => a - b);
        return { p50_total: pct(t, 0.5), p95_total: pct(t, 0.95), max_total: t.length ? t[t.length - 1] : 0, over_cap_total: t.filter(n => n > 1000).length }; })(),
      by_provider };
    fs.writeFileSync(path.join(outDir, 'tokens_summary.json'), JSON.stringify(tokens, null, 2));
    const summary = { type: 'stage1_done', total, applied: alreadyExtracted + appliedRun, this_run: appliedRun, written, rejected, flagged: flaggedSet.size, peak_live: peak, done, tokens, graph_changed: true };
    emit(summary);
    return summary;
  } finally { fs.rmSync(scratch, { recursive: true, force: true }); }
}

/** Stage 2: the chosen model runs Story Atom's own loop to done:true (or a real blocker) through the local MCP. */
export async function runStage2(rt, { provider, model, effort, source, router, emit = () => {}, signal } = {}) {
  const { localMcpServers } = await cr('project/local-mcp.js');
  const pid = rt.saProjectId();
  if (!pid) throw Object.assign(new Error('NO_SOURCE'), { status: 409 });
  const mcpServers = { 'story-atom': localMcpServers({ projectDir: rt.dir, storyAtomRoot: ROOTS.storyAtom, morpheusRoot: ROOTS.morpheus })['story-atom'] };
  const stageDir = path.join(rt.dir, '.morpheus', 'stage2');
  fs.mkdirSync(stageDir, { recursive: true });
  const roundsFile = path.join(stageDir, 'rounds.jsonl');
  emit({ type: 'stage2_start', provider, model: model || null, effort: effort || null, source: source || 'explicit' });
  // A model session can hang on its provider stream with no output. Work runs in bounded rounds: a round is aborted after
  // IDLE_MS with no CLI output, and the next round resumes from the saved graph. The loop ends at done, after two rounds
  // in a row whose cursor did not move, or after MAX_ROUNDS.
  const IDLE_MS = 12 * 60 * 1000, ROUND_MS = 90 * 60 * 1000, MAX_ROUNDS = 12;
  const mark = async () => {
    const j = await rt.pass.currentJob(rt.store, pid);
    const id = j.job?.id ?? j.job?.job_id ?? (typeof j.job === 'string' ? j.job : null);
    return { j, id, key: JSON.stringify([j.stage, id, Boolean(j.done)]) };
  };
  let ctl = null, lastOutput = Date.now();
  const onAbort = () => { try { ctl?.abort(); } catch { /* already stopped */ } };   // cancel: stop the current round now; the loop checks the signal too
  signal?.addEventListener('abort', onAbort, { once: true });
  const timer = setInterval(async () => {
    try {
      const { j } = await mark();
      emit({ type: 'stage2_progress', stage: j.stage, job: j.job, graph_changed: true });
      if (ctl && !ctl.signal.aborted && Date.now() - lastOutput > IDLE_MS) { emit({ type: 'stage2_idle_abort', idle_min: IDLE_MS / 60000 }); ctl.abort(); }   // process-level: no CLI output
    } catch {}
  }, 5000);
  const build = { id: 'stage2-' + provider, provider, mode: 'single-call', model, reasoningEffort: effort, isolated: true, mcpServers, cwd: rt.dir, timeoutMs: ROUND_MS,
      systemInstruction: 'You run the Story Atom workflow for this local project using the story-atom tools, and follow the Story Atom skill (story_atom_skill).' };
  const prompt = `Continue project ${pid} with story_atom_next / story_atom_submit until done:true.`;
  const resume = ' Continue from the current job.';
  const rounds = [];
  let r = null, stale = 0;
  try {
    for (let round = 1; round <= MAX_ROUNDS; round++) {
      if (signal?.aborted) break;
      const b = await mark();
      ctl = new AbortController(); lastOutput = Date.now();
      if (signal?.aborted) ctl.abort();
      const t0 = Date.now();
      try {
        r = await router.call(build, { userInput: prompt + (round > 1 ? resume : ''), signal: ctl.signal, onStdoutChunk: () => { lastOutput = Date.now(); } });
      } catch (err) { r = { status: ctl.signal.aborted ? 'aborted_idle' : 'failed', error: String(err?.message || err) }; }
      if (ctl.signal.aborted && r.status !== 'aborted_idle') r = { ...r, status: 'aborted_idle' };
      ctl = null;
      const a = await mark();
      const progressed = a.key !== b.key;
      const u = r.usage ?? null;
      const rec = { round, provider, model: model ?? null, effort: effort ?? null, status: r.status, ms: Date.now() - t0,
        ...(u ? { input: u.input ?? null, cached: u.cached ?? null, output: u.output ?? null } : {}),
        before: { stage: b.j.stage, job: b.id }, after: { stage: a.j.stage, job: a.id, done: Boolean(a.j.done) } };
      try { fs.appendFileSync(roundsFile, JSON.stringify(rec) + '\n'); } catch { /* log only */ }
      if (signal?.aborted) break;
      rounds.push({ round, status: r.status, progressed });
      emit({ type: 'stage2_round', round, status: r.status, stage: a.j.stage, done: Boolean(a.j.done), progressed });
      if (a.j.done) break;
      stale = progressed ? 0 : stale + 1;
      if (stale >= 2) break;
    }
    const j = await rt.pass.currentJob(rt.store, pid);
    if (signal?.aborted) { const c = { type: 'stage2_cancelled', stage: j.stage, done: Boolean(j.done), rounds }; emit(c); return c; }
    const out = { type: 'stage2_done', status: r?.status, stage: j.stage, done: Boolean(j.done), rounds, text: r?.text?.slice(0, 4000), error: r?.error };
    emit(out);
    return out;
  } finally { clearInterval(timer); signal?.removeEventListener('abort', onAbort); }
}
