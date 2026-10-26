import test from 'node:test';
import assert from 'node:assert/strict';
import {
  auditWorkspaceAndGraphGaps,
  buildHubAndSpokePrompt,
  extractWorkspacePillars,
  parseRuntimeSeconds,
  routeTurnWorkspace,
  timeMathForRuntime,
} from './socratic-workspace-chat.mjs';
import { createConversationService } from './conversation-runtime.mjs';

test('timeMathForRuntime and parseRuntimeSeconds enforce 1 beat = 25 words = 5 seconds = 1 time point', () => {
  assert.equal(parseRuntimeSeconds('2:30'), 150);
  assert.equal(parseRuntimeSeconds('90 seconds'), 90);
  assert.equal(parseRuntimeSeconds('3 minutes'), 180);
  const math = timeMathForRuntime(150);
  assert.deepEqual(math, {
    runtime_seconds: 150,
    target_time_points: 30,
    target_beats: 30,
    target_words: 750,
  });
  assert.equal(timeMathForRuntime(null), null);
});

test('extractWorkspacePillars identifies output, aspect_ratio, scope, and media_style from natural language', () => {
  const trailer = extractWorkspacePillars('Let us cut a 60 second vertical 9:16 anime trailer for scenes 1 to 5.');
  assert.equal(trailer.tentative, false);
  assert.equal(trailer.pillars.output, 'trailer');
  assert.equal(trailer.pillars.aspect_ratio, '9:16');
  assert.equal(trailer.pillars.runtime_seconds, 60);
  assert.equal(trailer.pillars.media_style, 'anime');
  assert.equal(trailer.pillars.scope_label, 'Scenes 1–5');

  const comic = extractWorkspacePillars('Now turn this into a comic book in 2:3.');
  assert.equal(comic.pillars.output, 'comic');
  assert.equal(comic.pillars.aspect_ratio, '2:3');

  const hypothetical = extractWorkspacePillars('What if we made a comic book?');
  assert.equal(hypothetical.tentative, true);
});

test('auditWorkspaceAndGraphGaps computes Horizon 1 (workspace pillars) and Horizon 2 (graph + media readiness) gaps', () => {
  const unconfigured = auditWorkspaceAndGraphGaps({
    conversation: { id: 'conversation_' + 'a'.repeat(32), workspace_id: null },
    nodes: [],
  });
  assert.equal(unconfigured.spoke, 'WORKSPACE_INTAKE');
  assert.deepEqual(unconfigured.horizon1.missing, ['output', 'aspect_ratio']);
  assert.match(unconfigured.question, /film, trailer, music video, social cut, or comic book/i);

  const missingLooks = auditWorkspaceAndGraphGaps({
    conversation: {
      id: 'conversation_' + 'a'.repeat(32),
      workspace_id: 'ws_1',
      title: 'Music video · 9:16 · Anime',
      output: 'music_video',
      aspect_ratio: '9:16',
      runtime_seconds: 150,
      media_style: 'anime',
    },
    nodes: [
      { kind: 'characters', id: 'char_julie', name: 'Julie', appearance: '', time_points: ['tp_1', 'tp_2', 'tp_3'] },
      { kind: 'locations', id: 'loc_stage', name: 'Neon Stage', description: 'Cyberpunk rooftop stage', time_points: ['tp_1'] },
    ],
  });
  assert.equal(missingLooks.spoke, 'CHARACTER_LOOKS');
  assert.equal(missingLooks.horizon1.name, 'Julie');
  assert.equal(missingLooks.horizon2.reuseCount, 3);
  assert.match(missingLooks.question, /Julie/);
});

test('buildHubAndSpokePrompt mounts 00_HUB.md + active phase spoke within token caps', () => {
  const prompt = buildHubAndSpokePrompt('LOCATIONS_PROPS');
  assert.match(prompt, /ROLE & CORE MISSION/);
  assert.match(prompt, /SPOKE: LOCATION HIERARCHY & PROPS/);
  assert.ok(prompt.length < 4500, `Prompt length ${prompt.length} stays well under cap`);
});

test('routeTurnWorkspace binds unbound conversation in place and defers to a new conversation on 4-pillar change', async () => {
  const A = 'conversation_' + 'a'.repeat(32);
  const B = 'conversation_' + 'b'.repeat(32);
  const rows = new Map();
  let counter = 0;
  const store = {
    getConversation: async (u, p, id) => rows.get(`${u}:${p}:${id}`),
    listConversations: async (u, p) => [...rows.entries()].filter(([k]) => k.startsWith(`${u}:${p}:`)).map(([, v]) => v),
    createConversation: async (u, p, opts = {}) => {
      const id = ++counter === 1 ? A : B;
      const row = { id, title: opts.title || 'New chat', workspace_id: null };
      rows.set(`${u}:${p}:${id}`, row);
      return row;
    },
    setConversationWorkspace: async (u, p, id, val) => {
      const row = { ...rows.get(`${u}:${p}:${id}`), ...val };
      rows.set(`${u}:${p}:${id}`, row);
      return row;
    },
  };
  const wsByConv = new Map();
  let wsSeq = 0;
  const workspace = async (_person, args) => {
    if (args.action === 'create') {
      const ws = { ...args, workspace_id: `ws_${++wsSeq}` };
      wsByConv.set(args.conversation_id, ws);
      return ws;
    }
    if (args.action === 'read') return wsByConv.get(args.conversation_id);
    return {};
  };
  const person = { id: 'owner' }, project = 'project_story';
  const service = createConversationService({ store, workspace, enabled: true, assertProject: async () => {} });
  const draft = await service.create(person, project, {});
  // 1. First turn states pillars on unbound conversation A -> binds A in place
  const bound = await routeTurnWorkspace({
    conversations: service,
    person,
    project,
    conversation: draft.conversation,
    text: 'We are making a 2 minute 16:9 live action film.',
  });
  assert.equal(bound.deferred, false);
  assert.equal(bound.conversation.id, A);
  assert.equal(bound.conversation.title, 'Film · 16:9 · Live Action');

  // 2. Subsequent turn inside established Film · 16:9 requests an Anime Trailer -> spawns conversation B
  const deferred = await routeTurnWorkspace({
    conversations: service,
    person,
    project,
    conversation: bound.conversation,
    text: 'Now let us cut a 30 second 9:16 anime trailer from this.',
  });
  assert.equal(deferred.deferred, true);
  assert.equal(deferred.previous_conversation_id, A);
  assert.equal(deferred.conversation.id, B);
  assert.equal(deferred.conversation.title, 'Trailer · 9:16 · Anime');
  assert.deepEqual(deferred.changed_pillars, ['output', 'aspect_ratio', 'scope', 'media_style']);
});
