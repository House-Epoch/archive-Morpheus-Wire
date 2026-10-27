import test from 'node:test';
import assert from 'node:assert/strict';
import { callTool } from '../../service/sa/tools.mjs';
import { projectWithTimePoints } from '../helpers/project.mjs';

const media = c => 'media_' + c.repeat(32);
async function withLinkedPicture() {
  const { store, user, project_id } = await projectWithTimePoints(1);
  await callTool({ store }, user.id, 'story_atom_change', { project_id, forms: { characters: [{ name: 'Ren', time_points: ['time_point_0001'] }] } });
  const ren = await store.get('sa_nodes', { project_id, id: 'character_ren' });
  await store.update('sa_nodes', { project_id, id: 'character_ren' }, { media: [...(ren.media || []), { media_id: media('a'), role: 'reference', node: 'character_ren' }] });
  return { store, user, project_id };
}

test('story_atom_projects cover writes a picture linked to the project as its cover; list reads it back', async () => {
  const { store, user, project_id } = await withLinkedPicture();
  const ctx = { store };
  assert.deepEqual(await callTool(ctx, user.id, 'story_atom_projects', { action: 'cover', project_id, cover: { media_id: media('a') } }), { project_id, cover_media_id: media('a') });
  const list = await callTool(ctx, user.id, 'story_atom_projects', { action: 'list' });
  assert.equal(list.projects.find(p => p.project_id === project_id).cover_media_id, media('a'));
});

test('the cover only takes a picture already linked to that owner\'s project', async () => {
  const { store, user, project_id } = await withLinkedPicture();
  const other = await projectWithTimePoints(1, store);   // another person's project in the same store
  const ctx = { store };
  await assert.rejects(callTool(ctx, other.user.id, 'story_atom_projects', { action: 'cover', project_id, cover: { media_id: media('a') } }), /NO_SUCH_PROJECT/);
  await assert.rejects(callTool(ctx, other.user.id, 'story_atom_projects', { action: 'cover', project_id: other.project_id, cover: { media_id: media('a') } }), /COVER_NOT_IN_PROJECT/);
  await assert.rejects(callTool(ctx, user.id, 'story_atom_projects', { action: 'cover', project_id, cover: { media_id: media('b') } }), /COVER_NOT_IN_PROJECT/);
  await assert.rejects(callTool(ctx, user.id, 'story_atom_projects', { action: 'cover', project_id, cover: { url: 'https://example.com/c.png' } }), /COVER_URL_NOT_ACCEPTED/);
  await assert.rejects(callTool(ctx, user.id, 'story_atom_projects', { action: 'cover', project_id }), /COVER_REQUIRED/);
  assert.equal((await store.get('sa_projects', { id: project_id })).cover_media_id, null, 'nothing was written');
});
