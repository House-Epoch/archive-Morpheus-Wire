// B5 media intake: MW → SA POST /internal/media_intake with the form sent beside the media (tag, storage split, assignment).
import test from 'node:test';
import assert from 'node:assert/strict';
import { startStoryAtom } from '../helpers/sa_server.mjs';
import { createProject } from '../../service/sa/projects.mjs';
import { timePointId } from '../../service/sa/ids.mjs';
import { submitForm } from '../../service/sa/forms.mjs';

const media = n => 'media_' + String(n).padStart(32, '0');
const link = n => 'link_' + String(n).padStart(32, '0');

async function fixture() {
  const sa = await startStoryAtom();
  const nik = await sa.signIn('Nik');
  const p = await createProject(sa.store, { owner_id: nik.user, name: 'Julie' });
  for (let i = 1; i <= 2; i++) await sa.store.insert('sa_time_points', { project_id: p.id, id: timePointId(i), order: i, text: `moment ${i}`, source_span: {}, cast: [], props: [], dialogue: [], media: [] });
  await submitForm(sa.store, { project_id: p.id, kind: 'characters', entries: [{ name: 'Julie', time_points: [timePointId(1)] }, { name: 'Ren', time_points: [timePointId(1)] }] });
  return { sa, user: nik.user, project_id: p.id };
}
const linksOf = async (sa, project_id, id) => (await sa.store.get('sa_nodes', { project_id, id })).media;

test('media intake assigns by kind + name, keeps the tagged copy paired with its original and the tags with their nodes', async () => {
  const { sa, user, project_id } = await fixture();
  try {
    const r = await sa.internal('/internal/media_intake', { project_id, link_id: link(1), media_id: media(1), tagged_media_id: media(2), role: 'reference',
      assign: { kind: 'characters', name: 'Julie' }, tags: [{ label: 'Julie', kind: 'characters', name: 'Julie' }, { label: 'Ren', node: 'character_ren' }, 'rain'], request_id: 'mm_1' }, { user });
    assert.equal(r.status, 200, JSON.stringify(r.body));
    assert.equal(r.body.node, 'character_julie');
    assert.equal(r.body.intake, 1);
    assert.deepEqual(r.body.tags, [{ label: 'Julie', node: 'character_julie', kind: 'characters' }, { label: 'Ren', node: 'character_ren' }, { label: 'rain', node: null }]);
    const [l] = await linksOf(sa, project_id, 'character_julie');
    assert.equal(l.media_id, media(1));
    assert.equal(l.tagged_media_id, media(2));
    assert.equal(l.request_id, 'mm_1');
    assert.equal(l.tags.length, 3);
  } finally { await sa.close(); }
});

test('a new base replaces the original and its tagged copy together', async () => {
  const { sa, user, project_id } = await fixture();
  try {
    const form = (n, extra = {}) => ({ project_id, link_id: link(n), media_id: media(n), tagged_media_id: media(100 + n), role: 'reference', assign: { node: 'character_julie' }, ...extra });
    assert.equal((await sa.internal('/internal/media_intake', form(1), { user })).status, 200);
    assert.equal((await sa.internal('/internal/media_intake', form(2, { rebase: true }), { user })).status, 200);
    const links = await linksOf(sa, project_id, 'character_julie');
    const old = links.find(l => l.media_id === media(1)), now = links.find(l => l.media_id === media(2));
    assert.equal(old.superseded, true);
    assert.equal(old.tagged_media_id, media(101), 'the old tagged copy stays with its old original');
    assert.equal(now.tagged_media_id, media(102));
    assert.ok(!now.superseded);
  } finally { await sa.close(); }
});

test('media intake answers plain errors MW can act on', async () => {
  const { sa, user, project_id } = await fixture();
  try {
    const base = { project_id, media_id: media(1), role: 'reference' };
    assert.equal((await sa.internal('/internal/media_intake', { ...base, assign: { kind: 'characters', name: 'Nobody' } }, { user })).body.error, 'no_such_node');
    assert.equal((await sa.internal('/internal/media_intake', { ...base }, { user })).body.error, 'assign_required');
    assert.equal((await sa.internal('/internal/media_intake', { ...base, assign: { node: 'character_julie' }, tagged_media_id: 'nope' }, { user })).body.error, 'invalid_tagged_media_id');
  } finally { await sa.close(); }
});
