// 0.7 HEADLESS CONTRACT RUN (live, no mocks): starts the engine on a temp projects folder and drives every call the app
// uses, end to end, against real files, real CLIs and the real local Story Atom / Morpheus Wire.
//   node engine/test/contract.live.mjs <source file> [points=24] [cap=12]
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const ENGINE = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', 'server.mjs');
const [src, pointsArg = '24', capArg = '12'] = process.argv.slice(2);
const root = fs.mkdtempSync(path.join(os.tmpdir(), 'mw-contract-'));
const PORT = 7790 + Math.floor(Math.random() * 100);
const base = `http://127.0.0.1:${PORT}/api`;
const results = [];
const check = (name, ok, detail) => { results.push({ name, ok: Boolean(ok), detail }); console.log((ok ? 'PASS ' : 'FAIL ') + name + (detail !== undefined ? '  ' + JSON.stringify(detail).slice(0, 300) : '')); };
const j = async (method, p, body) => { const r = await fetch(base + p, { method, headers: { 'content-type': 'application/json' }, body: body ? JSON.stringify(body) : undefined }); return { status: r.status, body: await r.json() }; };

let engine;
const start = () => new Promise((resolve, reject) => {
  engine = spawn(process.execPath, [ENGINE, '--port', String(PORT)], { env: { ...process.env, MORPHEUS_PROJECTS_DIR: root } });
  let b = ''; engine.stdout.on('data', d => { b += d; if (b.includes('"listening"')) resolve(); });
  engine.stderr.on('data', d => process.stderr.write('[engine] ' + d));
  engine.on('exit', c => reject(new Error('engine exited ' + c + '\n' + b.slice(-2000))));
});
const stop = () => new Promise(r => { engine.removeAllListeners('exit'); engine.once('exit', r); engine.kill(); });

const events = [];
const listen = async () => {
  const r = await fetch(base + '/events');
  const reader = r.body.getReader(); let buf = '';
  (async () => { for (;;) { const { value, done } = await reader.read(); if (done) break; buf += new TextDecoder().decode(value); let i; while ((i = buf.indexOf('\n\n')) >= 0) { const chunk = buf.slice(0, i); buf = buf.slice(i + 2); const d = chunk.split('\n').find(l => l.startsWith('data: ')); if (d) events.push(JSON.parse(d.slice(6))); } } })().catch(() => {});
};
const waitFor = async (pred, ms) => { const t0 = Date.now(); for (;;) { const e = events.find(pred); if (e) return e; if (Date.now() - t0 > ms) return null; await new Promise(r => setTimeout(r, 250)); } };

await start(); await listen();
const h = await j('GET', '/health');
check('health', h.status === 200 && h.body.ok, h.body.deps);

const pv = await j('GET', '/providers');
const states = Object.fromEntries(pv.body.providers.map(p => [p.provider, p.state]));
check('provider status for all five', ['claude', 'codex', 'agy', 'grok', 'kimi'].every(k => ['not_installed', 'needs_auth', 'connected'].includes(states[k])), states);

const created = await j('POST', '/projects', { name: path.basename(src).replace(/\.[^.]+$/, '').replace(/_/g, ' ') });
const id = created.body.id;
check('create project folder', created.status === 200 && fs.existsSync(path.join(root, id, '.morpheus', 'project.json')), id);

const opened = await j('POST', `/projects/${id}/open`);
check('open: Story Atom + Morpheus Wire on loopback', /^http:\/\/127\.0\.0\.1:\d+$/.test(opened.body.storyatom) && /^http:\/\/127\.0\.0\.1:\d+$/.test(opened.body.morpheus), { sa: opened.body.storyatom, mw: opened.body.morpheus });

const bytes = fs.readFileSync(src);
const up = await (await fetch(`${base}/projects/${id}/source?name=${encodeURIComponent(path.basename(src))}`, { method: 'POST', body: bytes })).json();
check('source ingested (auto text extraction)', /^project_/.test(up.project_id || ''), up);
let g;
for (let i = 0; i < 120; i++) { g = (await j('GET', `/projects/${id}/graph`)).body; if (g.job?.stage === 'extract') break; await new Promise(r => setTimeout(r, 500)); }
check('time points cut', g.graph.timepoints.length > 0 && g.job?.stage === 'extract', { time_points: g.graph.timepoints.length, stage: g.job?.stage });

const t1 = Date.now();
await j('POST', `/projects/${id}/stage1`, { limit: Number(pointsArg), cap: Number(capArg) });
const s1 = await waitFor(e => e.type === 'stage1_done' || e.type === 'stage1_error', 20 * 60 * 1000);
check('stage 1 parallel extract applied in order', s1?.type === 'stage1_done' && s1.this_run === Number(pointsArg) && s1.applied === Number(pointsArg) && s1.peak_live <= Number(capArg), { ...s1, seconds: ((Date.now() - t1) / 1000).toFixed(1) });
g = (await j('GET', `/projects/${id}/graph`)).body;
check('graph has nodes for the navigator', g.graph.nodes.length > 0 && g.graph.edges.length > 0, { nodes: g.graph.nodes.length, edges: g.graph.edges.length, cursor: g.job?.job });

const sel = await j('POST', `/projects/${id}/chat/select`, { provider: 'codex', model: 'gpt-6-luna', effort: 'medium' });
check('chat model selected', sel.status === 200, sel.body);
await j('POST', `/projects/${id}/chat`, { text: 'Using the story-atom tools, open this project and tell me how many time points and how many character nodes it has. One line.' });
const reply = await waitFor(e => e.type === 'chat_reply' || e.type === 'chat_error', 5 * 60 * 1000);
check('chat answers through local Story Atom', reply?.type === 'chat_reply' && reply.status === 'ok' && /\d/.test(reply.text || ''), reply?.text?.slice(0, 300) || reply);

const task = await j('POST', `/projects/${id}/tasks`, { prompt: 'Using the story-atom tools, reply with only the exact number of time points in this project.' });
check('task queued with persisted id', /^task_/.test(task.body.task?.id || ''), task.body.task);
await j('POST', `/projects/${id}/close`);
await stop(); events.length = 0; await start(); await listen();
const reopened = await j('POST', `/projects/${id}/open`);
check('reopen sees the queued task', reopened.body.queued_tasks === 1, reopened.body.queued_tasks);
const resumed = await waitFor(e => e.type === 'chat_resumed' || e.type === 'chat_error', 5 * 60 * 1000);
const taskReply = events.find(e => e.type === 'chat_reply' && e.task);
check('same conversation resumed and task ran', resumed?.type === 'chat_resumed' && resumed.resumed === true && resumed.tasks_run === 1 && taskReply?.status === 'ok', { resumed, reply: taskReply?.text?.slice(0, 200) });
const queue = fs.readFileSync(path.join(root, id, '.morpheus', 'tasks', 'queue.jsonl'), 'utf8').trim().split('\n').map(l => JSON.parse(l));
check('task reached a terminal state tied to its output', queue.every(t => t.status === 'done'), queue);
check('user log written in the project folder', fs.existsSync(path.join(root, id, '.morpheus', 'user', 'log.jsonl')));

await j('POST', `/projects/${id}/close`); await stop();
const failed = results.filter(r => !r.ok);
fs.writeFileSync(path.join(root, 'contract-results.json'), JSON.stringify({ src, results }, null, 2));
console.log(`\n${results.length - failed.length}/${results.length} passed   projects folder: ${root}`);
process.exit(failed.length ? 1 : 0);
