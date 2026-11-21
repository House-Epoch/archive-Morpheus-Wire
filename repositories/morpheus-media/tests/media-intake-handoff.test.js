import test from 'node:test';
import assert from 'node:assert/strict';
import sharp from 'sharp';
import { media, users, PROJECT } from './helpers.js';
import { mcpService, stack } from './stack.js';
import { fakeStoryAtom } from './fake-story-atom.js';

// The link handoff speaks Story Atom's media intake (story-atom PR #43, form v1): assign {node} and the tagged copy's id ride
// with the link, so Story Atom keeps the clean original and its tagged copy on one link. A Story Atom without the intake answers
// 404, and the same link goes to /internal/link_media as before. Graph notes say plainly when Story Atom has no route for them.
async function wired(t) {
  const sa = await fakeStoryAtom(); t.after(sa.close);
  const s = await stack({ service: { ...mcpService, ui: '<!doctype html><title>media</title>' }, env: { SA_INTERNAL_URL: sa.url, SERVICE_TOKEN: sa.token } }); t.after(s.close);
  const call = s.call; s.call = (name, args) => call(name, args, { client: 'chatgpt' });
  sa.state.tokens.set(s.token, { user_id: users[0] });
  let n = 0;
  const picture = async () => {
    const bytes = await sharp({ create: { width: 480, height: 320, channels: 3, background: '#468' } }).png().toBuffer();
    const m = await media(s.db, 'reserve_media_upload', { project_id: PROJECT, filename: 'pick.png', mime_type: 'image/png', size: bytes.length, idempotency_key: 'intake-pic-' + (++n) });
    await s.repo.store(m.object_path, bytes, 'image/png');
    await media(s.db, 'finalize_media_upload', { project_id: PROJECT, media_id: m.media_id, idempotency_key: 'intake-fin-' + n });
    return m.media_id;
  };
  return { sa, s, picture };
}
const link = (s, media_id, key) => s.call('link_node_media', { project_id: PROJECT, node: 'character_julie', media_id, role: 'reference', slot: 'cast_turnaround_front', idempotency_key: key });

test('with the intake deployed: the link goes as a form with assign and the tagged copy id, one record for the pair', async t => {
  const { sa, s, picture } = await wired(t);
  sa.state.intake = true;
  const media_id = await picture();
  const r = await link(s, media_id, 'intake-link-0001');
  assert.equal(r.isError, undefined, r.content?.[0]?.text);
  assert.equal(sa.state.intakes.length, 1);
  const form = sa.state.intakes[0];
  assert.deepEqual([form.project_id, form.media_id, form.node, form.role, form.assign], [PROJECT, media_id, 'character_julie', 'reference', { node: 'character_julie' }]);
  const tagged = (await media(s.db, 'media_capability', { project_id: PROJECT, media_id })).tagged;
  assert.ok(tagged?.media_id, 'the tagged copy was stored before the handoff');
  assert.equal(form.tagged_media_id, tagged.media_id);
  assert.equal(sa.state.links.length, 0, 'not sent twice');
});

test('without the intake (404): the same link goes to link_media as before, without the intake fields', async t => {
  const { sa, s, picture } = await wired(t);
  const media_id = await picture();
  const r = await link(s, media_id, 'intake-link-0002');
  assert.equal(r.isError, undefined, r.content?.[0]?.text);
  assert.equal(sa.state.links.length, 1);
  const sent = sa.state.links[0];
  assert.equal(sent.media_id, media_id);
  assert.ok(!('assign' in sent) && !('tagged_media_id' in sent));
});

test('graph notes: a Story Atom without the routes answers 404, said plainly; nothing is written', async t => {
  const { sa, s } = await wired(t);
  sa.state.graphNotes = false;
  const r = await s.call('send_graph_note', { project_id: PROJECT, path: 'direct', note: { text: 'Julie limps after the fall.', kind: 'note' } });
  assert.equal(r.structuredContent.code, 'graph_notes_not_available');
  assert.match(r.content[0].text, /^graph_notes_not_available: Story Atom answered not_found: it does not take graph notes from Morpheus Wire yet/);
  assert.equal(sa.state.notes.length, 0);
});
