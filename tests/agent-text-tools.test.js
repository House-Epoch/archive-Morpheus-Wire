import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { NATIVE_MEDIA_TOOLS } from '../src/core/native-media.js';
import { OPERATOR_FLOW } from '../src/core/operator-flow.js';
import { workflowContract } from '../src/core/tools/doctrine.js';
import { SKILL_NAMES } from '../src/core/orchestration-skills.js';
import { ROUTES } from '../src/core/execution/routes.js';

// Every tool an outside agent is told to call must exist in the catalog that agent is given: the native media catalog (bridged by
// Story Atom as morpheus_*), Story Atom's own tools, or the provider tools named inside provider arguments. The existing parity test only
// checks the other direction (catalog names resolve); this one fails when instruction text names a tool the catalog lacks.
const STORY_ATOM_TOOLS = new Set(['open_workspace', 'verify_workspace', 'list_projects', 'open_project', 'get_project_state', 'list_documents', 'get_studio_skill', 'get_connection_status', 'get_workflow_contract',
  ...['add_source', 'addsource_build', 'approval', 'approve', 'audit', 'change', 'enrich_start', 'find', 'flags', 'frame_review', 'graph', 'graph_note_inbox', 'graph_note_investigate',
    'graph_note_write', 'graph_readback', 'graph_save_recover', 'node', 'pregraph_promote', 'pregraph_recover', 'pregraph_retry', 'pregraph_stage', 'pregraph_staging_status',
    'pregraph_start', 'projects', 'rebase', 'run', 'skill', 'source', 'start', 'states', 'window', 'workspace'].map(n => 'story_atom_' + n)]);
const PROVIDER_TOOLS = new Set(['generate_image', 'generate_video', 'generate_audio', 'media_import_url', 'list_voices', 'jobs_wait']);
const VERBS = 'get|list|read|plan|set|link|unlink|run|prepare|execute|collect|cancel|recover|open|create|write|verify|reserve|finalize|select|refresh|query|save|update|compile|generate|estimate|request|raise|frame|rebase|assemble|start|compose|import|approve|review|submit|explore|send|export|render|custom|delete|retry|story_atom';
const TOOL_LIKE = new RegExp('\\b(?:' + VERBS + ')_[a-z0-9_]*[a-z0-9]\\b', 'g');
// Words that look like a call but are fields, routes or values, not tools.
const NOT_TOOLS = new Set([...Object.keys(ROUTES), ...SKILL_NAMES, 'request_wave_approval_summary', 'story_atom_ids', 'review_assist', 'set_id', 'start_seconds', 'start_at', 'read_order',
  'export_format', 'frame_index', 'frame_manifest', 'frame_count', 'run_id', 'list_items', 'plan_id',
  'retry_delivery', 'story_atom_unavailable', 'review_finding', 'start_sec', 'render_video']);  // an approval action, an error code, a flag kind, fields
const FIELD = /_(credits|id|ids|key|version|field|hash|seconds|at|url|path|state|status|count|index|name|line|text|order|action)$/;

const agentTexts = () => {
  const walk = dir => readdirSync(dir, { withFileTypes: true }).flatMap(e => e.isDirectory() ? walk(dir + e.name + '/') : [dir + e.name]);
  const root = new URL('../', import.meta.url);
  const skills = walk(fileURLToPath(new URL('skills/', root)).replace(/\\/g, '/')).filter(f => f.endsWith('SKILL.md'));
  return [
    ['operator flow', OPERATOR_FLOW],
    ['workflow contract', JSON.stringify(workflowContract({}))],
    ['AGENTS.md', readFileSync(new URL('AGENTS.md', root), 'utf8')],
    ...skills.map(f => [f.replace(/^.*skills\//, 'skills/'), readFileSync(f, 'utf8')]),
  ];
};

// The outside connector (Story Atom) no longer offers these native tools; outside agents get Story Atom's get_workflow_contract instead.
const CONNECTOR_DROPPED = new Set(['get_agent_policy', 'get_stage_doctrine', 'list_workflow_instructions', 'read_workflow_instruction']);
test('every tool named in agent-facing text exists in the catalog an outside agent is given', () => {
  const catalog = new Set(NATIVE_MEDIA_TOOLS.filter(n => !CONNECTOR_DROPPED.has(n)));
  const missing = [];
  for (const [label, text] of agentTexts()) {
    for (const name of new Set(text.match(TOOL_LIKE) ?? [])) {
      if (NOT_TOOLS.has(name) || FIELD.test(name)) continue;
      if (catalog.has(name) || STORY_ATOM_TOOLS.has(name) || PROVIDER_TOOLS.has(name)) continue;
      missing.push(label + ': ' + name);
    }
  }
  assert.deepEqual(missing, [], 'agent-facing text names tools the catalog lacks');
});

test('the check itself catches a retired tool name', () => {
  const catalog = new Set(NATIVE_MEDIA_TOOLS);
  assert.ok(!catalog.has('assemble_workspace') && catalog.has('start_assembly') && catalog.has('read_assembly'));
  assert.deepEqual('7. ASSEMBLY: assemble_workspace for the kept clips.'.match(TOOL_LIKE), ['assemble_workspace']);
});

test('agent-facing text carries no retired grid, price or approval-press wording', () => {
  const RETIRED = [/storyboards wave/i, /4-cell/i, /4\/4/, /assemble_workspace/, /one price/i, /route-table estimate/i, /Nothing paid runs/i, /never approves/i];
  const hits = [];
  for (const [label, text] of agentTexts()) for (const re of RETIRED) if (re.test(text)) hits.push(label + ' -> ' + re);
  assert.deepEqual(hits, []);
});
