import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { projectWithTimePoints } from '../helpers/project.mjs';
import { submitForm, buildForm } from '../../service/sa/forms.mjs';
import { applyForms, STAGE_FORMS } from '../../service/sa/pass.mjs';
import { INSTR_B } from '../../service/schema_mode.mjs';

const at = ['time_point_0001', 'time_point_0002'];
const cleanup = readFileSync(new URL('../../skill/prompts/cleanup.md', import.meta.url), 'utf8');

test('cleanup prompt: same identity points at one canonical full-name node, keeps every node', () => {
  for (const text of [cleanup, INSTR_B]) {
    assert.match(text, /canonical identity node/);
    assert.match(text, /born_from parent/);
    assert.doesNotMatch(text, /identity_of/);
    assert.match(text, /Keep EVERY node/);
    assert.match(text, /character_<full_name>/);
    assert.doesNotMatch(text, /MERGE characters/);
    assert.doesNotMatch(text, /into: the id with the fullest name/);
  }
  assert.equal((cleanup.match(/born_from/g) || []).length >= 2, true, 'born_from named');
});

test('characters identity_of (legacy) and born_from descriptions name the canonical identity', () => {
  assert.match(buildForm('characters').fields.born_from.description, /canonical full-name character node/);
  const d = buildForm('characters').fields.identity_of.description;
  assert.match(d, /canonical identity \(full-name node\)/);
  assert.doesNotMatch(d, /age variant/);
});

test('cleanup stage may create and update characters', () => {
  assert.ok(STAGE_FORMS.cleanup.includes('characters'));
});

test('cleanup submit creating Marvin Crane and pointing three references at it is accepted; nothing retired', async () => {
  const { store, project_id } = await projectWithTimePoints(2);
  await submitForm(store, { project_id, kind: 'characters', entries: ['Marvin', 'Teenage Marvin', 'Marvelous Marvin Crane'].map(name => ({ name, time_points: at })) });
  const before = await store.list('sa_nodes', { project_id });
  const ids = ['character_marvin', 'character_teenage_marvin', 'character_marvelous_marvin_crane'];
  for (const id of ids) assert.ok(before.some(n => n.id === id), id);
  // canonical node created first, then each reference updated (node + expected_version)
  let r = await applyForms(store, { project_id, stage: 'cleanup', forms: { characters: [{ name: 'Marvin Crane', time_points: at }] } });
  assert.equal(r.results.characters.rejected?.length || 0, 0, JSON.stringify(r.results.characters));
  assert.ok(await store.get('sa_nodes', { project_id, id: 'character_marvin_crane' }));
  r = await applyForms(store, { project_id, stage: 'cleanup', forms: { characters: ids.map(node => ({ node, expected_version: 1, born_from: ['character_marvin_crane'] })) } });
  assert.equal(r.results.characters.rejected?.length || 0, 0, JSON.stringify(r.results.characters));
  assert.equal(r.results.characters.written.length, 3);
  const after = await store.list('sa_nodes', { project_id });
  const edges = await store.list('sa_edges', { project_id });
  for (const id of ids) {
    const n = after.find(x => x.id === id);
    assert.ok(n, `${id} kept`);
    assert.ok(!n.fields?._retired, `${id} not retired`);
    assert.ok(edges.some(e => e.child_id === id && e.parent_id === 'character_marvin_crane' && e.status === 'resolved'), `${id} born_from canonical`);
  }
  assert.equal(after.length, before.length + 1);
  assert.equal(after.filter(n => n.fields?._retired).length, 0);
});

test('char->char born_from: cycle and self-parent still refused, nothing retired', async () => {
  const { store, project_id } = await projectWithTimePoints(2);
  await submitForm(store, { project_id, kind: 'characters', entries: ['Marvin Crane', 'Teenage Marvin'].map(name => ({ name, time_points: at })) });
  let r = await applyForms(store, { project_id, stage: 'cleanup', forms: { characters: [{ node: 'character_teenage_marvin', expected_version: 1, born_from: ['character_marvin_crane'] }] } });
  assert.equal(r.results.characters.rejected?.length || 0, 0, JSON.stringify(r.results.characters));
  r = await applyForms(store, { project_id, stage: 'cleanup', forms: { characters: [{ node: 'character_marvin_crane', expected_version: 1, born_from: ['character_teenage_marvin'] }] } });
  assert.equal(r.results.characters.rejected?.length, 1, 'cycle refused');
  assert.match(JSON.stringify(r.results.characters.rejected), /cycle/);
  r = await applyForms(store, { project_id, stage: 'cleanup', forms: { characters: [{ node: 'character_marvin_crane', expected_version: 1, born_from: ['character_marvin_crane'] }] } });
  assert.equal(r.results.characters.rejected?.length, 1, 'self-parent refused');
  assert.equal((await store.list('sa_nodes', { project_id })).filter(n => n.fields?._retired).length, 0);
});
