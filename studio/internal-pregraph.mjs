// Internal pregraph endpoint for external hosts (the Story Atom graph tools): POST /studio-internal/pregraph and
// GET /studio-internal/pregraph/:run_id. Callers are services, authorized by the shared STORY_ATOM_SERVICE_TOKEN, never by a
// person's session. A host-started run acts as the host's acting user (user_id, plus the email for the allowlist): the same
// start, resume and view code as the Studio routes, so the same gates apply. Person-started runs are not touched here.
import { createHash, timingSafeEqual } from 'node:crypto';

const fail = (status, message) => Object.assign(new Error(message), { status });

/** The shared secret is set on this process as STORY_ATOM_SERVICE_TOKEN; unset means the routes are off (404). */
export function serviceTokenOf(env) {
  const token = env.STORY_ATOM_SERVICE_TOKEN || '';
  if (!token) throw fail(503, 'service_token_unset');
  return token;
}

/** True when the Authorization header is `Bearer <token>`; compared in constant time on fixed-length digests. */
export function serviceAuthOk(header, token) {
  if (!token) return false;
  const match = /^Bearer\s+(.+)$/i.exec(String(header ?? ''));
  if (!match) return false;
  const digest = value => createHash('sha256').update(value).digest();
  return timingSafeEqual(digest(match[1]), digest(token));
}

/** The acting user of a host-started run: no session, flagged so its Story Atom calls take the service identity. */
export function hostPerson({ user_id, email, name }) {
  return { id: user_id, email: email ?? '', name, service: true, jwt: null };
}

/**
 * How a run's Story Atom MCP calls authenticate. A host-started run uses the service token plus X-User-Id; a person-started
 * run returns null, so the caller keeps its cloud token and sends no extra headers.
 */
export function serviceAuth(person, env) {
  if (!person?.service) return null;
  return { token: serviceTokenOf(env), headers: { 'X-User-Id': person.id } };
}

const CLEANUP_STAGES = new Set(['cleanup', 'l5_pass', 'living_stage', 'repair']);

/**
 * The stage a run is in: cleanup once a cleanup-type stage has reported, binding once Stage 2 has started, else time_graph.
 * Reads the keys the run has produced (kept whole, unlike the capped event list), with the pass names from the events.
 */
export function stageOf(state) {
  const keys = Object.keys(state.seen ?? {});
  const cleanupProgress = keys.some(k => k.startsWith('progress:') && CLEANUP_STAGES.has(k.slice('progress:'.length)));
  const cleanupPass = (state.events ?? []).some(e => e.type === 'stage2_pass' && CLEANUP_STAGES.has(e.pass));
  if (cleanupProgress || cleanupPass) return 'cleanup';
  if (keys.some(k => k === 'stage2_mode' || k === 'stage2_pass' || k.startsWith('binding_'))) return 'binding';
  return 'time_graph';
}

const latest = (state, type) => [...(state.events ?? [])].reverse().find(e => e.type === type);

/**
 * Progress from the run's newest events: time points saved of the total (Stage 1 batches), and the Stage 2 pass and round.
 * A value is null when its event has scrolled out of the run's capped event list.
 */
export function progressOf(state) {
  const saved = latest(state, 'stage1_batch_saved');
  const pass = latest(state, 'stage2_pass');
  const write = latest(state, 'binding_write');
  return {
    time_points_saved: saved?.saved ?? null,
    time_points_total: saved?.of ?? null,
    pass: pass?.pass ?? null,
    round: pass?.round ?? write?.round ?? null,
  };
}

/** The host's view of a run: status, stage, progress, done, blocked_reason and resumable. */
export function runView(state, resumable) {
  return {
    run_id: state.id,
    project_id: state.project ?? null,
    status: state.status,
    stage: stageOf(state),
    progress: progressOf(state),
    done: state.status === 'done',
    blocked_reason: state.status === 'blocked' ? (state.result?.reason ?? null) : null,
    resumable,
  };
}

/**
 * Mounts the two routes on the Express app. Deps are the Studio's own functions: startPregraph and resumePregraph (the gates
 * and the run start/resume paths), pregraphView (the owner check: another user's run is a 404), runState (the raw run state),
 * and users (the PREGRAPH_USERS allowlist by email). `route` is the Studio's error-to-status wrapper.
 */
export function mountInternalPregraph(app, { env, route, users, startPregraph, resumePregraph, pregraphView, runState }) {
  // Off unless the secret is set: a missing env answers 404 for both routes, before any auth check.
  const gate = (req, res, next) => {
    if (!env.STORY_ATOM_SERVICE_TOKEN) return res.status(404).json({ error: 'not_found' });
    if (!serviceAuthOk(req.get('authorization'), env.STORY_ATOM_SERVICE_TOKEN)) return res.status(401).json({ error: 'unauthorized' });
    return next();
  };
  const userId = value => {
    if (typeof value !== 'string' || !value || value.length > 200) throw fail(400, 'invalid_user');
    return value;
  };
  // Start and resume: the acting user must be on the allowlist (by email), as for a person's run.
  const actingPerson = ({ user_id, email, name }) => {
    const person = hostPerson({ user_id: userId(user_id), email: String(email ?? '').trim().toLowerCase(), name });
    if (!users.has(person.email)) throw fail(403, 'not_allowed');
    return person;
  };

  app.post('/studio-internal/pregraph', gate, route(async (req, res) => {
    const body = req.body || {};
    const person = actingPerson(body);
    // run_id resumes that run (the same path as POST /studio-api/pregraph/:id/resume); a run that cannot resume is refused there.
    if (body.run_id !== undefined) {
      if (typeof body.run_id !== 'string' || !body.run_id) throw fail(400, 'invalid_run_id');
      const r = resumePregraph(person, body.run_id);
      return res.json({ run_id: r.id, project_id: r.project, status: r.status });
    }
    // A new run starts approved: the host's call is the approval. Only name, text and project_id are taken from the body.
    const { name, text, project_id } = body;
    const r = await startPregraph(person, { name, text, project_id }, { approved: true });
    res.json({ run_id: r.id, project_id: r.project, status: r.status });
  }));

  app.get('/studio-internal/pregraph/:run_id', gate, route(async (req, res) => {
    const person = hostPerson({ user_id: userId(req.query.user_id) });
    // The owner check: pregraphView throws 404 for a run that is not this user's.
    const view = pregraphView(person, req.params.run_id);
    res.json(runView(runState(req.params.run_id), view.resumable));
  }));
}
