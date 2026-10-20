import express from 'express';

// A stand-in for Story Atom's private handoff API (docs/samo 01 §3), in memory. down() makes it answer 503 like an
// unreachable service; up() brings it back. Everything Morpheus Wire hands over is recorded for assertions.
export const SERVICE_TOKEN = 'test-service-token-0123456789abcdef0123456789';
export async function fakeStoryAtom({ token = SERVICE_TOKEN } = {}) {
  const state = { down: false, tokens: new Map(), required: new Map(), stale: new Map(), links: [], flags: [], frames: [], calls: [] };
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
  const key = req => req.get('x-user-id') + ':' + req.body.project_id + ':' + req.body.workspace_id;
  app.post('/internal/required_media', (req, res) => res.json({ items: state.required.get(key(req)) || [] }));
  app.post('/internal/stale_set', (req, res) => res.json({ items: state.stale.get(key(req)) || [] }));
  app.post('/internal/link_media', (req, res) => { state.links.push({ user: req.get('x-user-id'), ...req.body }); res.json({ ok: true }); });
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
    close: () => new Promise(r => server.close(r)),
  };
}
