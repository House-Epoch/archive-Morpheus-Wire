#!/usr/bin/env node
// STORY ATOM over stdio (local mode): newline-delimited JSON-RPC on stdin/stdout, for CLIs and external LLM hosts.
// Same tools and dispatcher as the HTTP service. If the app already holds this project's store, calls are
// forwarded to that running local server (endpoint.json) so there is only ever one writer.
//   SA_PROJECT_DIR=<project> SA_MODE=local node service/stdio.mjs
import fs from 'node:fs';
import path from 'node:path';
import readline from 'node:readline';
import { localDefaults, boot } from './boot.mjs';
import { localDirOf } from './sa/store/index.mjs';
import { SCOPES } from './sa/auth.mjs';

console.log = (...a) => console.error(...a);   // stdout carries JSON-RPC only
const env = localDefaults(process.env);
const dir = localDirOf(env);
if (!dir) { console.error('stdio mode is local only: set SA_PROJECT_DIR (with SA_MODE=local) or SA_LOCAL_DIR'); process.exit(2); }
const out = msg => process.stdout.write(JSON.stringify(msg) + '\n');

let dispatch;
try {
  const store = await boot(env);
  const { createApp } = await import('./app.mjs');
  const app = createApp({ store, env, log: rec => console.error(JSON.stringify(rec)) });
  const who = { user_id: env.SA_LOCAL_USER, scopes: [...SCOPES], local: true };
  dispatch = m => app.rpc(m, 'stdio', who);
  process.on('exit', () => store.close?.());
} catch (e) {
  if (e.message !== 'STORE_LOCKED') throw e;
  const { mcp } = JSON.parse(fs.readFileSync(path.join(dir, 'endpoint.json'), 'utf8'));
  let sid;
  dispatch = async m => {
    const r = await fetch(mcp, { method: 'POST', headers: { 'content-type': 'application/json', ...(sid ? { 'mcp-session-id': sid } : {}) }, body: JSON.stringify(m) });
    sid = r.headers.get('mcp-session-id') || sid;
    if (r.status === 202) return undefined;
    const body = await r.json();
    if (body.error) throw Object.assign(new Error(body.error.message), { code: body.error.code });
    return body.result;
  };
  console.error(JSON.stringify({ event: 'forwarding', to: mcp }));
}

const rl = readline.createInterface({ input: process.stdin });
let pending = Promise.resolve();
rl.on('line', line => {
  if (!line.trim()) return;
  pending = pending.then(async () => {
    let m; try { m = JSON.parse(line); } catch { return out({ jsonrpc: '2.0', id: null, error: { code: -32700, message: 'parse error' } }); }
    if (m.id === undefined) return;   // notifications need no answer
    try { out({ jsonrpc: '2.0', id: m.id, result: await dispatch(m) }); }
    catch (e) { out({ jsonrpc: '2.0', id: m.id, error: { code: e.code || -32603, message: e.code ? e.message : 'internal error' } }); }
  });
});
rl.on('close', () => pending.then(() => process.exit(0)));
