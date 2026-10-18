// Testbed daemon — keeps sessions (and their visible windows) alive between CLI commands.
// Started automatically by the CLI. POST /call {cmd, args} → JSON. Same engine as the MCP.
import http from 'node:http';
import { Testbed } from './engine.js';

export const DAEMON_PORT = Number(process.env.TESTBED_DAEMON_PORT || 5190);
const tb = new Testbed();

// Report keeper launches with the local server: any new run, entry or question rebuilds the PDF. Dies with the daemon.
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';
const ROOT = fileURLToPath(new URL('../../', import.meta.url));
const reportWatcher = spawn(process.execPath, ['scripts/watch_report.js'], { cwd: ROOT, stdio: 'inherit', windowsHide: true });
for (const sig of ['exit', 'SIGINT', 'SIGTERM']) process.on(sig, () => { try { reportWatcher.kill(); } catch {} });

export const COMMANDS = {
  list: () => tb.list(),
  knowledge: () => tb.knowledge(),
  open: a => tb.open(a),
  steer: a => tb.steer(a.session_id, a.action, a.args ?? {}),
  shot: async a => { const r = await tb.screenshot(a.session_id, a); return { file: r.file }; },
  state: a => tb.state(a.session_id),
  telemetry: a => tb.telemetry(a.session_id),
  events: a => tb.events(a.session_id, a.since ?? 0),
  note: a => tb.note(a.session_id, a),
  bench: a => tb.runBenchmark(a.session_id, a.name, a),
  record: a => tb.record(a.session_id, a.record),
  entry: a => tb.writeEntry(a.session_id, a),
  question: a => tb.openQuestion(a.session_id, a),
  close: a => tb.close(a.session_id, a),
  stop: async () => { setTimeout(async () => { for (const id of [...tb.sessions.keys()]) await tb.close(id, { summary: 'Daemon stopped with the session still open.' }).catch(() => {}); await tb.shutdown(); process.exit(0); }, 50); return { stopping: true }; },
};

http.createServer(async (req, res) => {
  const send = (code, o) => { res.writeHead(code, { 'content-type': 'application/json' }); res.end(JSON.stringify(o, null, 2)); };
  if (req.method === 'GET' && req.url === '/ping') return send(200, { ok: true, pid: process.pid, open: tb.sessions.size });
  if (req.method !== 'POST' || req.url !== '/call') return send(404, { error: 'POST /call {cmd, args}' });
  let body = ''; for await (const c of req) body += c;
  try {
    const { cmd, args = {} } = JSON.parse(body || '{}');
    if (!COMMANDS[cmd]) return send(400, { error: `Unknown command '${cmd}'. One of: ${Object.keys(COMMANDS).join(', ')}` });
    send(200, { ok: true, result: await COMMANDS[cmd](args) });
  } catch (e) { send(200, { ok: false, error: String(e?.message ?? e) }); }
}).listen(DAEMON_PORT, '127.0.0.1', () => console.log(`testbed daemon on 127.0.0.1:${DAEMON_PORT} (pid ${process.pid})`));
