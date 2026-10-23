import test from 'node:test';
import assert from 'node:assert/strict';
import { render } from '../src/core/surfaces.js';

const tool = { name: 'import_audio', render: 'json' };
const result = { summary: 'Stored.', data: { project_id: 'project_x', media_id: 'media_1', duration_sec: 162.32, next_action: { tool: 'set_master_audio' } } };
const profile = { surface: 'compact_receipt' };

test('local app: the CLI receipt carries the tool data (digest), so the agent can act on it', () => {
  const out = JSON.parse(render({ tool, result, profile, config: { local: { user: 'user_local' } } }).content[0].text);
  assert.equal(out.kind, 'morpheus.llm_digest/v2');
  assert.equal(out.data.duration_sec, 162.32);
  assert.equal(out.project.id, 'project_x');
});
test('cloud: compact receipt unchanged (ids only)', () => {
  const out = JSON.parse(render({ tool, result, profile, config: {} }).content[0].text);
  assert.equal(out.ok, true);
  assert.equal(out.media_id, 'media_1');
  assert.equal(out.duration_sec, undefined);
});
