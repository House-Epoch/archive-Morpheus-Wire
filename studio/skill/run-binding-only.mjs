// EXP-001: run Stage 2 binding ONLY on one project, in process, from this checkout (no Studio server, no Story Atom server).
// Story Atom's own tool handler (callTool, the same one its MCP server calls) answers story_atom_graph / story_atom_change, with
// writes in the store's transaction exactly as service/app.mjs does it. The model client is the pregraph's callModel with its
// CONFIG (env), so BINDING_BLOCKS / BINDING_PASSES / PREGRAPH_* behave as in a Studio build.
// Every record row goes to OUT (jsonl, the studio-costs.jsonl shape) and the run ends with a stage2_mode_done row.
// Usage: node --env-file=<storyatom .env> --env-file=<homepage .env> studio/skill/run-binding-only.mjs
//   P (project id, required), OUT (jsonl path), SA_USER (owner id), STAGE2_SA_ROOT (Story Atom checkout), PREFLIGHT=1 (print and stop)
import fs from 'node:fs';
import path from 'node:path';
import { pathToFileURL } from 'node:url';

const P = process.env.P;
if (!P) throw new Error('P (project id) is required');
if (P === 'project_test_5_run') throw new Error('refusing to bind the gold project');
const USER = process.env.SA_USER || 'user_nikoles_7770ae';
const SA = process.env.STAGE2_SA_ROOT;
if (!SA) throw new Error('STAGE2_SA_ROOT is required');
const OUT = process.env.OUT || path.resolve(`runs/${P}.binding.jsonl`);
const imp = rel => import(pathToFileURL(path.join(SA, rel)).href);
const { createStore } = await imp('service/sa/store/index.mjs');
const { callTool } = await imp('service/sa/tools.mjs');
const { CONFIG, callModel, providerReady } = await import('../pregraph.mjs');
const { runBinding } = await import('./binding.mjs');

// The server's own store factory (commit store on by default, as in the gold build), limited to THIS project so this process
// never applies another instance's records; recover() is never called here.
const escaped = P.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
const store = createStore({ ...process.env, SA_COMMIT_SAVE_INCLUDE: `^${escaped}$` });
const WRITES = new Set(['story_atom_change']);
const client = {
  async call(name, args = {}) {
    try {
      const run = () => callTool({ store }, USER, name, args);
      const out = WRITES.has(name) && store.transaction && typeof args.project_id === 'string' ? await store.transaction(args.project_id, run) : await run();
      const { _meta, ...r } = typeof out === 'object' && out ? out : { text: out };
      return { content: [{ type: 'text', text: typeof out === 'string' ? out : 'ok' }], structuredContent: r };
    } catch (e) {
      return { isError: true, content: [{ type: 'text', text: String(e?.message ?? e).slice(0, 300) }], structuredContent: { code: e?.code ?? String(e?.message ?? e).slice(0, 80) } };
    }
  },
};
const config = { ...CONFIG };
let recordRef = null;   // EXP-022: every 429 wait is a row in the run log (TPM / RPM pressure of a parallel wave)
config.onRateLimit = ev => { recordRef?.({ kind: 'rate_limit', ...ev }); };
const ready = providerReady(config);
const brief = { project: P, provider: config.provider, model: config.repairModel, effort: config.bindingEffort ?? 'high', passes: config.bindingPasses, binding_mode: config.bindingMode,
  blocks: config.bindingBlocks === true, block_max: config.bindingBlockMax ?? 'default', provider_ready: ready.ok, out: OUT, store: store.kind ?? 'supabase', transaction: !!store.transaction };
console.log('binding-only', JSON.stringify(brief));
if (!ready.ok) throw new Error('model provider not ready: missing ' + ready.missing_key_name);
const g0 = await client.call('story_atom_graph', { project_id: P });
if (g0.isError) throw new Error('story_atom_graph failed: ' + g0.content[0].text);
console.log('graph', JSON.stringify({ time_points: g0.structuredContent.time_points?.length, nodes: g0.structuredContent.nodes?.length, semantic: g0.structuredContent.semantic?.length }));
if (process.env.PREFLIGHT === '1') {
  // the graph binding will see must equal the R0 mark of the gold run (mentions.mjs loopCounts)
  const { indexGraph } = await import('./binding.mjs');
  const { loopCounts } = await import('./mentions.mjs');
  const c = loopCounts(indexGraph(g0.structuredContent));
  console.log('R0 counts', JSON.stringify({ character_nodes: c.character_nodes, location_nodes: c.location_nodes, character_identities: c.character_identities,
    location_identities: c.location_identities, pronoun_nodes_total: c.pronoun_nodes_total, vague_nodes_total: c.vague_nodes_total, mentions_total: c.mentions_total,
    mentions_open: c.mentions_open, tp_mentions: c.tp_mentions, tp_mentions_open: c.tp_mentions_open, owners: c.owners }));
  process.exit(0);
}

fs.mkdirSync(path.dirname(OUT), { recursive: true });
const log = fs.createWriteStream(OUT, { flags: 'a' });
const record = async row => { log.write(JSON.stringify({ at: new Date().toISOString(), project: P, ...row }) + '\n'); };
recordRef = record;
const t0 = Date.now();
const report = ev => {
  if (ev?.type === 'binding_loop' || ev?.type === 'binding_write' || /fail|error|blocked/.test(String(ev?.type))) console.log(`${((Date.now() - t0) / 1000).toFixed(0)}s`, JSON.stringify(ev).slice(0, 300));
};
await record({ kind: 'binding_only_start', ...brief });
try {
  await runBinding({ client, project: P, ask: config.callModel ?? callModel, config, record, report });
  await record({ kind: 'stage2_mode_done', mode: 'binding', ms: Date.now() - t0 });
  console.log(`DONE binding in ${((Date.now() - t0) / 60000).toFixed(2)} min`);
} catch (e) {
  await record({ kind: 'binding_only_failed', ms: Date.now() - t0, error: String(e?.message ?? e).slice(0, 500) });
  console.log('FAILED', String(e?.stack ?? e).slice(0, 800));
  process.exitCode = 1;
} finally {
  // every queued commit durable and applied before the process ends
  if (store.flush) { const f0 = Date.now(); await store.flush(); console.log(`flushed commits in ${((Date.now() - f0) / 1000).toFixed(1)} s`); }
  await new Promise(r => log.end(r));
}
