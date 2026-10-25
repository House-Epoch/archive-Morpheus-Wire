// EXTERNAL GRAPH (host tools story_atom_graph_build / story_atom_graph_status). A host grows the graph by starting one
// Studio pregraph run and polling it; Story Atom forwards to the Studio op's internal route and never runs the model
// itself. Contract: _satom/runs/EXTERNAL-GRAPH-CONTRACT.md. The op authenticates with SERVICE_TOKEN and acts as the
// acting user (user_id, plus email for its allowlist). Each run is mirrored in sa_runs as kind 'graph'.
const TIMEOUT_MS = 10000;
const POLL = 'poll again in 15 s';
const DONE = 'done: read story_atom_graph';
const RESUMABLE = 'resumable: call story_atom_graph_build with run_id';
const ENDED = ['blocked', 'stopped', 'failed', 'expired', 'needs_repair'];   // op statuses that finish a run without success
const fail = code => { throw new Error(code); };

// The op's status words are stored as they are, except 'running'. sa_runs rows with status 'running' are read by the
// ingest loop (story_atom_next reports them as running work) and by the startup sweep, so a graph run in progress
// is stored as 'graph_running' and never blocks the Story Atom loop.
export const storedStatus = status => (!status || status === 'running' ? 'graph_running' : String(status));

// The op's error words, made into the same upper-case code space the tools use (NOT_ALLOWED, CAP_EXCEEDED, ...).
const opCode = data => {
  const c = String(data?.error ?? '').toUpperCase();
  return /^[A-Z][A-Z0-9_]{0,63}$/.test(c) ? c : 'GRAPH_REJECTED';
};

// Forwarding client. Configuration comes from deps.graph (tests) or the environment (service):
// STUDIO_INTERNAL_URL (the op) and SERVICE_TOKEN (the shared secret). Unset, unreachable or refused by token = unavailable.
export function graphClient(deps = {}) {
  const cfg = deps.graph || {};
  const base = String(cfg.url ?? process.env.STUDIO_INTERNAL_URL ?? '').replace(/\/+$/, '');
  const token = cfg.serviceToken ?? process.env.SERVICE_TOKEN ?? '';
  const fetchImpl = cfg.fetchImpl || globalThis.fetch;
  return async (method, path, body) => {
    if (!base || !token) fail('GRAPH_SERVICE_UNAVAILABLE');
    let res;
    try {
      res = await fetchImpl(base + path, { method, signal: AbortSignal.timeout(TIMEOUT_MS),
        headers: { authorization: 'Bearer ' + token, ...(body ? { 'content-type': 'application/json' } : {}) },
        ...(body ? { body: JSON.stringify(body) } : {}) });
    } catch { fail('GRAPH_SERVICE_UNAVAILABLE'); }
    if (res.status >= 500 || res.status === 401) fail('GRAPH_SERVICE_UNAVAILABLE');
    const data = await res.json().catch(() => null);
    if (res.status === 404) fail('NO_SUCH_RUN');
    if (!res.ok) fail(opCode(data));
    return data ?? {};
  };
}

// The sa_runs row for a graph run. Its owner is kept in result.user_id (the sa_runs columns are fixed).
async function saveRun(store, user, { run_id, project_id, status, op = {} }) {
  const patch = { project_id: project_id ?? null, status: storedStatus(status), result: { user_id: user, op }, finished_at: null };
  const prev = await store.get('sa_runs', { id: run_id });
  if (prev) return store.update('sa_runs', { id: run_id }, patch);
  return store.insert('sa_runs', { id: run_id, kind: 'graph', job: 0, jobs: null, error: null, ...patch });
}

// fails closed: only a graph row this user started (or resumed) is theirs to read or resume; unknown and foreign ids look the same
const ownsRun = (row, user) => row?.kind === 'graph' && row.result?.user_id === user;

// story_atom_graph_build: start (or resume with run_id) one op run. `text` is the source as plain text, already read
// the way story_atom_start reads it (undefined when resuming an existing project or run).
export async function graphBuild(store, user, a, { client, text }) {
  if (a.run_id) { const prev = await store.get('sa_runs', { id: a.run_id }); if (!ownsRun(prev, user)) fail('NO_SUCH_RUN'); }
  const person = await store.get('sa_users', { id: user });
  const body = { user_id: user, ...(person?.email ? { email: person.email } : {}), ...(a.name ? { name: String(a.name) } : {}),
    ...(text !== undefined ? { text } : {}), ...(a.project_id ? { project_id: a.project_id } : {}), ...(a.run_id ? { run_id: a.run_id } : {}) };
  const out = await client('POST', '/studio-internal/pregraph', body);
  if (typeof out.run_id !== 'string' || !out.run_id) fail('GRAPH_REJECTED');
  await saveRun(store, user, { run_id: out.run_id, project_id: out.project_id ?? a.project_id, status: out.status, op: { status: out.status } });
  return { run_id: out.run_id, project_id: out.project_id ?? a.project_id ?? null, status: out.status ?? 'running', poll: 'story_atom_graph_status' };
}

// the next line for a run that ended without success and cannot resume: say so, so the host stops polling it
const endedNext = view => `ended: ${view.status}${view.blocked_reason ? ` (${view.blocked_reason})` : ''}; call story_atom_graph_build without run_id for a new run`;

// story_atom_graph_status: the op's view of the run, plus what the host does next.
export async function graphStatus(store, user, { run_id }, { client }) {
  const prev = await store.get('sa_runs', { id: run_id });
  if (!ownsRun(prev, user)) fail('NO_SUCH_RUN');
  const view = await client('GET', `/studio-internal/pregraph/${encodeURIComponent(run_id)}?user_id=${encodeURIComponent(user)}`);
  const done = view.done === true || view.status === 'done';
  const ended = !done && view.resumable !== true && ENDED.includes(view.status);
  const next = done ? DONE : view.resumable === true ? RESUMABLE : ended ? endedNext(view) : POLL;
  await saveRun(store, user, { run_id, project_id: view.project_id ?? prev?.project_id, status: view.status, op: { ...view } });
  return { ...view, run_id, next };
}
