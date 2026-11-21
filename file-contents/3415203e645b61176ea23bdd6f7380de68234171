import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { createHostInstructions } from '../../service/sdk/host-instructions.mjs';

const document = (version = 'chat-8') => {
  const prompts = { conversation: 'Full Studio conversation rules.', opening: 'Full opening rules.', final_reply: 'Full final reply rules.' };
  const content = Object.values(prompts).join('\n');
  return { id: 'storyhouse.studio-agent-instructions', version, source: 'studio/chat-instructions.mjs', source_commit: 'studio-commit',
    prompts, content, sha256: createHash('sha256').update(content).digest('hex'), tools: [{ function: { name: 'fill_fields' } }, { function: { name: 'skill' } }], skill_catalog: [{ name: 'story-first' }] };
};
const tools = ['open_workspace', 'story_atom_projects', 'story_atom_start', 'story_atom_pregraph_start', 'story_atom_run', 'get_studio_skill', 'morpheus_start_assembly', 'morpheus_read_assembly'].map(name => ({ name }));

test('MCP carries the complete Studio body, current tool bindings and exact read-only skill response', async () => {
  const doc = document(), urls = [];
  const policy = createHostInstructions({ url: 'https://studio.test/studio-api/agent-instructions', fetchImpl: async url => {
    urls.push(url);
    return Response.json(url.endsWith('/skills/story-first') ? { name: 'story-first', version: doc.version, source: 'studio/skills', result: { steps: 'Full specialist steps' } } : doc);
  } });
  const result = await policy.compose({ tools: [...tools, { name: 'story_atom_frame_review', inputSchema: { properties: { time_points: { maxItems: 4 } } } }, { name: 'private_press', _meta: { ui: { visibility: ['app'] } } }], skill: 'Canonical Story Atom steps. Use 25-word slices.' });
  assert.ok(result.text.includes(doc.content));
  assert.ok(result.text.includes('Canonical Story Atom steps.'));
  assert.match(result.text, /current frame-review schema accepts at most 4 time points/);
  assert.doesNotMatch(result.text, /25-word/);
  assert.equal(result.studio_policy.sha256, doc.sha256);
  assert.equal(result.studio_policy.status, 'current');
  assert.equal(result.studio_tool_map.build_graph.status, 'available');
  assert.equal(result.studio_tool_map.graph_note.status, 'not_fully_exposed');
  assert.equal(result.studio_tool_map.fill_fields.status, 'not_exposed');
  assert.equal(result.studio_tool_map.skill.status, 'available');
  assert.equal(result.studio_tool_map.skill.limitation, undefined);
  assert.equal(result.studio_tool_map.media.status, 'not_fully_exposed');
  assert.match(result.text, /CONNECTOR FLOW/);
  assert.match(result.text, /native routes are the default/);
  assert.equal(result.media_tool_name_map.start_assembly, 'morpheus_start_assembly');
  assert.ok(!result.available_tools.includes('private_press'));
  const skill = await policy.readSkill('story-first');
  assert.match(skill.content, /Full specialist steps/);
  await assert.rejects(policy.readSkill('../execute'), /STUDIO_SKILL_UNAVAILABLE/);
  assert.equal(urls.filter(url => url.includes('/skills/')).length, 1);
});

test('unavailable or invalid sources never claim current Studio parity; refresh changes the version', async () => {
  let clock = 0, mode = 'good', doc = document();
  const policy = createHostInstructions({ url: 'https://studio.test/studio-api/agent-instructions', now: () => clock, ttl: 10,
    fetchImpl: async () => mode === 'down' ? Response.json({}, { status: 503 }) : Response.json(doc) });
  assert.equal((await policy.compose()).studio_policy.status, 'current');
  clock = 11; mode = 'down';
  assert.equal((await policy.compose()).studio_policy.status, 'stale');
  clock = 22; mode = 'good'; doc = document('chat-9');
  assert.equal((await policy.compose()).studio_policy.version, 'chat-9');
  const invalid = createHostInstructions({ url: 'https://studio.test/instructions', fetchImpl: async () => Response.json({ ...doc, sha256: 'wrong' }) });
  assert.equal((await invalid.compose()).studio_policy.status, 'unavailable');
  assert.equal((await createHostInstructions().compose()).studio_policy.status, 'not_configured');
});
