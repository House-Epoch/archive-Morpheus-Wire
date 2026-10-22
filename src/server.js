// MORPHEUS WIRE MCP (HTTP). Two modes, one set of tools; only storage differs:
//   cloud: Supabase (SUPABASE_URL + SUPABASE_SECRET_KEY), listens on all interfaces.
//   local: PGlite + media files in the project folder (MW_LOCAL_DIR, or MW_MODE=local + MW_PROJECT_DIR);
//          binds 127.0.0.1 only and records its address in <dir>/endpoint.json for the stdio launcher.
import { readFile } from 'node:fs/promises';
import { writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { createApp } from './core/app.js';
import { service } from './service.js';
import { LOCAL_USER, localDirOf, openLocal } from './core/local.js';

const ui = service.uiFile ? await readFile(new URL('../' + service.uiFile, import.meta.url), 'utf8') : null;
const dir = localDirOf();
const port = Number(process.env.PORT || (dir ? 0 : 3000));
let local = null, baseUrl = '';
if (dir) {
  process.env.PUBLIC_ORIGIN ||= 'https://localhost';          // config needs an https issuer; local callers never use OAuth
  process.env.QUEUE_RUNNER_ENABLED ||= 'true';                // approved jobs run here, on this machine
  local = await openLocal(dir, () => baseUrl);
  if (local.applied.length) console.log(JSON.stringify({ event: 'local_migrations', applied: local.applied.length }));
}
const app = createApp({ service: { ...service, ui }, ...(local ? { repo: local.repo, local: { user: process.env.MW_LOCAL_USER || LOCAL_USER, mediaDir: local.mediaDir } } : {}) });
const server = app.listen(port, dir ? '127.0.0.1' : '0.0.0.0', () => {
  baseUrl = 'http://127.0.0.1:' + server.address().port;
  if (dir) writeFileSync(join(dir, 'endpoint.json'), JSON.stringify({ url: baseUrl, mcp: baseUrl + '/mcp', pid: process.pid }));
  console.log(JSON.stringify({ event: 'listening', port: server.address().port, service: service.name, url: baseUrl, mcp: baseUrl + '/mcp', store: dir ? 'local' : 'cloud', ...(dir ? { dir } : {}) }));
});
// The media job queue (QUEUE_RUNNER_ENABLED=true): approved jobs to the provider, results back, held handoffs to Story Atom.
if (app.locals.queueRunner) app.locals.queue.start(Number(process.env.QUEUE_INTERVAL_MS || 5000));
server.requestTimeout = 30000;
server.headersTimeout = 15000;
server.keepAliveTimeout = 5000;
const stop = () => {
  app.locals.queue.stop();
  server.close(async () => { await local?.close(); process.exit(0); });
  setTimeout(() => process.exit(1), 10000).unref();
};
process.on('SIGTERM', stop);
process.on('SIGINT', stop);
