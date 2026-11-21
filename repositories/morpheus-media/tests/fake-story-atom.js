import express from 'express';
import { createHash, randomBytes } from 'node:crypto';

// A stand-in for Story Atom's private handoff API (docs/samo 01 §3), in memory. down() makes it answer 503 like an
// unreachable service; up() brings it back. Everything Morpheus Wire hands over is recorded for assertions.
//
// Press contract (job MW-3): press() is the person's widget press. Like Story Atom it mints a one-time press token
// press_<32 hex> bound to {user_id, project_id, workspace_id, action, payload_hash}, single use, expiring in 10 minutes
// (sa_presses), and returns the body to hand over with its press_id. verify_press answers {valid:true} once, for exactly
// that binding, from the same user (X-User-Id), and marks it used; anything else is {valid:false, reason}.
// payload_hash: sha256 hex of the canonical JSON of the forwarded body without press_id (keys sorted at every depth).
export const PRESS_TTL_MS = 10 * 60_000;
const canonical = v => Array.isArray(v) ? '[' + v.map(x => canonical(x === undefined ? null : x)).join(',') + ']'
  : v && typeof v === 'object' ? '{' + Object.keys(v).sort().filter(k => v[k] !== undefined).map(k => JSON.stringify(k) + ':' + canonical(v[k])).join(',') + '}'
  : JSON.stringify(v);
export const hashPayload = ({ press_id, ...body }) => createHash('sha256').update(canonical(body)).digest('hex');
export const SERVICE_TOKEN = 'test-service-token-0123456789abcdef0123456789';
export async function fakeStoryAtom({ token = SERVICE_TOKEN } = {}) {
  // graph: the graph fields Story Atom answers with (style_ref and the story confirmed by default; set style_ref null to refuse references, story_confirmed false to refuse the story gate).
  const state = { down: false, now: () => Date.now(), presses: new Map(), tokens: new Map(), required: new Map(), stale: new Map(), workspaces: new Map(), storyMaps: new Map(), notes: [], intake: false, intakes: [], graphNotes: true, links: [], flags: [], frames: [], calls: [],
    graph: { style_ref: 'media_style_0001', story_confirmed: true } };
  const app = express();
  app.use(express.json());
  app.use((req, res, next) => {
    if (state.down) return res.status(503).json({ error: 'unavailable' });
    if (req.get('authorization') !== 'Bearer ' + token) return res.status(401).json({ error: 'unauthorized' });
    state.calls.push({ path: req.path, user: req.get('x-user-id') || null, body: req.body });
    next();
  });
  app.get('/internal/health', (_q, res) => res.json({ status: 'ok' }));
  app.post('/internal/verify_token', (req, res) => {
    const hit = state.tokens.get(req.body.token);
    res.json(hit ? { active: true, ...hit } : { active: false });
  });
  app.post('/internal/verify_press', (req, res) => {
    const b = req.body || {}, p = state.presses.get(b.press_id);
    const reason = !p ? 'unknown' : p.used_at ? 'used' : p.expires_at <= state.now() ? 'expired'
      : req.get('x-user-id') !== b.user_id || ['user_id', 'project_id', 'workspace_id', 'action', 'payload_hash'].some(k => p[k] !== b[k]) ? 'mismatch' : null;
    if (reason) return res.json({ valid: false, reason });
    p.used_at = state.now();
    res.json({ valid: true });
  });
  const key = req => req.get('x-user-id') + ':' + req.body.project_id + ':' + req.body.workspace_id;
  app.post('/internal/required_media', (req, res) => res.json({ items: state.required.get(key(req)) || [] }));
  // workspaces: project_id -> [{ workspace_id, name }]; a project not set answers 404 like a Story Atom without the endpoint.
  app.post('/internal/project_workspaces', (req, res) => state.workspaces.has(req.body.project_id) ? res.json({ workspaces: state.workspaces.get(req.body.project_id) }) : res.status(404).json({ error: 'not_found' }));
  // graph notes: recorded; direct answers like sa-graphnote v1 (written, changed), inbox answers a queued run.
  // media intake (story-atom PR #43): answered only when state.intake is true, else 404 like a Story Atom without it.
  app.post('/internal/media_intake', (req, res) => { if (!state.intake) return res.status(404).json({ error: 'not_found' }); state.intakes.push({ user: req.get('x-user-id'), ...req.body }); res.json({ intake: 1, node: req.body.assign?.node ?? null, tagged_media_id: req.body.tagged_media_id ?? null }); });
  app.post('/internal/graph_note_write', (req, res) => { if (!state.graphNotes) return res.status(404).json({ error: 'not_found' }); state.notes.push({ path: 'direct', user: req.get('x-user-id'), ...req.body }); res.json({ path: 'direct', schema_version: 1, project_id: req.body.project_id, request_id: req.body.origin?.request_id ?? null, written: 1, rejected: 0, rejected_kinds: [], changed: true }); });
  app.post('/internal/graph_note_inbox', (req, res) => { if (!state.graphNotes) return res.status(404).json({ error: 'not_found' }); state.notes.push({ path: 'inbox', user: req.get('x-user-id'), ...req.body }); res.json({ path: 'inbox', schema_version: 1, project_id: req.body.project_id, inbox_id: 'inbox_0001', run: 'run_0001', status: 'queued', done: false, request_id: req.body.origin?.request_id ?? null, poll: 'story_atom_run' }); });
  app.post('/internal/workspace_nodes', (_req, res) => res.json({ nodes: [], time_points: [] }));
  app.post('/internal/story_map', (req, res) => state.storyMaps.has(req.body.project_id) ? res.json(state.storyMaps.get(req.body.project_id)) : res.status(404).json({ error: 'not_found' }));
  app.post('/internal/stale_set', (req, res) => res.json({ items: state.stale.get(key(req)) || [] }));
  // nodes: node id -> the fields Story Atom answers for that node on top of the project-wide graph (a fresh, partly enriched story).
  app.post('/internal/graph_fields', (req, res) => res.json({ ...state.graph, ...(req.body?.node ? state.nodes?.get(req.body.node) : null) }));
  // The board holding a time point (cast with their sheet field); a board no test set has no cast.
  app.post('/internal/board_inputs', (req, res) => res.json(state.boards?.get(req.body.time_point) ?? { node: req.body.time_point, time_points: [], cast: [], props: [], location: null }));
  // reject: {status, body} makes the link doors answer a Story Atom refusal (e.g. 400 {error:'no_style_node', problems:[...]}).
  app.post('/internal/link_media', (req, res) => { if (state.reject) return res.status(state.reject.status).json(state.reject.body); state.links.push({ user: req.get('x-user-id'), ...req.body }); res.json({ ok: true, ...(state.linkAnswer?.(req.body) ?? {}) }); });
  app.post('/internal/raise_flag', (req, res) => { state.flags.push({ user: req.get('x-user-id'), ...req.body }); res.json({ ok: true, flag_id: 'flag_' + state.flags.length }); });
  app.post('/internal/frame_flag', (req, res) => { state.frames.push({ user: req.get('x-user-id'), ...req.body }); res.json({ ok: true }); });
  const server = app.listen(0, '127.0.0.1');
  await new Promise(r => server.on('listening', r));
  const url = 'http://127.0.0.1:' + server.address().port;
  return {
    url, token, state,
    down: () => { state.down = true; }, up: () => { state.down = false; },
    require: (user, project, workspace, items) => state.required.set(user + ':' + project + ':' + workspace, items),
    staleFor: (user, project, workspace, items) => state.stale.set(user + ':' + project + ':' + workspace, items),
    // The person's press: mint the token for this action and body; returns the body to hand over (with press_id).
    press: (user, action, body, { ttl_ms = PRESS_TTL_MS } = {}) => {
      const press_id = 'press_' + randomBytes(16).toString('hex');
      state.presses.set(press_id, { user_id: user, project_id: body.project_id, workspace_id: body.workspace_id, action, payload_hash: hashPayload(body),
        expires_at: state.now() + ttl_ms, used_at: null });
      return { ...body, press_id };
    },
    close: () => new Promise(r => server.close(r)),
  };
}
