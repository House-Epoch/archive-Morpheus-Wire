import test from 'node:test';
import assert from 'node:assert/strict';
import { mcpService, stack } from './stack.js';
import { fakeStoryAtom } from './fake-story-atom.js';
import { users, PROJECT } from './helpers.js';

// Graph notes from media (EJ Q1): the calling agent picks direct or inbox; Morpheus Wire forwards the note to Story Atom's
// sa-graphnote contract exactly as given, with origin morpheus_media, and returns Story Atom's answer. It never writes the graph.
async function wired(t) {
  const sa = await fakeStoryAtom(); t.after(sa.close);
  const s = await stack({ service: { ...mcpService, ui: '<!doctype html><title>media</title>' }, env: { SA_INTERNAL_URL: sa.url, SERVICE_TOKEN: sa.token } }); t.after(s.close);
  const call = s.call; s.call = (name, args) => call(name, args, { client: 'chatgpt' });
  sa.state.tokens.set(s.token, { user_id: users[0] });
  return { sa, s };
}
const note = { text: 'Julie always wears the red scarf in the kitchen scenes.', kind: 'note', about: ['character_julie'], time_points: ['time_point_0003'] };

test('direct: the note goes to Story Atom as given, with origin morpheus_media; the answer comes back', async t => {
  const { sa, s } = await wired(t);
  const r = await s.call('send_graph_note', { project_id: PROJECT, path: 'direct', note, agent: 'studio_chat_agent', request_id: 'req_1' });
  assert.equal(r.isError, undefined, r.content?.[0]?.text);
  assert.deepEqual(sa.state.notes, [{ path: 'direct', user: users[0], project_id: PROJECT, note, origin: { surface: 'morpheus_media', agent: 'studio_chat_agent', request_id: 'req_1' } }]);
  assert.equal(r._meta['mw/payload'].changed, true);
  assert.match(r.content[0].text, /changed the graph/);
});

test('inbox: the note is queued for Postman and the run is returned; forms are refused on the inbox path', async t => {
  const { sa, s } = await wired(t);
  const r = await s.call('send_graph_note', { project_id: PROJECT, path: 'inbox', note: { ...note, kind: 'correction', hint_level: 3 } });
  assert.equal(r.isError, undefined, r.content?.[0]?.text);
  assert.deepEqual([sa.state.notes[0].path, sa.state.notes[0].item.kind, sa.state.notes[0].origin], ['inbox', 'correction', { surface: 'morpheus_media' }]);
  assert.equal(r._meta['mw/payload'].run, 'run_0001');
  const bad = await s.call('send_graph_note', { project_id: PROJECT, path: 'inbox', note, forms: { character: [{ name: 'Julie' }] } });
  assert.equal(bad.isError, true);
  assert.equal(sa.state.notes.length, 1, 'nothing sent for a refused call');
});
