import test from 'node:test';
import assert from 'node:assert/strict';
import { callTool } from '../../service/sa/tools.mjs';
import { projectWithTimePoints } from '../helpers/project.mjs';

test('story_atom_projects cover writes the project cover into Story Atom and the project list reads it back', async () => {
  const { store, user, project_id } = await projectWithTimePoints(1);
  const ctx = { store };
  const byUrl = await callTool(ctx, user.id, 'story_atom_projects', { action: 'cover', project_id, cover: { url: 'https://example.com/cover.png', mime: 'image/png' } });
  assert.deepEqual(byUrl, { project_id, cover_media_id: 'https://example.com/cover.png', cover_url: 'https://example.com/cover.png', mime: 'image/png' });
  const id = 'media_' + 'a'.repeat(32);
  const byId = await callTool(ctx, user.id, 'story_atom_projects', { action: 'cover', project_id, cover: { media_id: id } });
  assert.equal(byId.cover_media_id, id);
  const list = await callTool(ctx, user.id, 'story_atom_projects', { action: 'list' });
  assert.equal(list.projects.find(p => p.project_id === project_id).cover_media_id, id);
});

test('the cover is owner-scoped and needs exactly one media_id or https url', async () => {
  const { store, user, project_id } = await projectWithTimePoints(1);
  const ctx = { store };
  await assert.rejects(callTool(ctx, 'user_other', 'story_atom_projects', { action: 'cover', project_id, cover: { url: 'https://example.com/c.png' } }), /NO_SUCH_PROJECT/);
  await assert.rejects(callTool(ctx, user.id, 'story_atom_projects', { action: 'cover', project_id }), /COVER_REQUIRED/);
  await assert.rejects(callTool(ctx, user.id, 'story_atom_projects', { action: 'cover', project_id, cover: { url: 'http://example.com/c.png' } }), /INVALID_COVER_URL/);
  await assert.rejects(callTool(ctx, user.id, 'story_atom_projects', { action: 'cover', project_id, cover: { url: 'https://x/c.png', media_id: 'media_1' } }), /COVER_REQUIRED/);
});
