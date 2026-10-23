// PREGRAPH. Stage 1: one lean, tool-free single call per 25-token time point through cli-route's WorkerPool (rolling pool, cap
// configurable, default 10). Each call sees ONLY the window text and returns a small judgment (characters, dialogue, props,
// locations). Story Atom gates it against the window text (verbatim), the judgment is saved per window, then forms are gathered
// over ALL windows and applied once through the single writer. Stage 2: one agent runs Story Atom's own loop (cleanup, L5,
// living stage, validator) through the project's local Story Atom MCP.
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

export async function runStage1(rt, { providers, model, effort, cap, limit, router, emit = () => {}, signal } = {}) {
  const { STAGE1_INSTRUCTION, stage1Windows, parseJudgment, verbatimGate, gatherForms, applyGathered } = await sa('service/sa/pregraph-gather.mjs');
  const { WorkerPool } = await cr('scheduler/worker-pool.js');
  const pid = rt.saProjectId();
  if (!pid) throw Object.assign(new Error('NO_SOURCE'), { status: 409 });
  if (!providers?.length) throw Object.assign(new Error('NO_PROVIDER'), { status: 409 });   // the caller derives it (chat selection) or passes an explicit override
  const prov = providers;
  // an explicit model/effort override applies to the first provider only; otherwise every provider runs its lightest setting
  const pick = p => {
    const l = lightestFor(p);
    return p === prov[0] ? { model: model || l.model, effort: effort || l.effort } : l;
  };
  const outDir = path.join(rt.dir, '.morpheus', 'stage1');
  fs.mkdirSync(outDir, { recursive: true });
  const tokensFile = path.join(outDir, 'tokens.jsonl');

  const windows = await stage1Windows(rt.store, pid);
  const total = windows.length;
  let pending = windows.filter(w => !w.extracted);
  if (Number(limit) > 0) pending = pending.slice(0, Number(limit));   // the next N points in order (a later run continues from there)
  const alreadyExtracted = windows.filter(w => w.extracted).length;
  if (!pending.length) {   // everything is already extracted: nothing to do
    const out = { type: 'stage1_done', total, applied: alreadyExtracted, this_run: 0, written: 0, rejected: 0, flagged: 0, peak_live: 0, nothing_to_do: true, graph_changed: true };
    emit(out); return out;
  }

  const judgments = new Map();   // time_point -> gated judgment | null
  const flaggedSet = new Set();
  const lastGated = new Map();   // latest gated subset for a window (kept if it ends up flagged)
  for (const w of windows) {   // resume: saved judgments are reused as-is (no second call)
    const s = readJson(path.join(outDir, w.time_point + '.json'));
    if (s && s.judgment && !s.flagged) judgments.set(w.time_point, s.judgment);
  }
  const todo = pending.filter(w => !judgments.has(w.time_point));
  const byTp = new Map(windows.map(w => [w.time_point, w]));
  const pc = pick(prov[0]);
  emit({ type: 'stage1_start', total, remaining: pending.length, from_saved: pending.length - todo.length, cap: cap || STAGE1_CAP, provider: prov[0], providers: prov, model: pc.model ?? null, effort: pc.effort ?? null });

  const scratch = fs.mkdtempSync(path.join(os.tmpdir(), 'morpheus-stage1-'));   // empty working folder for workers
  const calls = [];
  const cancelled = new Set();
  let live = 0, peak = 0, judged = pending.length - todo.length;
  try {
    try { fs.rmSync(path.join(outDir, 'pool.json'), { force: true }); } catch {}   // saved judgments are the resume record; a flagged window gets a fresh try next run
    const pool = new WorkerPool({
      providers: prov, maxConcurrent: cap || STAGE1_CAP, maxAttemptsPerItem: 5, progressFile: path.join(outDir, 'pool.json'),
      onEvent: e => { if (e.type !== 'start' && e.type !== 'done') emit({ type: 'stage1_pool', ...e }); },
      executor: async (item, provider, attempt) => {
        // a cancelled run finishes every remaining item at once (marked cancelled, never saved) so the pool drains without retries
        if (signal?.aborted) { cancelled.add(item.id); return { ok: true }; }
        const w = byTp.get(item.id), c = pick(provider), t0 = Date.now();
        live++; peak = Math.max(peak, live);
        let rejects = 0, ok = false, usage = null;
        try {
          let r;
          try {
            r = await router.call({ id: 'stage1-' + provider, provider, mode: 'single-call', lean: true, toolless: true, isolated: true, cwd: scratch,
              model: c.model, reasoningEffort: c.effort, systemInstruction: STAGE1_INSTRUCTION }, { userInput: w.text, signal });
          } catch (err) {
            if (signal?.aborted) { cancelled.add(item.id); return { ok: true }; }
            return { ok: false, error: String(err?.message ?? err) };
          }
          usage = r.usage ?? null;
          if (signal?.aborted) { cancelled.add(item.id); return { ok: true }; }
          if (r.status !== 'ok') return { ok: false, needsAuth: r.status === 'needs_auth', error: r.error?.message ?? r.status };
          const parsed = parseJudgment(r.text);
          if (!parsed) return { ok: false, error: 'unreadable judgment' };
          const gate = verbatimGate(w.text, parsed);
          rejects = gate.rejects.length;
          lastGated.set(item.id, gate.judgment);
          if (rejects) {
            emit({ type: 'stage1_rejects', time_point: item.id, attempt, rejects: gate.rejects.slice(0, 8) });
            console.log(JSON.stringify({ src: 'stage1', time_point: item.id, attempt, verbatim_rejects: gate.rejects }));
            return { ok: false, error: rejects + ' verbatim reject(s)' };
          }
          judgments.set(item.id, gate.judgment);
          fs.writeFileSync(path.join(outDir, item.id + '.json'), JSON.stringify({ time_point: item.id, provider, model: c.model, effort: c.effort, attempt, saved_at: new Date().toISOString(), flagged: false, judgment: gate.judgment }));
          judged++; ok = true;
          emit({ type: 'stage1_progress', applied: alreadyExtracted + judged, total, judged, live });
          return { ok: true };
        } finally {
          live--;
          if (!cancelled.has(item.id)) {
            const rec = { time_point: item.id, provider, model: c.model ?? null, effort: c.effort ?? null, attempt, input: usage?.input ?? null, cached: usage?.cached ?? null, output: usage?.output ?? null, ms: Date.now() - t0, verbatim_rejects: rejects, ok };
            calls.push(rec);
            try { fs.appendFileSync(tokensFile, JSON.stringify(rec) + '\n'); } catch { /* log only */ }
          }
        }
      },
    });
    const res = await pool.run(todo.map(w => ({ id: w.time_point, input: '' })));
    if (signal?.aborted) {   // no gather on cancel; judgments already saved are kept for the next run
      const out = { type: 'stage1_cancelled', judged, remaining: pending.length - judged };
      emit(out); return out;
    }
    for (const id of res.flagged) {   // keep the last gated subset (what survived the gate) and mark the window flagged
      const j = lastGated.get(id) ?? null;
      judgments.set(id, j); flaggedSet.add(id);
      fs.writeFileSync(path.join(outDir, id + '.json'), JSON.stringify({ time_point: id, saved_at: new Date().toISOString(), flagged: true, judgment: j }));
    }
    // gather over ALL windows in order (previously saved + new); a limited run gathers only up to the last window it covers
    const lastIdx = windows.findIndex(w => w.time_point === pending[pending.length - 1].time_point);
    const scope = windows.slice(0, lastIdx + 1);
    const forGather = new Map(scope.map(w => [w.time_point, judgments.get(w.time_point) ?? null]));
    const formsByTp = gatherForms(scope.map(w => ({ time_point: w.time_point, text: w.text })), forGather);
    for (const id of flaggedSet) { const f = formsByTp.get(id); if (f && typeof f === 'object') f.flagged = true; else formsByTp.set(id, { flagged: true }); }
    const ap = await applyGathered(rt.store, pid, formsByTp, { written_by: 'morpheus-stage1' });

    const inputs = calls.map(c => c.input).filter(n => typeof n === 'number').sort((a, b) => a - b);
    const by_provider = {};
    for (const c of calls) { const b = (by_provider[c.provider] ??= { calls: 0, input: 0, cached: 0, output: 0 }); b.calls++; b.input += c.input ?? 0; b.cached += c.cached ?? 0; b.output += c.output ?? 0; }
    const tokens = { jobs: todo.length, calls: calls.length, p50_input: pct(inputs, 0.5), p95_input: pct(inputs, 0.95), max_input: inputs.length ? inputs[inputs.length - 1] : 0, over_cap: inputs.filter(n => n > 1000).length,
      // total = input + output per call (the ~1,000 target is per job total; input alone is the prompt side)
      ...(() => { const t = calls.filter(c => typeof c.input === 'number').map(c => c.input + (c.output ?? 0)).sort((a, b) => a - b);
        return { p50_total: pct(t, 0.5), p95_total: pct(t, 0.95), max_total: t.length ? t[t.length - 1] : 0, over_cap_total: t.filter(n => n > 1000).length }; })(),
      by_provider };
    fs.writeFileSync(path.join(outDir, 'tokens_summary.json'), JSON.stringify(tokens, null, 2));
    const applied = ap.applied ?? [];
    const summary = { type: 'stage1_done', total, applied: alreadyExtracted + applied.length, this_run: applied.length, written: applied.reduce((n, a) => n + (a.written || 0), 0),
      rejected: applied.reduce((n, a) => n + (a.rejected || 0), 0), flagged: flaggedSet.size, peak_live: peak, done: Boolean(ap.done), tokens, graph_changed: true };
    emit(summary);
    return summary;
  } finally { fs.rmSync(scratch, { recursive: true, force: true }); }
}

/** Stage 2: the chosen model runs Story Atom's own loop to SATISFIED (or a real blocker) through the local MCP. */
export async function runStage2(rt, { provider, model, effort, source, router, emit = () => {}, signal } = {}) {
  const { localMcpServers } = await cr('project/local-mcp.js');
  const pid = rt.saProjectId();
  if (!pid) throw Object.assign(new Error('NO_SOURCE'), { status: 409 });
  const mcpServers = { 'story-atom': localMcpServers({ projectDir: rt.dir, storyAtomRoot: ROOTS.storyAtom, morpheusRoot: ROOTS.morpheus })['story-atom'] };
  emit({ type: 'stage2_start', provider, model: model || null, effort: effort || null, source: source || 'explicit' });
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
  const onAbort = () => { try { ctl?.abort(); } catch { /* already stopped */ } };   // cancel: stop the current round now; the loop checks the signal too
  signal?.addEventListener('abort', onAbort, { once: true });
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
      + 'Time points are 25-word slices, so a line often starts in one slice while its speaker cue (the name in capitals before the line) sits at the end of the previous slice: '
      + 'before calling a speaker unknown, read the neighbouring time points with story_atom_window and use the cue the script shows. '
      + 'On-screen text (TITLE CARD, SUPER, captions) is not dialogue: it has no speaker, so treat a dialogue node made from it as an extraction error as above. '
      + 'Report the final counts, which nodes you retired as duplicates, and the flags you left open.';
  const resume = ' An earlier session already did part of this work and was stopped. Call story_atom_next for the current job and continue from it; do not redo accepted work.';
  const rounds = [];
  let r = null, stale = 0;
  try {
    for (let round = 1; round <= MAX_ROUNDS; round++) {
      if (signal?.aborted) break;
      const before = (await mark()).key;
      ctl = new AbortController(); lastActivity = Date.now();
      if (signal?.aborted) ctl.abort();
      try {
        r = await router.call(build, { userInput: prompt + (round > 1 ? resume : ''), signal: ctl.signal, onStdoutChunk: () => { lastActivity = Date.now(); } });
      } catch (err) { r = { status: ctl.signal.aborted ? 'aborted_idle' : 'failed', error: String(err?.message || err) }; }
      if (ctl.signal.aborted && r.status !== 'aborted_idle') r = { ...r, status: 'aborted_idle' };
      ctl = null;
      if (signal?.aborted) break;
      const { j, key } = await mark();
      const progressed = key !== before;
      rounds.push({ round, status: r.status, progressed });
      emit({ type: 'stage2_round', round, status: r.status, stage: j.stage, done: Boolean(j.done), progressed });
      if (j.done) break;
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
