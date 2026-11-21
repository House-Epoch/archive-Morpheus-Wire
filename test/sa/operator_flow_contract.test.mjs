// Instruction contract: the text a host receives (both initialize surfaces, the served skill, every tool description)
// carries the seven operator-flow headings in order and none of the retired phrases.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { startStoryAtom } from '../helpers/sa_server.mjs';
import { createHostInstructions } from '../../service/sdk/host-instructions.mjs';
import { SKILL, REINFORCEMENT, TOOLS } from '../../service/sa/tools.mjs';

const HEADINGS = ['STYLE REFERENCE', 'COVER', 'CAST IMAGES', 'STORYBOARDS', 'DIRECTOR BOARD', 'CLIPS', 'ASSEMBLY'];
const FORBIDDEN = [/own Higgsfield/i, /never disclose/i, /(six|6) (approved )?sketches/i, /lock(s)? the style sheet/i, /stays internal/i,
  /BOARD_INTERNAL/i, /five-minute link/i, /never a chat yes/i, /gpt-image-2([^.]|$)/i, /Seedream/i];

const assertFlow = (text, label) => {
  assert.ok(text.startsWith('You are connected') || text.startsWith('OPERATOR FLOW') || text.includes('OPERATOR FLOW (read first'), label + ': operator flow block');
  let at = -1;
  for (const h of HEADINGS) {
    const i = text.indexOf(h + ':', at + 1);
    assert.ok(i > at, `${label}: heading ${h} missing or out of order`);
    at = i;
  }
};
const REVIEW_TERMS = ['REVIEW ASSIST', 'without being asked', 'verbatim text', 'continuity', 'final_prompt', 'the person decides', 'never auto-keep'];
const assertReviewAssist = (text, label) => {
  for (const term of REVIEW_TERMS) assert.ok(text.toLowerCase().includes(term.toLowerCase()), `${label}: missing "${term}"`);
  assert.ok(text.indexOf('REVIEW ASSIST (automatic') > text.indexOf('7. ASSEMBLY'), `${label}: REVIEW ASSIST after 7. ASSEMBLY`);
  assert.ok(text.indexOf('REVIEW ASSIST (automatic') < text.indexOf('RULES', text.indexOf('REVIEW ASSIST (automatic')), `${label}: REVIEW ASSIST before RULES`);
};
const assertClean = (text, label) => { for (const re of FORBIDDEN) assert.doesNotMatch(text, re, `${label}: ${re}`); };

test('surface A: initialize instructions, served skill and reinforcement', async () => {
  const sa = await startStoryAtom();
  try {
    const init = await sa.mcp(null, 'initialize', { protocolVersion: '2025-06-18', clientInfo: { name: 'ChatGPT' } });
    assertFlow(init.instructions, 'surface A');
    assert.ok(init.instructions.indexOf('OPERATOR FLOW (read first') < init.instructions.indexOf('0. STORY'));
    // WP3: the connect payload is at most 1.5 KB; review assist and the rest are served on demand (story_atom_skill)
    assert.ok(Buffer.byteLength(init.instructions) <= 1536, `connect payload ${Buffer.byteLength(init.instructions)} bytes`);
    assert.match(init.instructions, /story_atom_skill/);
    assertClean(init.instructions, 'surface A initialize');
    const nik = await sa.signIn('Flow reader');
    const served = await sa.mcp(nik.token, 'tools/call', { name: 'story_atom_skill', arguments: {} });
    assertReviewAssist(served.content[0].text, 'served skill');
    // WP3: the per-result reminder (service/app.mjs:130) is gone: one text item, the tool's own
    assert.equal(served.content.length, 1);
    assert.ok(!served.content.some(c => c.text === REINFORCEMENT));
  } finally { await sa.close(); }
  assertFlow(SKILL(), 'skill');
  assertReviewAssist(SKILL(), 'skill');
  assertClean(SKILL(), 'skill');
  assertClean(REINFORCEMENT, 'reinforcement');
});

test('surface B: composed host text puts the one flow first, carries no Studio body or override preamble, and is clean', async () => {
  const body = ['Studio body.', 'You never approve.', 'Do not show frame sheets.'];
  const studio = { id: 'storyhouse.studio-agent-instructions', version: 'v1', source: 'studio', source_commit: 'c',
    prompts: { conversation: body[0], opening: body[1], final_reply: body[2] }, content: body.join('\n'),
    sha256: createHash('sha256').update(body.join('\n')).digest('hex'), tools: [], skill_catalog: [] };
  const tools = [...TOOLS, 'morpheus_generate_style_reference', 'morpheus_approve_storyboard', 'morpheus_review_results'].map(t => typeof t === 'string' ? { name: t } : t);
  const host = createHostInstructions({ url: 'https://studio.test/x', fetchImpl: async () => Response.json(studio) });
  const { text } = await host.compose({ skill: SKILL(), tools });
  assert.ok(text.startsWith('OPERATOR FLOW (read first'), 'flow is the first element');
  assertFlow(text, 'surface B');
  assertReviewAssist(text, 'surface B');
  assertClean(text, 'surface B');
  assert.doesNotMatch(text, /OVERRIDES|CONNECTOR FLOW|Order of the making|Recommended flow/);
  assert.ok(!text.includes(body[0]) && !text.includes(body[1]), 'the Studio chat body is not pasted in');
  // exactly one numbered production flow: each step number 0..7 opens a line once
  for (let n = 0; n <= 7; n++) assert.equal(text.match(new RegExp('^' + n + '\\. [A-Z ]+:', 'gm'))?.length, 1, 'step ' + n);
  // the trailer procedure uses the bounded read order, never a full graph dump
  const trailer = text.slice(text.indexOf('## TRAILER'), text.indexOf('## Forms'));
  assert.ok(trailer.length > 100);
  assert.doesNotMatch(trailer, /story_atom_graph\b/);
  assert.match(trailer, /story_atom_window/);
});

test('every tool description is free of retired phrases', () => {
  for (const t of TOOLS) assertClean(`${t.name} ${t.description || ''} ${JSON.stringify(t.inputSchema || {})}`, t.name);
});

test('story_atom_frame_review served description carries REVIEW ASSIST', async () => {
  assert.ok(TOOLS.find(x => x.name === 'story_atom_frame_review').description.includes('REVIEW ASSIST:'));
  const sa = await startStoryAtom();
  try {
    const list = await sa.mcp(null, 'tools/list', {});
    const served = list.tools.find(x => x.name === 'story_atom_frame_review');
    assert.ok(served.description.includes('REVIEW ASSIST:'), 'served tools/list description');
  } finally { await sa.close(); }
});

test('WP3: one recommended-flow wording; no instruction text says "exactly" or "in this order" about the flow', async () => {
  const { readFileSync } = await import('node:fs');
  const texts = {
    connect: readFileSync(new URL('../../skill/CONNECT.md', import.meta.url), 'utf8'),
    skill: SKILL(), agents: readFileSync(new URL('../../AGENTS.md', import.meta.url), 'utf8'),
    app: readFileSync(new URL('../../service/app.mjs', import.meta.url), 'utf8'),
    host: (await createHostInstructions().compose({ skill: SKILL(), tools: TOOLS.map(t => ({ name: t.name })) })).text,
  };
  for (const [label, t] of Object.entries(texts)) {
    assert.doesNotMatch(t, /in this order/i, label);
    assert.doesNotMatch(t, /(?:flow|order)[^.\n]{0,40}\bexactly\b|\bexactly\b[^.\n]{0,40}(?:flow|order)/i, label);
  }
  for (const label of ['skill', 'agents']) assert.match(texts[label], /OPERATOR FLOW \(read first; the recommended flow/, label);
});
