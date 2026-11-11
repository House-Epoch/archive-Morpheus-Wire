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
const tools = ['open_workspace', 'story_atom_projects', 'story_atom_pregraph_stage', 'story_atom_start', 'story_atom_pregraph_start', 'story_atom_run', 'story_atom_pregraph_promote', 'get_studio_skill', 'morpheus_start_assembly', 'morpheus_read_assembly'].map(name => ({ name }));

test('MCP serves the Story Atom skill and the exact tool list, not the Studio body; Studio skills stay readable', async () => {
  const doc = document(), urls = [];
  const policy = createHostInstructions({ url: 'https://studio.test/studio-api/agent-instructions', fetchImpl: async url => {
    urls.push(url);
    return Response.json(url.endsWith('/skills/story-first') ? { name: 'story-first', version: doc.version, source: 'studio/skills', result: { steps: 'Full specialist steps' } } : doc);
  } });
  const result = await policy.compose({ tools: [...tools, { name: 'private_press', _meta: { ui: { visibility: ['app'] } } }], skill: '---\nname: x\n---\n\n# Story Atom\n\nCanonical Story Atom steps.' });
  assert.ok(!result.text.includes(doc.content), 'the Studio chat body is not pasted into the outside-host contract');
  assert.ok(result.text.startsWith('Canonical Story Atom steps.'), 'the skill header is stripped');
  assert.doesNotMatch(result.text, /OVERRIDES|fill_fields|CONNECTOR FLOW|Studio operation map/);
  assert.equal(result.studio_policy.sha256, doc.sha256);
  assert.equal(result.studio_policy.status, 'current');
  assert.deepEqual(result.studio_skills, [{ name: 'story-first' }]);
  assert.equal(result.studio_tool_map.build_graph.status, 'available');
  assert.equal(result.studio_tool_map.graph_note.status, 'not_exposed');
  assert.equal(result.studio_tool_map.fill_fields, undefined, 'Studio-only operations are not in the map');
  assert.equal(result.studio_tool_map.skill.status, 'available');
  assert.equal(result.studio_tool_map.skill.limitation, undefined);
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
