// N45: every chip shows a non-empty plain label; a projects call that stores something reads as a save.
import test from 'node:test';
import assert from 'node:assert/strict';
import { chipLabel, GENERIC, LABELS, summaryLabel } from './chat-labels.ts';

test('summaryLabel names the tool actually called, not a fixed "Read your story"', () => {
  assert.equal(summaryLabel([{ name: 'projects', state: 'ok', args: '{"action":"rename"}' }]), 'Saved your project');
  assert.equal(summaryLabel([{ name: 'projects', state: 'ok' }]), 'Checked your projects');
  assert.equal(summaryLabel([{ name: 'graph_find', state: 'ok' }]), 'Read your story');
  assert.equal(summaryLabel([{ name: 'build_graph', state: 'ok' }, { name: 'projects', state: 'ok', args: '{"action":"list"}' }]), 'Ready to approve');
  assert.equal(summaryLabel([]), 'Read your story');
});

// The tool names of the Studio's chat tool list (studio/tools.mjs and studio/chat-tools). The studio test n45-accepted-forward keeps this list in step.
const TOOL_NAMES = ['projects', 'graph_find', 'graph_node', 'graph_window', 'graph_flags', 'workspace', 'media', 'wave', 'review', 'read_skill', 'generate_image', 'image_status', 'states', 'add_source', 'cover', 'fill_fields', 'graph_note', 'build_graph', 'build_graph_status', 'skill'];

test('N45 projects{action:"making"} reads as a save, while it runs and once it is done', () => {
  const args = JSON.stringify({ action: 'making', project_id: 'project_x', making: 'comic' });
  assert.equal(chipLabel({ name: 'projects', state: 'ok', args }), "Saved what we're making");
  assert.equal(chipLabel({ name: 'projects', state: 'running', args }), "Saving what we're making…");
  assert.equal(chipLabel({ name: 'projects', state: 'failed', args }), "Couldn't save what we're making");
});

test('N45 projects with a read action keeps the check label', () => {
  assert.equal(chipLabel({ name: 'projects', state: 'ok', args: '{"action":"list"}' }), 'Checked your projects');
  assert.equal(chipLabel({ name: 'projects', state: 'ok', args: undefined }), 'Checked your projects');
  assert.equal(chipLabel({ name: 'projects', state: 'ok', args: 'not json' }), 'Checked your projects');
});

test('N45 every tool in the list has a non-empty label in every state', () => {
  for (const name of TOOL_NAMES) {
    for (const state of ['running', 'ok', 'failed', 'skipped'] as const) {
      const label = chipLabel({ name, state });
      assert.ok(label.trim().length > 0, `${name} ${state} has no label`);
    }
  }
});

test('N45 a tool with no table entry gets the generic label, never an empty chip', () => {
  assert.equal(chipLabel({ name: 'some_new_tool', state: 'ok' }), GENERIC[1]);
  assert.equal(chipLabel({ name: 'some_new_tool', state: 'running' }), GENERIC[0] + '…');
  assert.equal(chipLabel({ name: '', state: 'ok' }), GENERIC[1]);
});

test('N41 a call that never ran reads "Not run"; a failed write keeps its own failure words', () => {
  assert.equal(chipLabel({ name: 'graph_note', state: 'skipped' }), 'Not run');
  assert.equal(chipLabel({ name: 'graph_note', state: 'failed' }), "Couldn't work on your note");
  assert.equal(chipLabel({ name: 'cover', state: 'failed' }), "Couldn't finish that");
});

test('N45 the label table keeps the words the Studio already shows', () => {
  assert.deepEqual(LABELS.graph_find, ['Looking through your story', 'Read your story']);
  assert.equal(chipLabel({ name: 'graph_find', state: 'ok' }), 'Read your story');
});
