// morpheus-media reaches graph notes over Story Atom's internal HTTP API (service token + X-User-Id), same answers as MCP.
import test from 'node:test';
import assert from 'node:assert/strict';
import { startStoryAtom } from '../helpers/sa_server.mjs';
import { createProject } from '../../service/sa/projects.mjs';
import { timePointId } from '../../service/sa/ids.mjs';
import { submitForm } from '../../service/sa/forms.mjs';
import { settled } from '../../service/sa/runs.mjs';

const config = { provider: 'openai', openaiKey: 'fixture-only', callModel: async ({ callType }) => ({ input: 1, output: 1, text: JSON.stringify(callType === 'graph_note_postman'
  ? { deliveries: [], none: [{ item: 'x', why: 'fixture' }] } : {}) }) };

async function fixture() {
  const sa = await startStoryAtom({ deps: { pregraphConfig: config } });
  const nik = await sa.signIn('Nik');
  const p = await createProject(sa.store, { owner_id: nik.user, name: 'Julie' });
  await sa.store.insert('sa_time_points', { project_id: p.id, id: timePointId(1), order: 1, text: 'moment 1', source_span: {}, cast: [], props: [], dialogue: [], media: [] });
  await submitForm(sa.store, { project_id: p.id, kind: 'characters', entries: [{ name: 'Julie', time_points: [timePointId(1)] }] });
  return { sa, user: nik.user, project_id: p.id };
}

test('POST /internal/graph_note_write writes a direct note as the person', async () => {
  const { sa, user, project_id } = await fixture();
  try {
    const r = await sa.internal('/internal/graph_note_write', { project_id, note: { text: 'Julie wears red.', kind: 'note', about: ['character_julie'] },
      origin: { surface: 'morpheus_media', request_id: 'mm_9' } }, { user });
    assert.equal(r.status, 200, JSON.stringify(r.body));
    assert.equal(r.body.path, 'direct');
    assert.equal(r.body.changed, true);
    assert.equal(r.body.request_id, 'mm_9');
    assert.match((await sa.store.get('sa_nodes', { project_id, id: 'character_julie' })).fields.notes, /graph_note \(note, morpheus_media mm_9\): Julie wears red\./);
  } finally { await sa.close(); }
});

test('POST /internal/graph_note_inbox queues an item; the receipt lands on the run', async () => {
  const { sa, user, project_id } = await fixture();
  try {
    const r = await sa.internal('/internal/graph_note_inbox', { project_id, item: { text: 'Julie grew up by the sea.', kind: 'note' }, origin: { surface: 'morpheus_media' } }, { user });
    assert.equal(r.status, 200, JSON.stringify(r.body));
    assert.equal(r.body.path, 'inbox');
    assert.equal(r.body.status, 'queued');
    await settled(r.body.run);
    const run = await sa.store.get('sa_runs', { id: r.body.run });
    assert.equal(run.status, 'done', run.error);
    assert.equal(run.result.path, 'inbox');
  } finally { await sa.close(); }
});

test('internal graph notes keep the owner scope and the service token', async () => {
  const { sa, project_id } = await fixture();
  try {
    const body = { project_id, note: { text: 'x', kind: 'note' }, origin: { surface: 'morpheus_media' } };
    assert.equal((await sa.internal('/internal/graph_note_write', body, { user: 'user_other' })).status, 404);
    assert.equal((await sa.internal('/internal/graph_note_write', body, { user: 'user_nik', token: 'wrong' })).status, 401);
  } finally { await sa.close(); }
});
