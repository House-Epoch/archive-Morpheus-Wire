import test from 'node:test';
import assert from 'node:assert/strict';
import { composeBoardArgs } from './tools.mjs';

test('compose_board: names the board by its first moment, the active workspace first moment when none is given', () => {
  const list = { workspaces: [{ id: 'w1', time_points: ['t1', 't2'] }, { id: 'w2', time_points: ['t9'] }] };
  assert.deepEqual(composeBoardArgs({ project_id: 'p', workspace_id: 'w2' }, list), { project_id: 'p', workspace_id: 'w2', node: 't9' });
  assert.deepEqual(composeBoardArgs({ project_id: 'p', workspace_id: 'w1', node: 't2' }, list), { project_id: 'p', workspace_id: 'w1', node: 't2' });
});
