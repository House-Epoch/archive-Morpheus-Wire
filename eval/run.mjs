#!/usr/bin/env node
// Golden-set graph eval: scores one built graph against eval/golden/<case>/expected.json.
//
//   node eval/run.mjs --case <name> --file <graph-dump.json> [--json out.json] [--min 0.8]
//   node eval/run.mjs --case <name> --project <project_id>   [--json out.json] [--min 0.8]
//
// --file    the full graph read (story_atom_graph without mode) saved as JSON.
// --project reads the project through the store the service would use (service/sa/store/index.mjs, as
//           scripts/migrate-same-as-heuristic.mjs does). Read only. Refused when no store is configured.
// Exit code: 0 scored, 1 overall below --min, 2 bad arguments or nothing to read. No network unless --project names a remote store.
import { readFile, writeFile, mkdir } from 'node:fs/promises';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { fromGraphDump, fromStore } from './lib/snapshot.mjs';
import { score, WEIGHTS } from './lib/score.mjs';

const HERE = dirname(fileURLToPath(import.meta.url));
const USAGE = 'usage: node eval/run.mjs --case <name> (--file <graph-dump.json> | --project <id>) [--json out.json] [--min 0.8]';
const MAX_FAILURES = 12;
const ORDER = ['cast', 'personas', 'checkpoints', 'not_cast', 'not_places', 'places', 'props', 'kind_hygiene', 'value_hygiene', 'extras'];

function parseArgs(argv) {
  const out = {};
  for (let i = 0; i < argv.length; i++) {
    const m = argv[i].match(/^--(case|file|project|json|min)(?:=(.*))?$/);
    if (!m) return { error: `unknown argument: ${argv[i]}` };
    const value = m[2] ?? argv[++i];
    if (value === undefined || value === '') return { error: `--${m[1]} needs a value` };
    out[m[1]] = value;
  }
  return out;
}
const stop = (message, code = 2) => { console.error(message); process.exit(code); };
const pad = (s, n) => String(s).padEnd(n);
const num = n => (Number.isInteger(n) ? String(n) : n.toFixed(1));
const short = v => { const s = typeof v === 'string' ? v : v == null ? '-' : JSON.stringify(v); return s.length > 150 ? s.slice(0, 149) + '…' : s; };

export function formatReport(report) {
  const lines = [`case ${report.case}${report.partial ? ' (partial)' : ''}  graph: ${report.graph.nodes} nodes, ${report.graph.time_points} time points`, '',
    `${pad('dimension', 15)}${pad('passed/total', 19)}${pad('score', 8)}weight`];
  for (const k of ORDER) {
    const d = report.dimensions[k];
    lines.push(`${pad(k, 15)}${pad(d.total ? `${num(d.passed)}/${d.total}` : d.skipped ? `skipped (${d.skipped})` : '-', 19)}${pad(d.total ? d.score.toFixed(3) : '-', 8)}${WEIGHTS[k] ?? '-'}`);
  }
  lines.push(`${pad('overall', 34)}${report.overall == null ? '-' : report.overall.toFixed(3)}`);
  const sources = report.dimensions.checkpoints.visible_sources || {};
  if (Object.keys(sources).length) lines.push('', `who-is-visible read from: ${Object.entries(sources).map(([k, n]) => `${k} (${n} checkpoints)`).join(', ')}`);
  for (const k of ORDER) {
    const f = report.dimensions[k].failures;
    if (!f.length) continue;
    lines.push('', `${k}: ${f.length} failure${f.length === 1 ? '' : 's'}${f.length > MAX_FAILURES ? ` (first ${MAX_FAILURES})` : ''}`);
    for (const r of f.slice(0, MAX_FAILURES)) {
      const tag = [r.checkpoint, r.key && r.key !== r.checkpoint ? r.key : null].filter(Boolean).join(' / ');
      lines.push(`  - ${r.what}${tag ? ` [${tag}]` : ''}: expected ${short(r.expected)}; got ${short(r.got)}${r.count > 1 ? ` (x${r.count})` : ''}`);
      const where = [r.nodes?.length ? `nodes: ${r.nodes.slice(0, 4).join(', ')}${r.nodes.length > 4 ? ` +${r.nodes.length - 4}` : ''}` : null,
        r.time_points?.length ? `at: ${r.time_points.slice(0, 3).join(', ')}` : null].filter(Boolean).join('  ');
      if (where) lines.push(`      ${where}`);
      if (r.quote) lines.push(`      quote: "${short(r.quote)}"`);
    }
  }
  return lines.join('\n');
}

async function main() {
  const args = parseArgs(process.argv.slice(2));
  if (args.error) stop(`${args.error}\n${USAGE}`);
  if (!args.case || Boolean(args.file) === Boolean(args.project)) stop(USAGE);
  if (!/^[\w.-]+$/.test(args.case)) stop(`--case is a folder name under eval/golden, got: ${args.case}`);
  const min = args.min === undefined ? null : Number(args.min);
  if (min !== null && !(min >= 0 && min <= 1)) stop('--min is a number from 0 to 1');

  const expectedPath = join(HERE, 'golden', args.case, 'expected.json');
  let expected;
  try { expected = JSON.parse((await readFile(expectedPath, 'utf8')).replace(/^﻿/, '')); }
  catch (e) { stop(`cannot read ${expectedPath}: ${e.code === 'ENOENT' ? 'no such case' : e.message}`); }

  let snapshot;
  if (args.file) {
    try { snapshot = fromGraphDump(await readFile(resolve(args.file), 'utf8')); }
    catch (e) { stop(`cannot read the graph dump ${args.file}: ${e.code === 'ENOENT' ? 'no such file' : e.message}`); }
  } else {
    // the same selection as service/sa/store/index.mjs createStore; only whether the settings exist is looked at, never their values
    const env = process.env;
    if (!((env.SUPABASE_URL && env.SUPABASE_SECRET_KEY) || env.SA_DEV_STORE_FILE))
      stop('--project needs a configured store, and none is: set SUPABASE_URL and SUPABASE_SECRET_KEY (or SA_DEV_STORE_FILE for a local store),\n'
        + 'or score a saved graph read instead with --file <graph-dump.json>. Nothing was read.');
    const { createStore } = await import('../service/sa/store/index.mjs');
    try { snapshot = await fromStore(createStore(env, { log: () => {} }), args.project); }
    catch (e) { stop(`could not read project ${args.project} from the store: ${String(e.message).split('\n')[0]}`); }
    if (!snapshot.nodes.length && !snapshot.time_points.length) stop(`project ${args.project} has no graph in this store (no nodes, no time points)`);
  }

  const report = score(snapshot, expected);
  console.log(formatReport(report));
  if (args.json) {
    const out = resolve(args.json);
    await mkdir(dirname(out), { recursive: true });
    await writeFile(out, JSON.stringify({ ...report, source: args.file ? { file: args.file } : { project: args.project } }, null, 2) + '\n');
    console.log(`\nreport written to ${out}`);
  }
  if (min !== null && (report.overall ?? 0) < min) { console.error(`\noverall ${report.overall} is below --min ${min}`); process.exit(1); }
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) await main();
