#!/usr/bin/env node
// The full cross-service story of one request: node tools/trace.mjs <ref | trace id | run id> [--logs dir1,dir2] [--json]
// Reads every events*.jsonl (studio/obs.mjs format) in the log folders: this repo's logs/, TRACE_LOG_DIRS (comma or
// semicolon separated) and --logs. Starts from the record(s) the id names, then follows the same trace and any run ids
// (a chat turn -> its pregraph run -> the Approve press) across the operator, Story Atom, Morpheus Wire and browser
// reports, and prints them in time order with the failure explained first.
import { readFileSync, readdirSync, existsSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const REF_RE = /^E-[0-9A-HJKMNP-TV-Z]{6}$/;
const TRACE_RE = /^[a-z]{1,3}_[A-Za-z0-9]{8,40}$/;
const KNOWN = {
  no_attached_script: 'build_graph / add_source were called with attached:true, which reads the pasted-script slot of the open project; it was empty. Chat files (PDF, DOCX) are kept as attachments, a different store, so a script sent as a file never reaches that slot.',
  pregraph_not_allowed: 'the person is not on STUDIO_PREGRAPH_USERS, so a graph build is refused.',
  pregraph_already_running: 'this person already has a pregraph or add-source run going (one at a time).',
  project_has_story: 'the open project already has time points; new pages go through add_source, not build_graph.',
  session_expired: 'the person\'s sign-in lapsed before the service token could be renewed.',
  cloud_session_unavailable: 'the homepage /oauth/session exchange did not answer with a token.',
  NO_SUCH_PROJECT: 'Story Atom has no project with that id for this person (missing, or owned by another account).',
  unauthorized: 'no valid sign-in on the request.',
};

function parseArgs(argv) {
  const out = { ids: [], logs: [], json: false };
  for (let i = 0; i < argv.length; i++) {
    if (argv[i] === '--logs') out.logs.push(...String(argv[++i] || '').split(/[;,]/).filter(Boolean));
    else if (argv[i] === '--json') out.json = true;
    else out.ids.push(argv[i]);
  }
  return out;
}

export function logDirs(extra = [], env = process.env) {
  const own = fileURLToPath(new URL('../logs/', import.meta.url));
  const dirs = [own, ...String(env.TRACE_LOG_DIRS || '').split(/[;,]/), ...extra].map(d => d && path.resolve(d.trim())).filter(Boolean);
  return [...new Set(dirs)].filter(d => existsSync(d));
}

/** Every record in every events*.jsonl of these folders (unparsable lines skipped). */
export function readAll(dirs) {
  const recs = [];
  for (const dir of dirs) {
    let files = [];
    try { files = readdirSync(dir).filter(f => /^events(\..+)?\.jsonl$/.test(f)); } catch { continue; }
    for (const f of files) {
      for (const line of readFileSync(path.join(dir, f), 'utf8').split('\n')) {
        if (!line.trim()) continue;
        try { recs.push(JSON.parse(line)); } catch { /* partial line */ }
      }
    }
  }
  return recs;
}

/** The records of one story: seeds named by the id, then everything sharing their traces or run ids (to a fixed point). */
export function collect(recs, id) {
  const traces = new Set(), runs = new Set();
  const seeds = recs.filter(r => r.ref === id || r.service_ref === id || r.trace === id || r.run === id || r.reporter_trace === id);
  for (const r of seeds) { if (r.trace) traces.add(r.trace); if (r.run) runs.add(r.run); }
  if (TRACE_RE.test(id) && !id.startsWith('pg_')) traces.add(id);
  if (id.startsWith('pg_')) runs.add(id);
  let picked = [];
  for (let round = 0; round < 6; round++) {
    const before = traces.size + runs.size;
    picked = recs.filter(r => (r.trace && traces.has(r.trace)) || (r.run && runs.has(r.run)) || (r.ref && r.ref === id));
    for (const r of picked) { if (r.trace) traces.add(r.trace); if (r.run) runs.add(r.run); }
    if (traces.size + runs.size === before) break;
  }
  const seen = new Set();
  picked = picked.filter(r => { const k = JSON.stringify(r); if (seen.has(k)) return false; seen.add(k); return true; });
  picked.sort((a, b) => String(a.ts).localeCompare(String(b.ts)));
  return { records: picked, seeds, traces: [...traces], runs: [...runs] };
}

const SKIP = new Set(['ts', 'svc', 'lvl', 'ev', 'trace', 'user', 'project', 'run']);
const fmt = v => typeof v === 'string' ? (/\s/.test(v) ? JSON.stringify(v) : v) : JSON.stringify(v);
const fields = r => Object.entries(r).filter(([k, v]) => !SKIP.has(k) && v !== undefined && v !== null && v !== '').map(([k, v]) => k + '=' + fmt(v)).join(' ');

/** Plain-words cause of one error record. */
export function explain(r) {
  const where = [r.svc, r.ev, r.tool && 'tool ' + r.tool, r.step && 'step ' + r.step, r.path && r.path].filter(Boolean).join(' / ');
  const code = String(r.code || r.error || '').split(/[:\s]/)[0];
  return { where, error: r.error ?? r.detail ?? r.rpc_error ?? '', at: r.at, known: KNOWN[code] || KNOWN[r.code] || null };
}

export function render({ records, seeds, traces, runs }, id, dirs) {
  const out = [];
  out.push(`trace.mjs ${id}`);
  out.push(`sources: ${dirs.join(' | ') || '(none found)'}`);
  if (!records.length) { out.push('No record found for this id.'); return out.map(safeLine).join('\n'); }
  const errors = records.filter(r => r.lvl === 'error' || (r.lvl === 'warn' && (r.ref || /error|refused|failed/.test(r.ev))));
  const origin = seeds.find(r => r.ref === id) || errors[0] || seeds[0];
  const t0 = Date.parse(records[0].ts);
  const people = [...new Set(records.map(r => r.user).filter(Boolean))], projects = [...new Set(records.map(r => r.project).filter(Boolean))];
  out.push(`traces: ${traces.join(', ') || '-'}   runs: ${runs.join(', ') || '-'}   user: ${people.join(', ') || '-'}   project: ${projects.join(', ') || '-'}`);
  out.push(`span: ${records[0].ts} -> ${records[records.length - 1].ts} (${Date.parse(records[records.length - 1].ts) - t0} ms), ${records.length} events, services: ${[...new Set(records.map(r => r.svc))].join(', ')}`);
  out.push('');
  if (origin && (origin.lvl === 'error' || origin.ref)) {
    const e = explain(origin);
    out.push('WHAT FAILED');
    out.push(`  ${origin.ref || ''} ${e.where}`);
    out.push(`  error: ${e.error}${origin.status ? '  status ' + origin.status : ''}${origin.code ? '  code ' + origin.code : ''}`);
    if (e.at?.length) out.push(`  thrown at: ${e.at.join(' <- ')}`);
    if (origin.args) out.push(`  called with: ${fmt(origin.args)}`);
    if (e.known) out.push(`  why: ${e.known}`);
    const before = records.filter(r => r.ts <= origin.ts && r !== origin);
    const turn = [...before].reverse().find(r => r.ev === 'chat.turn' && r.phase === 'start');
    if (turn) out.push(`  in chat turn ${turn.trace}: ${turn.chars ?? '?'} chars typed, files ${fmt(turn.files || [])}, pasted script ${turn.attachment ? fmt(turn.attachment) : 'none'}`);
    const models = before.filter(r => r.ev === 'model.call' && r.trace === origin.trace);
    if (models.length) out.push(`  model asked for: ${models.map(m => (m.tools_called || []).join('+') || 'text').join(' -> ')}`);
    const others = errors.filter(r => r !== origin);
    if (others.length) out.push(`  other failures in this story: ${others.map(r => `${r.svc}:${r.ev}${r.tool ? '(' + r.tool + ')' : ''}${r.ref ? ' ' + r.ref : ''}`).join(', ')}`);
    out.push('');
  }
  out.push('TIMELINE');
  for (const r of records) {
    const t = String(r.ts).slice(11, 23);
    const d = ('+' + (Date.parse(r.ts) - t0) + 'ms').padStart(9);
    const mark = r.lvl === 'error' ? 'ERR ' : r.lvl === 'warn' ? 'WARN' : '    ';
    out.push(`${t} ${d}  ${String(r.svc).padEnd(3)} ${mark} ${String(r.ev).padEnd(18)} ${fields(r)}`);
  }
  return out.map(safeLine).join('\n');
}
// Log text came from requests and services: control characters are printed escaped, never sent to the terminal raw.
const safeLine = l => String(l).replace(/[\x00-\x08\x0b-\x1f\x7f-\x9f]/g, ch => '\\x' + ch.charCodeAt(0).toString(16).padStart(2, '0'));

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const args = parseArgs(process.argv.slice(2));
  if (!args.ids.length) { console.error('usage: node tools/trace.mjs <ref E-XXXXXX | trace t_... | run pg_...> [--logs dir1,dir2] [--json]'); process.exit(2); }
  const dirs = logDirs(args.logs);
  const recs = readAll(dirs);
  let missing = 0;
  for (const id of args.ids) {
    if (!REF_RE.test(id) && !TRACE_RE.test(id)) console.error(`note: ${id} is not shaped like a ref (E-XXXXXX) or a trace/run id; searching anyway`);
    const story = collect(recs, id);
    if (!story.records.length) missing++;
    console.log(args.json ? JSON.stringify(story.records, null, 1) : render(story, id, dirs));
  }
  process.exit(missing ? 1 : 0);
}
