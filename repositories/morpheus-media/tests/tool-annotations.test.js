import { test } from 'node:test';
import assert from 'node:assert/strict';
import { stack } from './stack.js';
import { TOOLS } from '../src/core/tools/index.js';
import { nativeMediaCatalog } from '../src/core/native-media.js';

// Claude prompts for approval on every call of a tool that is not readOnlyHint:true, which blocks voice sessions.
// Every advertised tool must carry the four hints, and the read-only tools below must say so.
const READ_ONLY = ['service_status', 'get_profile', 'get_agent_policy', 'get_skill', 'get_workflow_contract', 'get_stage_doctrine', 'list_workflow_instructions',
  'read_workflow_instruction', 'list_media_providers', 'list_media', 'list_node_media', 'get_media_delivery', 'list_provider_tools',
  'get_provider_tool_schema', 'read_provider_job', 'get_execution_updates', 'read_wave', 'review_results', 'get_workspace_audio', 'plan_boards', 'read_assembly'];
const DESTRUCTIVE = ['cancel_provider_job', 'unlink_node_media'];
const OPEN_WORLD = ['execute_provider_job', 'prepare_provider_job', 'generate_style_reference', 'explore_image'];

const checkShape = (tools, label) => {
  assert.ok(tools.length > 0, label + ': no tools');
  for (const t of tools) {
    const a = t.annotations;
    assert.ok(a && typeof a === 'object', label + ': ' + t.name + ' has no annotations');
    for (const k of ['readOnlyHint', 'destructiveHint', 'idempotentHint', 'openWorldHint']) assert.equal(typeof a[k], 'boolean', label + ': ' + t.name + '.' + k);
    if (a.readOnlyHint) assert.equal(a.destructiveHint, false, label + ': read-only ' + t.name + ' cannot be destructive');
  }
  const by = new Map(tools.map(t => [t.name, t.annotations]));
  for (const n of READ_ONLY) if (by.has(n)) assert.equal(by.get(n).readOnlyHint, true, label + ': ' + n + ' must be readOnlyHint:true');
  for (const n of DESTRUCTIVE) if (by.has(n)) assert.equal(by.get(n).destructiveHint, true, label + ': ' + n + ' must be destructive');
  for (const n of OPEN_WORLD) if (by.has(n)) assert.equal(by.get(n).openWorldHint, true, label + ': ' + n + ' reaches a provider');
  return by;
};

test('every registered tool declares annotations and the read-only list is readOnlyHint:true (registry)', () => {
  const names = new Set(TOOLS.map(t => t.name));
  for (const n of READ_ONLY) assert.ok(names.has(n), 'read-only list names an unknown tool: ' + n);
  for (const n of [...DESTRUCTIVE, ...OPEN_WORLD]) assert.ok(names.has(n), 'list names an unknown tool: ' + n);
});

test('tools/list (in-process MCP handler) carries annotations on every tool', async () => {
  const s = await stack();
  try {
    for (const client of ['chatgpt', 'claude']) {
      const tools = (await s.rpc('tools/list', {}, { client })).body.result.tools;
      const by = checkShape(tools, 'tools/list ' + client);
      if (client === 'chatgpt') for (const n of READ_ONLY) assert.ok(by.has(n), n + ' missing from the full catalog');
    }
  } finally { await s.close(); }
});

test('the native media catalog Story Atom bridges keeps the annotations', () => {
  const scopes = [...new Set(TOOLS.flatMap(t => t.scopes))];
  const tools = nativeMediaCatalog(scopes).tools;
  checkShape(tools, 'native catalog');
  assert.equal(tools.find(t => t.name === 'read_provider_job').annotations.readOnlyHint, true);
});
