import test from 'node:test';
import assert from 'node:assert/strict';
import { TOOLS, composeBoardArgs, editImageArgs, workspaceArgs } from './tools.mjs';

test('compose_board: names the board by its first moment, the active workspace first moment when none is given', () => {
  const list = { workspaces: [{ id: 'w1', time_points: ['t1', 't2'] }, { id: 'w2', time_points: ['t9'] }] };
  assert.deepEqual(composeBoardArgs({ project_id: 'p', workspace_id: 'w2' }, list), { project_id: 'p', workspace_id: 'w2', node: 't9' });
  assert.deepEqual(composeBoardArgs({ project_id: 'p', workspace_id: 'w1', node: 't2' }, list), { project_id: 'p', workspace_id: 'w1', node: 't2' });
});

test('moments sent with select are saved as the running order, not dropped', () => {
  const t = ['time_point_0020', 'time_point_0021'];
  assert.equal(workspaceArgs({ action: 'select', workspace_id: 'w', time_points: t }).action, 'reorder');
  assert.equal(workspaceArgs({ action: 'select', workspace_id: 'w' }).action, 'select');
  assert.equal(workspaceArgs({ action: 'reorder', time_points: t }).action, 'reorder');
});

test('edit_image: says what to change, on the workspace, with its shape; the tool carries the action', () => {
  const a = { action: 'edit_image', time_point: 'time_point_0025', change: 'Frank polishes the jukebox.' };
  assert.deepEqual(editImageArgs(a, { project_id: 'p', workspace_id: 'w', aspect_ratio: '16:9', idempotency_key: 'k' }),
    { project_id: 'p', workspace_id: 'w', time_point: 'time_point_0025', change: 'Frank polishes the jukebox.', aspect_ratio: '16:9', idempotency_key: 'k' });
  assert.throws(() => editImageArgs({ action: 'edit_image', time_point: 'time_point_0025' }, { project_id: 'p', workspace_id: 'w' }), /change_required/);
  const media = TOOLS.find(t => t.name === 'media');
  assert.ok(media.params.properties.action.enum.includes('edit_image'));
  assert.ok(media.params.properties.change);
});
