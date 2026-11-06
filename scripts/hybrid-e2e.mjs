// Real end-to-end run of the hybrid build through the Story Atom tools, in-process, on the in-memory store (never a database).
// It calls callTool exactly as the MCP tools are called: story_atom_start -> story_atom_run -> story_atom_pregraph_start -> story_atom_run
// (polled every 10 s) -> story_atom_graph / story_atom_node / story_atom_window. It spends real model money.
//
//   OPENAI_API_KEY=<key> node scripts/hybrid-e2e.mjs --source <text file> --out <run folder> [--max-tps 120] [--budget 10]
//
// (The central secrets file holds many projects; export only the one OpenAI variable into the process, never the whole file.)
// Writes into --out: calls.jsonl + metrics.json (the runner, via config.hybridOutDir), run-result.json, read-tools/*.json, summary.md.
// --max-tps truncates the text to about that many time points (a smoke run); the budget stops the process when metrics.json passes it.
import fs from 'node:fs';
import path from 'node:path';
import { CONFIG } from '../pregraph/pregraph.mjs';
import { callTool } from '../service/sa/tools.mjs';
import { createMemoryStore } from '../service/sa/store/memory.mjs';
import { createUser } from '../service/sa/projects.mjs';

const arg = (k, d) => { const i = process.argv.indexOf('--' + k); return i > 0 ? process.argv[i + 1] : d; };
const source = arg('source'), out = arg('out'), maxTps = Number(arg('max-tps', 0)), budget = Number(arg('budget', 10));
if (!source || !out) { console.error('usage: node --env-file=<env> scripts/hybrid-e2e.mjs --source <file> --out <dir> [--max-tps N] [--budget USD]'); process.exit(2); }
if (!CONFIG.openaiKey) { console.error('OPENAI_API_KEY is not set (export it in the process environment)'); process.exit(2); }
fs.mkdirSync(path.join(out, 'read-tools'), { recursive: true });
const write = (file, o) => fs.writeFileSync(path.join(out, file), typeof o === 'string' ? o : JSON.stringify(o, null, 2));
const sleep = ms => new Promise(r => setTimeout(r, ms));
const log = (...a) => console.log(new Date().toISOString().slice(11, 19), ...a);

let text = fs.readFileSync(source, 'utf8').replace(/\r\n/g, '\n');
if (maxTps) text = text.slice(0, maxTps * 100);   // a time point is about 25 tokens, about 100 characters

const store = createMemoryStore();
const user = (await createUser(store, { name: 'hybrid-e2e' })).id;
const ctx = { store, deps: { pregraphConfig: { ...CONFIG, build: 'hybrid', hybridOutDir: out } } };
const tool = (name, args) => callTool(ctx, user, name, args);
const t0 = Date.now();
const spentNow = () => { try { return JSON.parse(fs.readFileSync(path.join(out, 'metrics.json'), 'utf8')).total?.cost_usd ?? 0; } catch { return 0; } };

async function waitRun(run, label) {
  for (;;) {
    const r = await tool('story_atom_run', { run });
    log(label, 'status=' + r.status, 'stage=' + r.stage, 'job=' + r.job + '/' + r.jobs, 'spent=$' + spentNow().toFixed(3));
    if (spentNow() > budget) { log('BUDGET STOP', budget); write('budget-stop.json', { budget, spent: spentNow() }); process.exit(3); }
    if (r.done) return r;
    await sleep(10_000);
  }
}

const start = await tool('story_atom_start', { name: 'hybrid-e2e', text });
const project_id = start.project_id;
const ingest = await waitRun(start.run, 'ingest');
if (ingest.status !== 'done') throw new Error('ingest ' + ingest.status + ' ' + JSON.stringify(ingest.error));
const tps = (await store.list('sa_time_points', { project_id })).sort((a, b) => a.order - b.order);
log('time points', tps.length);

const attempts = [];
let result;
for (let i = 0; i < 4; i++) {   // the next start retries every failed call (receipts reused); the target is 0 failed calls
  const s = await tool('story_atom_pregraph_start', { project_id });
  result = await waitRun(s.run, 'build#' + (i + 1));
  attempts.push({ attempt: i + 1, run: s.run, status: result.status, calls: result.result?.calls, failed: result.result?.failed, cost_usd: result.result?.cost_usd, wall_ms: result.result?.wall_ms, error: result.error ?? null });
  if (result.status === 'done' && !result.result?.failed) break;
}
write('run-result.json', { attempts, final: result });

// read tools, as Morpheus Wire calls them
const nodes = await store.list('sa_nodes', { project_id });
const spanOf = n => (Array.isArray(n.time_points) ? n.time_points.length : 0);
const top = kind => nodes.filter(n => n.kind === kind).sort((a, b) => spanOf(b) - spanOf(a));
const saveRead = (file, o) => write(path.join('read-tools', file), o);
saveRead('graph-cards.json', await tool('story_atom_graph', { project_id, mode: 'cards' }));
const picks = [...top('characters').slice(0, 3), ...top('locations').slice(0, 2)];
for (const n of picks) saveRead(`node-${n.kind}-${n.id.replace(/[^\w.-]/g, '_')}.json`, await tool('story_atom_node', { project_id, node: n.id }));
const mid = Math.max(0, Math.floor(tps.length / 2) - 4), win = tps.slice(mid, mid + 8);
saveRead('window.json', await tool('story_atom_window', { project_id, from: win[0].id, to: win[win.length - 1].id }));

// summary
const metrics = JSON.parse(fs.readFileSync(path.join(out, 'metrics.json'), 'utf8'));
const byKind = {}; for (const n of nodes) byKind[n.kind] = (byKind[n.kind] ?? 0) + 1;
const tot = metrics.total ?? {}, uncached = (tot.prompt_tokens ?? 0) - (tot.cached_tokens ?? 0);
const writeUpper = uncached * (0.125 - 0.10) / 1e6;
const failedFinal = result.result?.failed ?? null;
write('summary.md', `# Hybrid end-to-end run

- source: ${path.basename(source)} (${text.length} chars${maxTps ? `, truncated for a ${maxTps}-time-point smoke run` : ''})
- project_id: ${project_id}; time points: ${tps.length}
- wall time (ingest + build attempts + reads): ${((Date.now() - t0) / 1000).toFixed(0)} s; last build run wall: ${((result.result?.wall_ms ?? 0) / 1000).toFixed(0)} s
- build attempts: ${attempts.length} (${attempts.map(a => `#${a.attempt} ${a.status} failed=${a.failed}`).join('; ')})
- final status: ${result.status}; graph_status: ${result.graph_status}; failed calls in the final run: ${failedFinal}
- calls (this runner): ${Object.values(metrics.waves).reduce((a, w) => a + w.calls, 0)}; replayed from receipts: ${tot.replayed ?? 0}
- cost (metrics.json, list price in 0.10 / cached 0.01 / out 0.50 per M): $${(tot.cost_usd ?? 0).toFixed(4)}
- cache writes: the API result carries no cache-write field, so the $0.125/M write rate is NOT applied. Upper bound if every uncached input token were a cache write: +$${writeUpper.toFixed(4)}.
- tokens: prompt ${tot.prompt_tokens}, cached ${tot.cached_tokens} (share ${tot.cached_share}), output ${tot.output_tokens}
- node count total: ${nodes.length}
- nodes per kind: ${JSON.stringify(byKind)}
- window read: ${win[0].id} .. ${win[win.length - 1].id}
- sa_time_points ids matching (first 5): ${tps.slice(0, 5).map(t => t.id).join(', ')}; last: ${tps[tps.length - 1].id}
- read-tools: ${fs.readdirSync(path.join(out, 'read-tools')).join(', ')}
`);
log('done', failedFinal === 0 ? 'OK' : 'FAILED CALLS ' + failedFinal);
process.exit(failedFinal === 0 ? 0 : 1);
