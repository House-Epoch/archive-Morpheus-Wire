import test from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import { TOOLS } from '../../service/sa/tools.mjs';

const root = new URL('../../skills/', import.meta.url);

test('every live sa-* skill has its own SKILL.md and runs behind a Story Atom tool', () => {
  const tools = { 'sa-graphnote': 'story_atom_graph_note_inbox', 'sa-addsource': 'story_atom_addsource_build', 'sa-enrich': 'story_atom_enrich_start' };
  for (const [skill, tool] of Object.entries(tools)) {
    assert.ok(existsSync(new URL(`${skill}/SKILL.md`, root)), `${skill}/SKILL.md`);
    assert.ok(TOOLS.some(t => t.name === tool), tool);
  }
  // the graph note skill's run code is live service code; addsource and enrich execute in service/sa
  assert.ok(existsSync(new URL('sa-graphnote/run/', root)), 'sa-graphnote/run/');
});

test('the stage skills are retired: their tools are gone and their SKILL.md says so', () => {
  const retired = { 'sa-timegraph': 'story_atom_timegraph_start', 'sa-graphbinding': 'story_atom_graphbinding_start' };
  for (const [skill, tool] of Object.entries(retired)) {
    assert.ok(!TOOLS.some(t => t.name === tool), `${tool} retired`);
    const md = readFileSync(new URL(`${skill}/SKILL.md`, root), 'utf8');
    assert.match(md, /retired/i, `${skill}/SKILL.md is a retired note`);
  }
});
