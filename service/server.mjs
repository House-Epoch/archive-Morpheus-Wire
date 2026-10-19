#!/usr/bin/env node
// STORY ATOM SERVICE — one long-running process, two surfaces over one state:
//   POST /mcp        MCP (streamable HTTP, JSON responses). Any agent that connects gets the skill in `initialize`.
//   GET  /events     Server-Sent Events for live UIs (run-start, job-issued, job-done, control).
//   GET  /api/runs | GET /api/runs/:id | GET /api/runs/:id/graph
//   POST /api/runs {source_path|text,name}   POST /api/runs/:id/control {action: pause|resume|note, text}
import { createServer } from 'node:http';
import { randomUUID } from 'node:crypto';
import { appendFileSync, mkdirSync } from 'node:fs';
import { SKILL, bus, listRuns, status, startRun, issue, submit, control, graphOf, DATA } from './core.mjs';
import { find as liveFind, node as liveNode, win as liveWin, source as liveSource, change as liveChange, addSource } from './living.mjs';
import { INSTR_C, INSTR_REHYDRATE } from './schema_mode.mjs';
import { readFileSync } from 'node:fs';
import { resolve, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
const ADD_SOURCE_PROMPT = readFileSync(resolve(dirname(fileURLToPath(import.meta.url)), '../skill/ADD-SOURCE.md'), 'utf8').replace(/\n$/, '');
import { startUploadedRun, startSourceRun } from './file-start.mjs';
import { startTool } from './tool-contract.mjs';
import { readableUploadError } from './upload.mjs';
const PORT = Number(process.env.PORT || process.env.SA_PORT || 7788);

const tools = [
  startTool,
  { name: 'story_atom_submit', description: 'Submit the filled form for the current job. Returns the next job, a rejection to fix, or {done:true}. Keep looping until done.', inputSchema: { type: 'object', properties: { run: { type: 'string' }, answer: { type: 'object' } }, required: ['run', 'answer'] } },
  { name: 'story_atom_next', description: 'Poll source preparation status or re-issue the current form for a run. A preparing result is not a form; call again until ready. Source failures remain available with source_error.', inputSchema: { type: 'object', properties: { run: { type: 'string' } }, required: ['run'] } },
  { name: 'story_atom_runs', description: 'List runs and their progress.', inputSchema: { type: 'object', properties: {} } },
  { name: 'story_atom_skill', description: 'The full Story Atom skill: forms, naming rules, loop.', inputSchema: { type: 'object', properties: {} } },
  { name: 'story_atom_find', description: 'Living stage (pregraph must be SATISFIED): search the graph. query matches id/label/notes; filter by type, level, or a time point range (from/to). Every read returns the verbatim 25-word source slices of the time points it touches. First contact also returns the graph overview + PROMPT C.',
    inputSchema: { type: 'object', properties: { run: { type: 'string' }, query: { type: 'string' }, type: { type: 'string' }, level: { type: 'string' }, from: { type: 'string' }, to: { type: 'string' } }, required: ['run'] } },
  { name: 'story_atom_node', description: 'Living stage: read one node (id), the edges touching it, and the verbatim source slices of its time points.',
    inputSchema: { type: 'object', properties: { run: { type: 'string' }, id: { type: 'string' } }, required: ['run', 'id'] } },
  { name: 'story_atom_window', description: 'Living stage: read the time points in a range (from/to ids) with verbatim source text, plus the nodes and edges touching them.',
    inputSchema: { type: 'object', properties: { run: { type: 'string' }, from: { type: 'string' }, to: { type: 'string' } }, required: ['run', 'from', 'to'] } },
  { name: 'story_atom_source', description: 'Living stage: the verbatim 25-word source slices for the given time point ids.',
    inputSchema: { type: 'object', properties: { run: { type: 'string' }, time_points: { type: 'array', items: { type: 'string' } } }, required: ['run', 'time_points'] } },
  { name: 'story_atom_change', description: 'Living stage: write the graph. Structure-checked only. add_time_points (new source text), place_time_points (order in the timeline), add_nodes {id,type,label,notes,at,basis,evidence?}, add_edges {from,to,relation}, update_nodes, remove_nodes, remove_edges, merges {into,members,reason}. Pregraph-created nodes may be updated/merged/removed. Replies {changed, revision} or the exact problem. During REHYDRATE, finish with done: true.\n\n' + INSTR_C + '\n\n' + INSTR_REHYDRATE,
    inputSchema: { type: 'object', properties: { run: { type: 'string' }, add_time_points: { type: 'array' }, place_time_points: { type: 'array' }, add_nodes: { type: 'array' }, add_edges: { type: 'array' }, update_nodes: { type: 'array' }, remove_nodes: { type: 'array' }, remove_edges: { type: 'array' }, merges: { type: 'array' }, done: { type: 'boolean' } }, required: ['run'] } },
  { name: 'story_atom_add_source', description: ADD_SOURCE_PROMPT,
    inputSchema: { type: 'object', properties: { run: { type: 'string' }, text: { type: 'string' } }, required: ['run', 'text'] } },
];
const agentOf = new Map();
function startInput(a, agent) {
  const sources = [a.file, a.text, a.source_path].filter(v => v !== undefined);
  if (sources.length > 1) throw new Error('CHOOSE_ONE_SOURCE');
  if (a.file) return startUploadedRun({ file: a.file, name: a.name, agent });
  if (a.source_path !== undefined) return startSourceRun({ source_path: a.source_path, name: a.name, agent });
  if (typeof a.text !== 'string') throw new Error('MISSING_SOURCE');
  return startRun({ ...a, agent });
}
async function callTool(name, a, sid) {
  if (name === 'story_atom_skill') return SKILL();
  if (name === 'story_atom_runs') return listRuns();
  if (name === 'story_atom_start') return startInput(a, agentOf.get(sid) || 'mcp client');
  if (name === 'story_atom_next') return issue(a.run);
  if (name === 'story_atom_submit') return submit(a.run, a.answer);
  if (name === 'story_atom_find') return liveFind(a.run, a);
  if (name === 'story_atom_node') return liveNode(a.run, a.id);
  if (name === 'story_atom_window') return liveWin(a.run, a.from, a.to);
  if (name === 'story_atom_source') return liveSource(a.run, a.time_points);
  if (name === 'story_atom_change') return liveChange(a.run, a);
  if (name === 'story_atom_add_source') return addSource(a.run, a.text);
  throw new Error('unknown tool ' + name);
}
// error observability: every failure carries a stable machine-readable code, a pipeline
// stage, and a correlation id; a server-side log records the same triplet. Arguments are
// never logged — no screenplay text, no signed download URLs.
const ERROR_STAGES = [
  [/^(CHOOSE_ONE_SOURCE|MISSING_SOURCE|NO_SUCH_SOURCE|SOURCE_PATH_DISABLED)$/, 'source-selection'],
  [/^(INVALID_FILE_URL|FILE_URL_NOT_ALLOWED|FILE_HOST_UNAVAILABLE|FILE_DOWNLOAD_TIMEOUT|FILE_DOWNLOAD_FAILED|FILE_TOO_LARGE)$/, 'download'],
  [/^(INVALID_FILE|EMPTY_FILE|UNSUPPORTED_FILE_TYPE|FILE_TYPE_MISMATCH|UNSUPPORTED_FILE_ENCODING|PDF_TOO_MANY_PAGES|DOCUMENT_TEXT_TOO_LARGE|PDF_NO_EXTRACTABLE_TEXT|PDF_PARSE_FAILED|DOCX_PARSE_FAILED|EMPTY_SOURCE)$/, 'extract'],
  [/^INVALID_RUN_ID$|^no such (run|source)/i, 'lookup'],
  [/^unknown tool|^unknown action/i, 'dispatch'],
];
const errorStage = e => (ERROR_STAGES.find(([re]) => re.test(e?.message || '')) || [null, 'internal'])[1];
const errorCode = e => (typeof e?.message === 'string' && /^[A-Z][A-Z0-9_]*$/.test(e.message)) ? e.message : 'INTERNAL_ERROR';
function logError(rec) {
  try { mkdirSync(DATA, { recursive: true }); appendFileSync(`${DATA}/errors.jsonl`, JSON.stringify(rec) + '\n'); } catch { /* logging must never break a request */ }
}
function mcpToolError(e, m, cid) {
  const rec = { at: new Date().toISOString(), cid, tool: m.params?.name, stage: errorStage(e), code: errorCode(e), run: m.params?.arguments?.run || null };
  logError(rec);
  return { isError: true, content: [{ type: 'text', text: readableUploadError(e) }], structuredContent: { code: rec.code, stage: rec.stage, cid } };
}
async function rpc(m, sid, cid) {
  if (m.method === 'initialize') { const c = m.params?.clientInfo; if (c?.name) agentOf.set(sid, `${c.name}${c.version ? ' ' + c.version : ''}`);
    return { protocolVersion: m.params?.protocolVersion || '2025-06-18', capabilities: { tools: {} }, serverInfo: { name: 'story-atom', version: '0.2.0' },
      instructions: 'You are connected to Story Atom. Follow this skill exactly. Begin by calling story_atom_start (or story_atom_next to resume a run).\n\n' + SKILL() }; }
  if (m.method === 'tools/list') return { tools };
  if (m.method === 'ping') return {};
  if (m.method === 'tools/call') { try { const r = await callTool(m.params.name, m.params.arguments || {}, sid);
      return { content: [{ type: 'text', text: typeof r === 'string' ? r : JSON.stringify(r) }] }; }
    catch (e) { return mcpToolError(e, m, cid); } }
  throw Object.assign(new Error('method not found'), { code: -32601 });
}

const cors = { 'Access-Control-Allow-Origin': '*', 'Access-Control-Allow-Headers': '*', 'Access-Control-Allow-Methods': 'GET,POST,DELETE,OPTIONS', 'Access-Control-Expose-Headers': 'Mcp-Session-Id' };
const body = req => new Promise(r => { let s = '', oversized = false; req.on('data', d => { if (oversized) return; s += d; if (Buffer.byteLength(s) > 262144) { oversized = true; s = ''; } }); req.on('end', () => { try { r(oversized ? null : s ? JSON.parse(s) : {}); } catch { r(null); } }); });
const send = (res, code, obj, h = {}) => { res.writeHead(code, { 'Content-Type': 'application/json', ...cors, ...h }); res.end(obj === undefined ? '' : JSON.stringify(obj)); };

createServer(async (req, res) => {
  const p = new URL(req.url, 'http://x').pathname;
  if (req.method === 'OPTIONS') return send(res, 204);
  try {
    if (p === '/mcp' && req.method === 'POST') {
      const msg = await body(req); if (!msg) return send(res, 400, { jsonrpc: '2.0', error: { code: -32700, message: 'parse error' }, id: null });
      const list = Array.isArray(msg) ? msg : [msg];
      let sid = req.headers['mcp-session-id']; if (list.some(m => m.method === 'initialize')) sid = 'sa_' + Math.random().toString(36).slice(2, 10);
      const out = [];
      const cid = req.headers['x-request-id'] || randomUUID();
      for (const m of list.filter(m => m.id !== undefined)) {
        try { out.push({ jsonrpc: '2.0', id: m.id, result: await rpc(m, sid, cid) }); }
        catch (e) { out.push({ jsonrpc: '2.0', id: m.id, error: { code: e.code || -32603, message: readableUploadError(e), data: { cid } } }); }
      }
      const h = sid ? { 'Mcp-Session-Id': sid } : {};
      if (!out.length) return send(res, 202, undefined, h);
      return send(res, 200, Array.isArray(msg) ? out : out[0], h);
    }
    if (p === '/mcp' && req.method === 'GET') return send(res, 405, { error: 'POST only' });
    if (p === '/mcp' && req.method === 'DELETE') return send(res, 200, {});
    if (p === '/events') {
      res.writeHead(200, { 'Content-Type': 'text/event-stream', 'Cache-Control': 'no-cache', Connection: 'keep-alive', ...cors });
      res.write(`event: hello\ndata: ${JSON.stringify({ runs: listRuns().slice(0, 5) })}\n\n`);
      const on = e => res.write(`event: update\ndata: ${JSON.stringify(e)}\n\n`), hb = setInterval(() => res.write(': hb\n\n'), 15000);
      bus.on('update', on); req.on('close', () => { bus.off('update', on); clearInterval(hb); }); return;
    }
    if (p === '/api/runs' && req.method === 'GET') return send(res, 200, listRuns());
    if (p === '/api/runs' && req.method === 'POST') return send(res, 200, await startInput(await body(req), 'ui'));
    let m;
    if ((m = p.match(/^\/api\/runs\/([^/]+)$/))) return send(res, 200, status(m[1]));
    if ((m = p.match(/^\/api\/runs\/([^/]+)\/graph$/))) return send(res, 200, graphOf(m[1]));
    if ((m = p.match(/^\/api\/runs\/([^/]+)\/control$/)) && req.method === 'POST') { const b = await body(req); return send(res, 200, control(m[1], b.action, b.text)); }
    if (p === '/' || p === '/health') return send(res, 200, { service: 'story-atom', mcp: '/mcp', events: '/events', runs: listRuns().length });
    send(res, 404, { error: 'not found' });
  } catch (e) { send(res, 400, { error: e.message }); }
}).listen(PORT, () => console.log(`story-atom service on http://localhost:${PORT}  (MCP: /mcp, live: /events)`));
