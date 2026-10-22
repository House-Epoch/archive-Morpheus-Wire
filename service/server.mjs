#!/usr/bin/env node
// STORY ATOM SERVICE (HTTP). Modes, one set of tools, only storage differs (see sa/store/index.mjs):
//   cloud: Supabase sa_*; listens on all interfaces (hosted).
//   local: project-folder files (SA_LOCAL_DIR or SA_MODE=local + SA_PROJECT_DIR); binds 127.0.0.1 only and
//          records its address in <store dir>/endpoint.json so the stdio launcher can reach it.
import fs from 'node:fs';
import path from 'node:path';
import { createServer } from 'node:http';
import { boot, isLocal } from './boot.mjs';
import { createApp } from './app.mjs';

const local = isLocal();
const PORT = Number(process.env.PORT || process.env.SA_PORT || (local ? 0 : 7788));
const store = await boot();
const server = createServer(createApp({ store }));
server.listen(PORT, local ? '127.0.0.1' : undefined, () => {
  const url = `http://127.0.0.1:${server.address().port}`;
  if (local) fs.writeFileSync(path.join(store.dir, 'endpoint.json'), JSON.stringify({ url, mcp: url + '/mcp', pid: process.pid }));
  console.log(JSON.stringify({ event: 'listening', service: 'story-atom', url, mcp: url + '/mcp', store: store.kind, ...(local ? { dir: store.dir } : {}) }));
});
const stop = async () => { server.close(); await store.close?.(); process.exit(0); };
process.on('SIGINT', stop);
process.on('SIGTERM', stop);
