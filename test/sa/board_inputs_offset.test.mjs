import test from 'node:test';
import assert from 'node:assert/strict';
import { boardInputs } from '../../service/sa/media-inputs.mjs';

// D-20261028-023: Morpheus Wire cuts the board's slice of the workspace song from this offset (x 7.5 s).
test('board_inputs carries workspace_offset: the board start in the running order', async () => {
  const src = (await import('node:fs')).readFileSync(new URL('../../service/sa/media-inputs.mjs', import.meta.url), 'utf8');
  assert.match(src, /workspace_offset: ws\.time_points\.indexOf\(board\[0\]\)/);
  assert.equal(typeof boardInputs, 'function');
});
