// F2: the person picks a workspace aspect ratio in conversation. Time points with no frame show it; a frame's real size wins.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createWorkspace, setWorkspaceAspect, submitWorkspaceForm, buildWorkspaceForm, getWorkspace } from '../../service/sa/workspaces.mjs';
import { decorateGraphMedia, applyAspectRatio } from '../../service/sdk/graph-media.mjs';
import { projectWithTimePoints } from '../helpers/project.mjs';

const tp = n => `time_point_${String(n).padStart(4, '0')}`;

test('aspect_ratio: enum on the form, stored on create and change, cleared by empty, unknown values refused', async () => {
  const { store, project_id } = await projectWithTimePoints(2);
  assert.deepEqual(buildWorkspaceForm().fields.aspect_ratio.enum, ['16:9', '9:16', '1:1', '4:5', '2:3', '3:2', '21:9', '4:3', '3:4']);
  const tall = await createWorkspace(store, { project_id, name: 'Social', output: 'social', aspect_ratio: '9:16' });
  assert.equal(tall.aspect_ratio, '9:16');
  const plain = await createWorkspace(store, { project_id, name: 'Film', output: 'film' });
  assert.equal(plain.aspect_ratio ?? null, null);   // default: 16:9 in display
  assert.equal((await setWorkspaceAspect(store, { project_id, workspace_id: plain.id, aspect_ratio: '1:1' })).aspect_ratio, '1:1');
  assert.equal((await setWorkspaceAspect(store, { project_id, workspace_id: plain.id, aspect_ratio: '' })).aspect_ratio, null);
  await assert.rejects(createWorkspace(store, { project_id, name: 'Bad', output: 'film', aspect_ratio: '5:7' }), /INVALID_WORKSPACE/);
  await assert.rejects(setWorkspaceAspect(store, { project_id, workspace_id: plain.id, aspect_ratio: '16x9' }), /INVALID_WORKSPACE/);
  const r = await submitWorkspaceForm(store, { project_id, entries: [{ name: 'Wide', output: 'film', aspect_ratio: '21:9' }, { name: 'Bad', output: 'film', aspect_ratio: 'tall' }] });
  assert.equal(r.rejected.length, 1);
  assert.equal((await getWorkspace(store, project_id, r.written[0].workspace)).aspect_ratio, '21:9');
});

test('time points with no frame take the workspace shape; a frame keeps its real size; no workspace ratio changes nothing', () => {
  const graph = { nodes: [], timepoints: [{ id: tp(1), index: 0 }, { id: tp(2), index: 1 }], edges: [] };
  const nodes = [];
  const tps = [{ id: tp(1) }, { id: tp(2) }];
  const media = [{ media_id: 'media_' + 'a'.repeat(32), status: 'ready', variant: 'clean', mime_type: 'image/png', width: 1200, height: 675 }];
  const links = [{ media_id: media[0].media_id, node: tp(1), role: 'frame', slot: 'frame', variant: 'clean', time_point: tp(1) }];
  const previews = { [media[0].media_id]: 'https://cdn.invalid/frame.webp' };
  decorateGraphMedia(graph, { media, links, previews }, [], nodes, tps);
  assert.equal(graph.timepoints[0].thumbnail_ratio, 1200 / 675);
  assert.equal(graph.timepoints[1].thumbnail_ratio, null);

  applyAspectRatio(graph, { aspect_ratio: '9:16' });
  assert.equal(graph.timepoints[0].thumbnail_ratio, 1200 / 675, 'frame ratio wins over the workspace shape');
  assert.equal(graph.timepoints[1].thumbnail_ratio, 9 / 16, 'no frame yet: the workspace shape shows');

  const untouched = { nodes: [], timepoints: [{ id: tp(3), index: 0 }], edges: [] };
  applyAspectRatio(untouched, { aspect_ratio: null });
  assert.equal(untouched.timepoints[0].thumbnail_ratio, undefined);
  applyAspectRatio(untouched, undefined);
  assert.equal(untouched.timepoints[0].thumbnail_ratio, undefined);
  applyAspectRatio(untouched, { aspect_ratio: '21:9' });
  assert.equal(untouched.timepoints[0].thumbnail_ratio, 21 / 9, 'works without any media (bridge applies it even when media is unavailable)');
});
