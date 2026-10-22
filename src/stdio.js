// MORPHEUS WIRE over stdio (local mode), for CLIs and external LLM hosts:
//   MW_MODE=local MW_PROJECT_DIR=<project> node src/stdio.js
// The embedded database allows one process per project folder. When the app already runs this project's local server
// (endpoint.json, live pid), stdio forwards every message to it; otherwise it opens the folder itself.
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import readline from 'node:readline';

console.log = (...a) => console.error(...a);   // stdout carries JSON-RPC only
const { LOCAL_USER, localDirOf, openLocal } = await import('./core/local.js');
const dir = localDirOf();
if (!dir) { console.error('stdio mode is local only: set MW_PROJECT_DIR (with MW_MODE=local) or MW_LOCAL_DIR'); process.exit(2); }
const out = m => process.stdout.write(JSON.stringify(m) + '\n');
const alive = pid => { try { process.kill(pid, 0); return true; } catch (e) { return e.code === 'EPERM'; } };

let running = null;
try { const e = JSON.parse(readFileSync(join(dir, 'endpoint.json'), 'utf8')); if (e.pid !== process.pid && alive(e.pid)) running = e; } catch {}

if (running) {
  console.error(JSON.stringify({ event: 'forwarding', to: running.mcp }));
  const rl = readline.createInterface({ input: process.stdin });
  let chain = Promise.resolve();
  rl.on('line', line => {
    if (!line.trim()) return;
    chain = chain.then(async () => {
      const r = await fetch(running.mcp, { method: 'POST', headers: { 'content-type': 'application/json', accept: 'application/json, text/event-stream' }, body: line });
      if (r.status === 202) return;
      out(await r.json());
    }).catch(e => out({ jsonrpc: '2.0', id: null, error: { code: -32603, message: String(e.message) } }));
  });
  rl.on('close', () => chain.then(() => process.exit(0)));
} else {
  process.env.PUBLIC_ORIGIN ||= 'https://localhost';
  const { createApp } = await import('./core/app.js');
  const { service } = await import('./service.js');
  const { negotiate } = await import('./core/router.js');
  const { loadConfig, SCOPES } = await import('./core/config.js');
  const { StdioServerTransport } = await import('@modelcontextprotocol/sdk/server/stdio.js');
  const local = await openLocal(dir, () => 'http://127.0.0.1:0');   // no HTTP server here: media addresses are not served from stdio
  const app = createApp({ service: { ...service, ui: null }, repo: local.repo, local: { user: process.env.MW_LOCAL_USER || LOCAL_USER, mediaDir: local.mediaDir } });
  const profile = negotiate({ hint: 'cli', clientInfo: { name: process.env.MW_CLIENT_NAME || 'cli' }, scopes: [...SCOPES], service: loadConfig(process.env, service) });
  const server = app.locals.local.mcpServer(profile);
  await server.connect(new StdioServerTransport());
  const bye = async () => { await local.close(); process.exit(0); };
  process.stdin.on('end', bye);
}
