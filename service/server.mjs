#!/usr/bin/env node
// STORY ATOM SERVICE entry: one store (Supabase sa_* when SUPABASE_URL + SUPABASE_SECRET_KEY are set, else in-memory
// for local runs, kept in SA_DEV_STORE_FILE when that is set), the startup sweep of interrupted runs, then the HTTP app
// (MCP + internal handoffs). See app.mjs.
import { createServer } from 'node:http';
import { createStore } from './sa/store/index.mjs';
import { sweepInterruptedRuns } from './sa/runs.mjs';
import { isUserId } from './sa/ids.mjs';
import { createApp, withDevDefaults } from './app.mjs';
import { callModel } from './sa/hybrid/model-governor.mjs';
import { decideCaller } from './sa/decide-model.mjs';
import { devInternalToken, withDevInternalToken } from './sa/dev-link.mjs';
import { DEV_HOSTS, devOpen } from './sa/dev-local.mjs';

const PORT = Number(process.env.PORT || process.env.SA_PORT || 3216);
const env = withDevInternalToken(withDevDefaults(process.env, PORT));
if (env.SA_PUBLIC_URL !== process.env.SA_PUBLIC_URL) console.error(JSON.stringify({ event: 'dev_public_url', url: env.SA_PUBLIC_URL }));
// local development only: the dev internal link to a local Morpheus Wire (refused outside dev mode; the token is never logged)
if (devInternalToken(env)) console.error(JSON.stringify({ event: 'dev_internal_link', morpheus: env.MW_INTERNAL_URL || null }));
const store = createStore(env);

// commit saving (SA_COMMIT_SAVE=1): apply unapplied graph_commit rows before serving. A project that cannot apply retries in the background and
// may read stale until it does; only a store that cannot be read at all stops the service.
if (store.recover) {
  try {
    const r = await store.recover();
    console.error(JSON.stringify({ event: 'commit_recover', ...r }));
  } catch (error) {
    console.error(JSON.stringify({ event: 'commit_recover_failed', error: String(error?.message || error) }));
    process.exit(1);
  }
}
if (store.commit) console.error(JSON.stringify({ event: 'commit_save', enabled: true, exclude: env.SA_COMMIT_SAVE_EXCLUDE || null }));

// local development only (never with a SERVICE_TOKEN set): tool calls without a token act as this user
if (env.SA_DEV_USER && !env.SERVICE_TOKEN) {
  if (!isUserId(env.SA_DEV_USER)) throw new Error('SA_DEV_USER must look like user_<name>');
  if (!(await store.get('sa_users', { id: env.SA_DEV_USER })))
    await store.insert('sa_users', { id: env.SA_DEV_USER, email: null, display_name: env.SA_DEV_USER.slice(5), auth_subject: null });
}

try {
  const swept = await sweepInterruptedRuns(store);
  if (swept.length) console.error(JSON.stringify({ event: 'runs_interrupted', count: swept.length }));
} catch {
  console.error(JSON.stringify({ event: 'run_sweep_failed' }));   // the store may be down at boot; the sweep runs again on the next start
}

const app = createApp({ store, env, deps: { callModel: decideCaller(callModel) } });
// Tokenless local dev listens on the loopback addresses only (both, since "localhost" may resolve to either); a hosted service on all.
if (devOpen(env)) for (const host of DEV_HOSTS) createServer(app).listen(PORT, host, () => console.log(`story-atom service (local dev, ${host} only) on port ${PORT}  (MCP: /mcp, store: ${store.kind})`));
else createServer(app).listen(PORT, () => console.log(`story-atom service on http://localhost:${PORT}  (MCP: /mcp, store: ${store.kind})`));
