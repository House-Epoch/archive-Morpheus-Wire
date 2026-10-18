#!/usr/bin/env node
// Testbed CLI — operate the Testbed from a terminal. Same engine and same commands as the Testbed MCP.
//
//   npm run tb -- <command> [key=value ...]      values are parsed as JSON when they can be (numbers, true, [..], {..})
//
//   open purpose="..." [name=...] [source_path=...]     fresh project + visible window; becomes the current session
//   steer action=set_window args='{"center":0,"span":3}'
//   shot target=graph label=baseline                   saves a screenshot, prints its path
//   note kind=observation text="..." [ref=...]
//   state | telemetry | events [since=N] | knowledge | list
//   bench name=full_script
//   record record='{...storyatom.run/v1...}'
//   entry title=... summary=... method=... data='[..]' explanation=... judgment='[..]' doubts='[..]' next='[..]'
//   question question="...?" [why=...]
//   close summary="..."
//   stop                                               stops the daemon (closes open sessions)
//
// session_id defaults to the current session (the last one opened), so you rarely type it.
import { spawn } from 'node:child_process';
import { existsSync, readFileSync, writeFileSync, mkdirSync, unlinkSync } from 'node:fs';
import { resolve, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = dirname(fileURLToPath(import.meta.url)), REPO = resolve(HERE, '../..');
const PORT = Number(process.env.TESTBED_DAEMON_PORT || 5190), URL = `http://127.0.0.1:${PORT}`;
const CUR = resolve(REPO, 'records/test-sessions/.current');
const SESSIONLESS = new Set(['list', 'knowledge', 'open', 'stop']);

const [cmd, ...rest] = process.argv.slice(2);
if (!cmd || cmd === 'help' || cmd === '--help') {
  console.log(readFileSync(fileURLToPath(import.meta.url), 'utf8').split('\n').filter(l => l.startsWith('//')).map(l => l.slice(3)).join('\n'));
  process.exit(0);
}
const args = {};
for (const kv of rest) {
  const i = kv.indexOf('='); if (i < 0) { console.error(`Expected key=value, got '${kv}'`); process.exit(2); }
  const k = kv.slice(0, i), v = kv.slice(i + 1);
  try { args[k] = JSON.parse(v); } catch { args[k] = v; }
}
if (!SESSIONLESS.has(cmd) && !args.session_id && !['entry', 'question'].includes(cmd)) {
  if (!existsSync(CUR)) { console.error('No current session. Run: npm run tb -- open purpose="..."'); process.exit(2); }
  args.session_id = readFileSync(CUR, 'utf8').trim();
}
if (['entry', 'question'].includes(cmd) && !args.session_id && existsSync(CUR)) args.session_id = readFileSync(CUR, 'utf8').trim();

const ping = async () => { try { return (await fetch(`${URL}/ping`)).ok; } catch { return false; } };
if (!(await ping())) {
  if (cmd === 'stop') { console.log(JSON.stringify({ ok: true, result: 'daemon not running' })); process.exit(0); }
  spawn(process.execPath, [resolve(HERE, 'daemon.js')], { cwd: REPO, detached: true, stdio: 'ignore', windowsHide: true }).unref();
  let up = false; for (let i = 0; i < 40 && !up; i++) { await new Promise(r => setTimeout(r, 250)); up = await ping(); }
  if (!up) { console.error('Testbed daemon did not start.'); process.exit(1); }
}

const r = await (await fetch(`${URL}/call`, { method: 'POST', body: JSON.stringify({ cmd, args }) })).json();
if (r.ok && cmd === 'open') { mkdirSync(dirname(CUR), { recursive: true }); writeFileSync(CUR, r.result.session_id); }
if (r.ok && cmd === 'close' && existsSync(CUR)) unlinkSync(CUR);
console.log(JSON.stringify(r.ok ? r.result : { error: r.error }, null, 2));
process.exit(r.ok ? 0 : 1);
