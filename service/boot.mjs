// Shared boot for both transports (HTTP server.mjs, stdio stdio.mjs): local-mode defaults, store, local user, run sweep.
import { openStore, localDirOf } from './sa/store/index.mjs';
import { sweepInterruptedRuns } from './sa/runs.mjs';
import { isUserId } from './sa/ids.mjs';

export const LOCAL_USER = 'user_local';

export function isLocal(env = process.env) { return Boolean(localDirOf(env)); }

/** Fills local-mode defaults in place: one local user, no cloud identity. */
export function localDefaults(env = process.env) {
  if (!isLocal(env)) return env;
  env.SA_LOCAL_USER ||= LOCAL_USER;
  return env;
}

export async function boot(env = process.env) {
  localDefaults(env);
  const store = await openStore(env);
  for (const id of [env.SA_LOCAL_USER, !env.SERVICE_TOKEN && env.SA_DEV_USER].filter(Boolean)) {
    if (!isUserId(id)) throw new Error('local/dev user must look like user_<name>');
    if (!(await store.get('sa_users', { id }))) await store.insert('sa_users', { id, email: null, display_name: id.slice(5), auth_subject: null });
  }
  try {
    const swept = await sweepInterruptedRuns(store);
    if (swept.length) console.error(JSON.stringify({ event: 'runs_interrupted', count: swept.length }));
  } catch {
    console.error(JSON.stringify({ event: 'run_sweep_failed' }));
  }
  return store;
}
