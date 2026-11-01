import { test } from 'node:test';
import assert from 'node:assert/strict';
import { stack } from './stack.js';
import { TOOLS, descriptor, toolByName } from '../src/core/tools/index.js';
import { skillByName } from '../src/core/orchestration-skills.js';
import { OPERATOR_FLOW } from '../src/core/operator-flow.js';

// The exact text a host receives: initialize instructions, the main served skill (get_skill), the agent policy (get_agent_policy)
// and every tool description (with its input-schema descriptions). Same contract as the other repos (OPERATOR_FLOW.md).
const HEADINGS = ['STYLE REFERENCE', 'COVER', 'CAST IMAGES', 'STORYBOARDS', 'DIRECTOR BOARD', 'CLIPS', 'ASSEMBLY'];
const FORBIDDEN = [/own Higgsfield/i, /never disclose/i, /(six|6) (approved )?sketches/i, /lock(s)? the style sheet/i, /stays internal/i, /BOARD_INTERNAL/i,
  /five-minute link/i, /never a chat yes/i, /gpt-image-2([^.]|$)/i, /Seedream/i];

const inOrder = (text, label) => {
  let from = -1;
  for (const h of HEADINGS) {
    const at = text.indexOf(h, from + 1);
    assert.ok(at > from, label + ': heading "' + h + '" missing or out of order');
    from = at;
  }
};
const profiles = [{ surface: 'chat_exposed', host: 'claude', orchestrate: 'chat' }, { surface: 'inline_app', host: 'chatgpt', orchestrate: 'chat' }, { surface: 'chat_exposed', host: 'studio', orchestrate: 'chat' }];
const allDescriptions = () => {
  const seen = new Set();
  const collect = v => { if (v && typeof v === 'object') for (const [k, x] of Object.entries(v)) { if (k === 'description' && typeof x === 'string') seen.add(x); else collect(x); } };
  for (const t of TOOLS) for (const profile of profiles) {
    let d; try { d = descriptor({ ...t }, { reasoning: 'full', ...profile }); } catch { continue; }
    seen.add(d.name + ': ' + d.description);
    collect(d.inputSchema);
  }
  return [...seen];
};

async function served() {
  const s = await stack();
  try {
    const init = async (name, client) => (await s.rpc('initialize', { protocolVersion: '2025-06-18', capabilities: {}, clientInfo: { name, version: '1' } }, { client })).body.result.instructions;
    const instructions = { claude: await init('claude', 'claude'), chatgpt: await init('openai-mcp', 'chatgpt'), gemini: await init('gemini-cli', 'gemini') };
    // The served text is what the tool's run() returns, paged by characters; read every page.
    const page = async (tool, args) => { let out = '', offset = 0; for (;;) { const d = (await toolByName(tool).run({}, { offset, ...args })).data; out += d.content; if (d.next_offset == null) return out; offset = d.next_offset; } };
    const policy = await page('get_agent_policy', { length: 20000 });
    const skills = {};
    for (const name of ['morpheus_workflow_orchestrator', 'morpheus_media_style', 'morpheus_generate_references', 'morpheus_director_boards', 'morpheus_video', 'morpheus_audio_and_assembly', 'morpheus_provider_execution',
      'morpheus_base_references', 'morpheus_state_references', 'morpheus_reference_identity_tagging', 'morpheus_visual_review_and_refinement', 'morpheus_output_routing']) skills[name] = await page('get_skill', { name, length: 20000 });
    return { instructions, policy, skills };
  } finally { await s.close(); }
}

test('the operator flow headings come first and in order: initialize text and the orchestrator skill', async () => {
  const { instructions, skills, policy } = await served();
  for (const client of ['claude', 'chatgpt']) {
    assert.ok(instructions[client].startsWith('OPERATOR FLOW'), client + ' initialize starts with the operator flow');
    inOrder(instructions[client], client + ' initialize');
  }
  assert.ok(skills.morpheus_workflow_orchestrator.startsWith('OPERATOR FLOW') || skills.morpheus_workflow_orchestrator.replace(/^#.*\n+/, '').startsWith('OPERATOR FLOW'), 'the orchestrator skill opens with the operator flow');
  inOrder(skills.morpheus_workflow_orchestrator, 'orchestrator skill');
  inOrder(policy, 'agent policy');
  assert.ok(instructions.claude.includes(OPERATOR_FLOW) && skills.morpheus_workflow_orchestrator.includes(OPERATOR_FLOW), 'one canonical block, identical');
});

test('no served host-facing text carries a forbidden phrase', async () => {
  const { instructions, policy, skills } = await served();
  const texts = [...Object.entries(instructions).map(([k, v]) => ['initialize ' + k, v]), ['agent policy', policy], ...Object.entries(skills).map(([k, v]) => ['skill ' + k, v]),
    ...allDescriptions().map((v, i) => ['tool description #' + i + ' ' + v.slice(0, 40), v])];
  assert.ok(texts.length > 60, 'collected the served text');
  const hits = [];
  for (const [label, text] of texts) for (const re of FORBIDDEN) { const m = text.match(re); if (m) hits.push(label + ' -> ' + re + ' matched "' + m[0] + '" near: ' + text.slice(Math.max(0, m.index - 50), m.index + 60).replace(/\n/g, ' ')); }
  assert.deepEqual(hits, []);
});

test('the orchestrator skill file and the workflow contract carry the same flow', () => {
  assert.ok(skillByName('morpheus_workflow_orchestrator').text.includes(OPERATOR_FLOW));
});

test('REVIEW ASSIST sits after ASSEMBLY in every served operator flow, with its required phrases', async () => {
  const { instructions, skills, policy } = await served();
  const surfaces = [['claude initialize', instructions.claude], ['chatgpt initialize', instructions.chatgpt], ['orchestrator skill', skills.morpheus_workflow_orchestrator], ['agent policy', policy]];
  for (const [label, text] of surfaces) {
    for (const phrase of ['REVIEW ASSIST', 'without being asked', 'verbatim text', 'continuity', 'final_prompt', 'the person decides', 'never auto-keep']) assert.ok(text.toLowerCase().includes(phrase.toLowerCase()), label + ' contains "' + phrase + '"');
    assert.ok(text.indexOf('REVIEW ASSIST (automatic') > text.indexOf('7. ASSEMBLY'), label + ': REVIEW ASSIST comes after 7. ASSEMBLY');
    assert.ok(text.indexOf('REVIEW ASSIST (automatic') < text.search(/RULES\r?\n- Provider/), label + ': REVIEW ASSIST comes before RULES');
  }
  assert.ok(skills.morpheus_visual_review_and_refinement.includes('Review assist') && skills.morpheus_visual_review_and_refinement.toLowerCase().includes('never auto-keep'), 'the review skill carries the review assist');
});

test('the review tool descriptions, as served, carry a REVIEW ASSIST sentence', () => {
  for (const name of ['review_results', 'submit_review', 'approve_storyboard']) {
    const d = descriptor({ ...toolByName(name) }, { reasoning: 'full', surface: 'chat_exposed', host: 'claude', orchestrate: 'chat' });
    assert.ok(d.description.includes('REVIEW ASSIST:'), name + ' description contains "REVIEW ASSIST:"');
  }
});
