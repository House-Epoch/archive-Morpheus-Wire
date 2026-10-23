#!/usr/bin/env node
// STORY ATOM SERVICE entry: one store (Supabase sa_* when SUPABASE_URL + SUPABASE_SECRET_KEY are set, else in-memory
// for local runs), the startup sweep of interrupted runs, then the HTTP app (MCP + internal handoffs). See app.mjs.
import { createServer } from 'node:http';
import { createStore } from './sa/store/index.mjs';
import { sweepInterruptedRuns } from './sa/runs.mjs';
import { isUserId } from './sa/ids.mjs';
import { createApp } from './app.mjs';

const PORT = Number(process.env.PORT || process.env.SA_PORT || 7788);
const store = createStore();

// commit saving (SA_COMMIT_SAVE=1): apply unapplied graph_commit rows before serving, or stop (stale reads otherwise)
if (store.recover) {
  try {
    const r = await store.recover();
    console.error(JSON.stringify({ event: 'commit_recover', ...r }));
  } catch (error) {
    console.error(JSON.stringify({ event: 'commit_recover_failed', error: String(error?.message || error) }));
    process.exit(1);
  }
}
if (store.commit) console.error(JSON.stringify({ event: 'commit_save', enabled: true, exclude: process.env.SA_COMMIT_SAVE_EXCLUDE || null }));

// local development only (never with a SERVICE_TOKEN set): tool calls without a token act as this user
if (process.env.SA_DEV_USER && !process.env.SERVICE_TOKEN) {
  if (!isUserId(process.env.SA_DEV_USER)) throw new Error('SA_DEV_USER must look like user_<name>');
  if (!(await store.get('sa_users', { id: process.env.SA_DEV_USER })))
    await store.insert('sa_users', { id: process.env.SA_DEV_USER, email: null, display_name: process.env.SA_DEV_USER.slice(5), auth_subject: null });
}

try {
  const swept = await sweepInterruptedRuns(store);
  if (swept.length) console.error(JSON.stringify({ event: 'runs_interrupted', count: swept.length }));
} catch {
  console.error(JSON.stringify({ event: 'run_sweep_failed' }));   // the store may be down at boot; the sweep runs again on the next start
}

createServer(createApp({ store })).listen(PORT, () => console.log(`story-atom service on http://localhost:${PORT}  (MCP: /mcp, store: ${store.kind})`));
