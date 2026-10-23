#!/usr/bin/env node
// RESEARCH HARNESS (directive 14a). One command runs a named variant on a named script, N times, and records every
// metric machine-readably.
//   node research/harness.mjs run --variant asbuilt --script power-rangers --repeat 3 [--parallel 3]
//        [--provider codex --model gpt-6-luna --effort medium] [--tag note]
//   node research/harness.mjs report            (aggregate every recorded run -> results/summary.{json,csv}, markdown table)
//   node research/harness.mjs measure <runDir>   (re-measure one run)
//   node research/harness.mjs list               (variants and scripts)
// Run stores live in RESEARCH_RUNS (default <workspace>/_research_runs/<runId>); each run's summary is also written to
// research/results/runs/<runId>.json (committed). Media is never touched; every model call is a tool-free single call.
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { sa } from '../engine/deps.mjs';
import { SCRIPTS, prepareRun } from './lib/store.mjs';
import { measure } from './lib/metrics.mjs';
import * as P from './lib/passes.mjs';
import { loadVariants } from './variants.mjs';
import { report } from './lib/report.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
export const RESULTS = path.join(HERE, 'results', 'runs');
const { createLocalStore } = await sa('service/sa/store/local.mjs');

function args(argv) {
  const o = { _: [] };
  for (let i = 0; i < argv.length; i++) { const a = argv[i]; if (a.startsWith('--')) { const v = argv[i + 1] && !argv[i + 1].startsWith('--') ? argv[++i] : true; o[a.slice(2)] = v; } else o._.push(a); }
  return o;
}
const stamp = () => new Date().toISOString().replace(/[-:]/g, '').replace(/\..*/, '').replace('T', '-');

async function runOnce({ variant, vdef, script, model, tag, rep }) {
  const runId = `${stamp()}_${variant}_${script}_${model.provider}-${model.model}-${model.effort}_r${rep}_${Math.random().toString(36).slice(2, 6)}`;
  const { runDir, storeDir } = prepareRun(script, runId);
  const store = await createLocalStore({ dir: storeDir });
  const pid = (await store.list('sa_projects', {}))[0].id;
  const ctx = { store, pid, model, attempts: 3, callsFile: path.join(runDir, 'calls.jsonl'), appliesFile: path.join(runDir, 'applies.jsonl'),
    repliesFile: path.join(runDir, 'replies.jsonl'), saveReplies: true };
  const run = { harness: 2, runId, variant, desc: vdef.desc, steps: vdef.steps, script, model, tag: tag || null, rep, started_at: new Date().toISOString(), step_ms: [], error: null };
  const t0 = Date.now();
  console.log(`[${runId}] start`);
  try {
    for (const step of vdef.steps) {
      const s0 = Date.now();
      const [name, a, b] = step;
      if (name === 'sweep') await P.sweep(ctx);
      else if (name === 'living') await P.living(ctx);
      else if (name === 'finish') await P.finish(ctx);
      else if (name === 'slice') await P.slice(ctx, a, b || {});
      else if (name === 'relationships') await P.relationships(ctx, a || {});
      else if (name === 'extract') { await P.extract(ctx, a || {}); run.stage1_node_ids = (await store.list('sa_nodes', { project_id: pid })).map(n => n.id); }   // the source nodes gold scoring uses for runs that start before Stage 1
      else if (name === 'whole') await P.whole(ctx, a || {});
      else if (name === 'speakers') await P.speakers(ctx, a || {});
      else throw new Error('unknown step ' + name);
      run.step_ms.push({ step: name + (name === 'slice' ? ':' + a : name === 'whole' ? ':' + (a.label || a.kinds[0]) : ''), ms: Date.now() - s0 });
      console.log(`[${runId}] ${name}${name === 'slice' ? ':' + a : name === 'whole' ? ':' + (a.label || a.kinds[0]) : ''} ${((Date.now() - s0) / 1000).toFixed(0)}s`);
    }
  } catch (err) { run.error = String(err?.stack ?? err); console.error(`[${runId}] ERROR`, err); }
  run.wall_ms = Date.now() - t0;
  run.cursor = await (await sa('service/sa/pass.mjs')).currentJob(store, pid).then(j => ({ stage: j.stage, done: j.done })).catch(() => null);
  await store.close();
  run.metrics = measure(runDir, { baselineDir: SCRIPTS[script].baseline, goldFile: SCRIPTS[script].gold, sourceIds: run.stage1_node_ids });
  fs.writeFileSync(path.join(runDir, 'run.json'), JSON.stringify(run, null, 2));
  fs.mkdirSync(RESULTS, { recursive: true });
  fs.writeFileSync(path.join(RESULTS, runId + '.json'), JSON.stringify(run, null, 2));
  const g = run.metrics.gold;
  console.log(`[${runId}] done ${(run.wall_ms / 1000).toFixed(0)}s groups=${run.metrics.identity.groups} grouped=${run.metrics.identity.grouped_nodes}` + (g ? ` F1=${g.f1} P=${g.precision} R=${g.recall}` : '') + (run.error ? ' (ERROR)' : ''));
  return run;
}

const a = args(process.argv.slice(2));
const cmd = a._[0] || 'list';
const VARIANTS = await loadVariants();
if (cmd === 'list') {
  for (const [k, v] of Object.entries(VARIANTS)) console.log(k.padEnd(28), v.desc);
  console.log('\nscripts:', Object.keys(SCRIPTS).join(', '));
} else if (cmd === 'run') {
  const variant = a.variant, vdef = VARIANTS[variant];
  if (!vdef) { console.error('unknown variant', variant); process.exit(2); }
  const script = a.script || 'power-rangers';
  const model = { provider: a.provider || 'codex', model: a.model || 'gpt-6-luna', effort: a.effort || 'medium' };
  const repeat = Number(a.repeat || 1), parallel = Math.max(1, Number(a.parallel || 1));
  const queue = Array.from({ length: repeat }, (_, i) => i + 1);
  const runs = [];
  await Promise.all(Array.from({ length: Math.min(parallel, repeat) }, async () => { while (queue.length) runs.push(await runOnce({ variant, vdef, script, model, tag: a.tag, rep: queue.shift() })); }));
  report({ quiet: true });
  process.exit(runs.some(r => r.error) ? 1 : 0);
} else if (cmd === 'report') {
  report({});
} else if (cmd === 'measure') {
  const runDir = a._[1];
  const run = JSON.parse(fs.readFileSync(path.join(runDir, 'run.json'), 'utf8'));
  run.metrics = measure(runDir, { baselineDir: SCRIPTS[run.script].baseline, goldFile: SCRIPTS[run.script].gold, sourceIds: run.stage1_node_ids });
  fs.writeFileSync(path.join(runDir, 'run.json'), JSON.stringify(run, null, 2));
  fs.writeFileSync(path.join(RESULTS, run.runId + '.json'), JSON.stringify(run, null, 2));
  console.log(JSON.stringify(run.metrics, null, 1).slice(0, 3000));
} else { console.error('unknown command', cmd); process.exit(2); }
process.exit(0);
