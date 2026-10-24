// Stage 2 modes for the Cloud operator. 'cloud' (the default) stays the sequential loop in pregraph.mjs runPregraph and is
// not run from here. 'cloud-parallel' runs Story Atom's own job bodies (cleanup, l5_pass, living_stage: same prompts,
// forms and windows) with every window of a pass answered in parallel. Every answer is written through
// story_atom_change. Story Atom's library is only read (STAGE2_SA_ROOT); the store it is given cannot write.
import { fileURLToPath, pathToFileURL } from 'node:url';
import path from 'node:path';
import { answerOf, JOB_SYSTEM } from './pregraph.mjs';
import { runProposed4 } from './stage2/proposed4.mjs';

export const STAGE2_MODES = ['cloud', 'cloud-parallel', 'proposed4', 'binding'];

const DEFAULT_SA_ROOT = fileURLToPath(new URL('../../wt-sa', import.meta.url));
const libs = new Map();

/** Story Atom's library, loaded from the Story Atom checkout (read-only use). Cached per root. */
export async function saLib(root = process.env.STAGE2_SA_ROOT || DEFAULT_SA_ROOT) {
  const dir = path.resolve(root);
  if (!libs.has(dir)) {
    const at = rel => import(pathToFileURL(path.join(dir, rel)).href);
    libs.set(dir, Promise.all([
      at('service/sa/pass.mjs'), at('service/sa/validator.mjs'), at('service/sa/forms.mjs'),
      at('service/sa/semantics.mjs'), at('service/sa/job-options.mjs'), at('service/sa/store/supabase.mjs'),
    ]).then(([pass, validator, forms, semantics, jobOptions, supabase]) => ({ pass, validator, forms, semantics, jobOptions, supabase }))
      .catch(error => { libs.delete(dir); throw error; }));
  }
  return libs.get(dir);
}

const WRITES = ['insert', 'update', 'remove'];
const readOnlyError = () => new Error('stage2 store is read-only');

/** The store with every method passing through (bound) except the three writes, which reject. */
export function readOnly(store) {
  const names = new Set();
  for (let o = store; o && o !== Object.prototype; o = Object.getPrototypeOf(o)) {
    for (const name of Object.getOwnPropertyNames(o)) if (name !== 'constructor') names.add(name);
  }
  const out = { kind: store.kind };
  for (const name of names) {
    if (name === 'kind' || WRITES.includes(name)) continue;
    if (typeof store[name] === 'function') out[name] = (...args) => store[name](...args);
  }
  for (const name of WRITES) out[name] = async () => { throw readOnlyError(); };
  return out;
}

/** Read-only store whose project row carries the given graph_pass and no finished living stage (so issueJob builds that pass). */
export function withPass(store, project_id, graph_pass) {
  const ro = readOnly(store);
  const patch = row => (row && row.id === project_id ? { ...row, graph_pass, living_stage_completed_at: null } : row);
  return {
    ...ro,
    get: async (table, key, opts) => {
      const row = await ro.get(table, key, opts);
      return table === 'sa_projects' && key?.id === project_id ? patch(row) : row;
    },
    list: async (table, where, opts) => {
      const rows = await ro.list(table, where, opts);
      return table === 'sa_projects' ? rows.map(patch) : rows;
    },
  };
}

const ATTEMPTS = 3;
const isPlainObject = v => v !== null && typeof v === 'object' && !Array.isArray(v);

/**
 * One model call for one Story Atom job. EVERY form kind the answer carries is written (a kind the job did not offer is sent under its
 * own name; Story Atom keeps it as a free-text node); entry contents are never checked or changed. Written with one story_atom_change
 * call when there are entries.
 */
export async function callJob({ pass, round, job, system, user, offered, ctx }) {
  const { config, client, project, ask, record, signal } = ctx;
  const prompt = typeof user === 'string' ? user : JSON.stringify(user);
  const started = new Date(), t0 = Date.now();
  let attempts = 0, input = 0, output = 0, reasoning = 0, text = '', forms = null, outcome = 'unparsed';
  for (let i = 0; i < ATTEMPTS; i++) {
    attempts++;
    let out;
    try {
      out = await ask({ model: config.repairModel, system, prompt, effort: config.repairEffort, maxTokens: config.repairMaxTokens, signal, config });
    } catch {
      outcome = 'failed';
      continue;
    }
    input += out.input ?? 0; output += out.output ?? 0; reasoning += out.reasoning ?? 0;
    text = String(out?.text ?? '');
    try {
      const parsed = answerOf(text);
      const candidate = parsed?.forms ?? parsed;
      if (isPlainObject(candidate)) { forms = candidate; outcome = 'answered'; break; }
      outcome = 'unparsed';
    } catch {
      outcome = 'unparsed';
    }
  }

  const kept = {}, dropped_kinds = [];   // dropped_kinds stays in the record and is always empty
  if (forms) {
    for (const [kind, entries] of Object.entries(forms)) {
      if (Array.isArray(entries)) kept[kind] = entries;
      else if (entries !== undefined && entries !== null) kept[kind] = [entries];
    }
  }
  const entries = Object.values(kept).reduce((n, list) => n + list.length, 0);

  let written = 0, rejectedList = [], refusal;
  if (entries > 0) {
    // A thrown write is recorded for this job only: the other calls of the round still run and write.
    try {
      const reply = await client.call('story_atom_change', { project_id: project, forms: kept });
      const sc = reply?.structuredContent ?? {};
      written = sc.written ?? 0;
      rejectedList = [...(sc.rejected ?? []), ...(sc.rejected_kinds ?? [])];
      if (reply?.isError) {
        outcome = 'refused';
        refusal = String(reply.content?.[0]?.text ?? '').slice(0, 600);
      }
    } catch (error) {
      outcome = 'write_failed';
      written = 0;
      refusal = String(error.message).slice(0, 600);
    }
  }

  await record({
    kind: 'model', stage: 's2_' + pass, mode: ctx.mode, round, job,
    provider: config.provider, model: config.repairModel, effort: config.repairEffort, project,
    input_tokens: input, output_tokens: output, total_tokens: input + output, reasoning_tokens: reasoning,
    ms: Date.now() - t0, attempts, outcome, entries,
    sent: Object.fromEntries(Object.entries(kept).map(([kind, list]) => [kind, list.length])),
    written, rejected: rejectedList.length, rejected_sample: rejectedList.slice(0, 8), dropped_kinds,
    raw: text.slice(0, 4000), started_at: started.toISOString(), ended_at: new Date().toISOString(),
    ...(refusal !== undefined ? { refusal } : {}),
  });
  return { written, rejected: rejectedList.length, input_tokens: input, output_tokens: output };
}

/** All jobs of one round in parallel, then one report line and one record line for the round. Null when aborted. */
export async function runRound(ctx, pass, round, jobs) {
  if (ctx.signal?.aborted) return null;
  const started = new Date(), t0 = Date.now();
  const results = await Promise.all(jobs.map(j => callJob({ pass, round, job: j.job, system: j.system, user: j.user, offered: j.offered, ctx })));
  const sum = key => results.reduce((n, r) => n + (r[key] ?? 0), 0);
  const totals = { calls: jobs.length, written: sum('written'), rejected: sum('rejected'), input_tokens: sum('input_tokens'), output_tokens: sum('output_tokens'), ms: Date.now() - t0 };
  ctx.report?.({ type: 'stage2_pass', mode: ctx.mode, pass, round, calls: totals.calls, written: totals.written, rejected: totals.rejected, ms: totals.ms });
  await ctx.record({
    kind: 'stage2_pass', mode: ctx.mode, pass, round, calls: totals.calls, written: totals.written, rejected: totals.rejected, ms: totals.ms,
    started_at: started.toISOString(), ended_at: new Date().toISOString(), project: ctx.project,
  });
  return totals;
}

/** Story Atom's job body for a graph_pass, checked: a wiring mismatch throws (this checks wiring, not answers). */
async function bodyFor(lib, base, project, graph_pass, stage, job) {
  const body = await lib.pass.issueJob(withPass(base, project, graph_pass), project, { includeLast: false });
  if (body.stage !== stage || body.job !== job) {
    throw new Error(`stage2 wiring: expected ${stage} ${job}, got ${body.stage} ${body.job}`);
  }
  return body;
}

const jobCall = body => ({
  job: body.job,
  system: JOB_SYSTEM,
  user: { stage: body.stage, job: body.job, instructions: body.instructions, time_points: body.time_points, source: body.source, forms: body.forms, option_lists: body.option_lists },
  offered: Object.keys(body.forms || {}),
});

async function runCloudParallel(ctx) {
  const lib = await saLib();
  const base = ctx.store ?? lib.supabase.createSupabaseStore({ url: process.env.SUPABASE_URL, key: process.env.SUPABASE_SECRET_KEY });
  const project = ctx.project;
  const tps = await base.list('sa_time_points', { project_id: project }, { order: 'order.asc' });
  if (!tps.length) throw new Error('stage2 cloud-parallel: the project has no time points');
  const last = tps.at(-1).order;
  const size = lib.pass.CLEANUP_WINDOW;
  const windows = Array.from({ length: Math.ceil(tps.length / size) }, (_, i) => tps.slice(i * size, (i + 1) * size))
    .map(w => ({ firstId: w[0].id, after: w[0].order - 1, end: w.at(-1).order }));
  const rounds = ctx.config?.stage2Rounds ?? (Number(process.env.STAGE2_ROUNDS) || 2);

  const plan = [
    { pass: 'cleanup', units: windows.map(w => ({ graph: { extract_through: last, cleanup_through: w.after, l5_through: w.after, rehydrate: false }, stage: 'cleanup', job: 'cleanup_' + w.firstId })) },
    { pass: 'l5_pass', units: windows.map(w => ({ graph: { extract_through: last, cleanup_through: w.end, l5_through: w.after, rehydrate: false }, stage: 'l5_pass', job: 'l5_pass_' + w.firstId })) },
    { pass: 'living_stage', units: [{ graph: { extract_through: last, cleanup_through: last, l5_through: last, rehydrate: false }, stage: 'living_stage', job: 'living_stage' }] },
  ];
  for (const { pass, units } of plan) {
    for (let round = 1; round <= rounds; round++) {
      if (ctx.signal?.aborted) return;
      // Every body of a round is built before its calls start, so all of them see the same graph.
      const bodies = await Promise.all(units.map(u => bodyFor(lib, base, project, u.graph, u.stage, u.job)));
      if (!(await runRound(ctx, pass, round, bodies.map(jobCall)))) return;
    }
  }
}

// The binding mode's stage modules, loaded on demand. ctx.loadStage(name) replaces these imports (tests inject stubs).
const STAGE_MODULES = {
  'fast-bind': () => import('./skill/fast-bind.mjs'),
  binding: () => import('./skill/binding.mjs'),
};

/** One export of a stage module. A module that cannot load, or an export that is missing, is a clear error before any write. */
async function stageExport(ctx, name, exp) {
  let mod;
  try { mod = ctx.loadStage ? await ctx.loadStage(name) : await STAGE_MODULES[name](); }
  catch (error) { throw new Error(`stage2 binding: cannot load ${name}: ${error.message}`); }
  if (typeof mod?.[exp] !== 'function') throw new Error(`stage2 binding: ${name} has no export ${exp}`);
  return mod[exp];
}

/** One stage of the binding mode: start and done events for the ticker (done carries ms), and one stage_done record. */
async function timedStage(ctx, stage, run) {
  ctx.report?.({ type: 'stage', stage, state: 'start' });
  const t0 = Date.now();
  const out = await run();
  const ms = Date.now() - t0;
  ctx.report?.({ type: 'stage', stage, state: 'done', ms });
  await ctx.record?.({ kind: 'stage_done', stage, ms });
  return out;
}

/**
 * Binding mode. 'three' (the default): binding (fast-bind, chunked and parallel), then cleanup (the whole-list pass, cleanupOnly).
 * 'cleanup-only': today's runBinding call, unchanged; it is reported as the cleanup stage.
 */
async function runBindingMode(ctx) {
  const stages = ctx.config?.bindingStages ?? process.env.BINDING_STAGES ?? 'three';
  if (stages !== 'three') {
    const runBinding = await stageExport(ctx, 'binding', 'runBinding');
    return timedStage(ctx, 'cleanup', () => runBinding(ctx));
  }
  const runFastBind = await stageExport(ctx, 'fast-bind', 'runFastBind');
  const runCleanup = await stageExport(ctx, 'binding', 'runCleanup');
  await timedStage(ctx, 'binding', () => runFastBind(ctx));
  return timedStage(ctx, 'cleanup', () => runCleanup(ctx));
}

export async function runStage2Mode(ctx) {
  if (ctx.mode === 'cloud-parallel') return runCloudParallel(ctx);
  if (ctx.mode === 'binding') return runBindingMode(ctx);
  if (ctx.mode === 'proposed4') {
    const lib = await saLib();
    const base = ctx.store ?? lib.supabase.createSupabaseStore({ url: process.env.SUPABASE_URL, key: process.env.SUPABASE_SECRET_KEY });
    return runProposed4(ctx, { lib, store: readOnly(base), runRound });
  }
  throw new Error('unknown stage2_mode');
}
