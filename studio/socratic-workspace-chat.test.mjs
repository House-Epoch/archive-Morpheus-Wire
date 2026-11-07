import test from 'node:test';
import assert from 'node:assert/strict';
import {
  auditWorkspaceAndGraphGaps,
  buildExplorePromptsFromContext,
  buildHubAndSpokePrompt,
  extractWorkspacePillars,
  parseRuntimeSeconds,
  routeTurnWorkspace,
  timeMathForRuntime,
} from './socratic-workspace-chat.mjs';
import { createConversationService } from './conversation-runtime.mjs';

test('timeMathForRuntime and parseRuntimeSeconds enforce 1 beat = 25 tokens = 7.5 seconds = 1 time point', () => {
  assert.equal(parseRuntimeSeconds('2:30'), 150);
  assert.equal(parseRuntimeSeconds('90 seconds'), 90);
  assert.equal(parseRuntimeSeconds('3 minutes'), 180);
  const math = timeMathForRuntime(150);
  assert.deepEqual(math, {
    runtime_seconds: 150,
    target_time_points: 20,
    target_beats: 20,
    target_words: 500,
  });
  assert.equal(timeMathForRuntime(60).target_time_points, 8);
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

test('buildExplorePromptsFromContext synthesizes low-quality concept prompts and Socratic visual questions for character, style, lighting, scene, and iterative refinement', () => {
  // 1. Character visual-first exploration from context
  const charExplore = buildExplorePromptsFromContext({
    node: { id: 'char_julie', name: 'Julie', description: 'Lead singer in a rainy city', appearance: 'seventeen, dark bob' },
    workspace: { output: 'music_video', aspect_ratio: '9:16', media_style: 'anime' },
    focus: 'character',
  });
  assert.equal(charExplore.mode, 'character');
  assert.equal(charExplore.subject, 'Julie');
  assert.equal(charExplore.options.length, 2);
  assert.deepEqual(charExplore.options.map(o => o.label), ['Close-up face', 'Front full body']);
  assert.match(charExplore.options[0].prompt, /Julie, a character/);
  assert.match(charExplore.options[0].prompt, /Anime/);
  assert.match(charExplore.question, /Julie/);
  assert.match(charExplore.question, /close to what you're picturing/i);

  // 2. Style exploration
  const styleExplore = buildExplorePromptsFromContext({
    workspace: { output: 'comic', aspect_ratio: '2:3', media_style: 'noir' },
    styleNode: { name: 'Noir Ink', fields: { style_line: 'high-contrast ink wash with amber highlights' } },
    sceneText: 'rainy rooftop alley',
    focus: 'style',
  });
  assert.equal(styleExplore.mode, 'style');
  assert.deepEqual(styleExplore.options.map(o => o.label), ['Key frame', 'Character in style', 'Place in style']);
  assert.match(styleExplore.options[0].prompt, /high-contrast ink wash/);
  assert.match(styleExplore.question, /visual style/i);

  // 3. Lighting variation exploration
  const lightExplore = buildExplorePromptsFromContext({
    node: { name: 'Neon Stage', description: 'Rooftop concert stage', fields: { lighting: 'cyan neon and rain reflections' } },
    focus: 'lighting',
  });
  assert.equal(lightExplore.mode, 'lighting');
  assert.deepEqual(lightExplore.options.map(o => o.label), ['Story lighting', 'High contrast', 'Warm atmospheric']);
  assert.match(lightExplore.question, /lighting/i);

  // 4. Scene concept exploration across angles
  const sceneExplore = buildExplorePromptsFromContext({
    node: { name: 'Subway Platform', description: 'Midnight train arrival' },
    sceneText: 'Julie waits as the express train headlights cut through the fog',
    focus: 'scene',
  });
  assert.equal(sceneExplore.mode, 'scene');
  assert.deepEqual(sceneExplore.options.map(o => o.label), ['Establishing wide', 'Character moment', 'Key detail']);
  assert.match(sceneExplore.question, /Subway Platform/);

  // 5. Iterative low-quality refinement on the same character/subject
  const iterExplore = buildExplorePromptsFromContext({
    node: { name: 'Julie', appearance: 'seventeen, dark bob' },
    feedback: 'make her jacket weathered red leather and add warm rim lighting',
  });
  assert.equal(iterExplore.mode, 'iterate');
  assert.deepEqual(iterExplore.options.map(o => o.label), ['Refined concept', 'Closer variation', 'In another scene']);
  assert.match(iterExplore.options[0].prompt, /weathered red leather/);
  assert.match(iterExplore.question, /closer to what you're picturing/i);
});

test('auditWorkspaceAndGraphGaps computes Horizon 1 (workspace pillars) and Horizon 2 (graph + visualExplore readiness) gaps', () => {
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
  assert.ok(missingLooks.visualExplore);
  assert.equal(missingLooks.visualExplore.subject, 'Julie');
  assert.equal(missingLooks.visualExplore.options.length, 2);
  assert.match(missingLooks.question, /Julie/);
  assert.match(missingLooks.question, /concept sketch/i);
});

test('buildHubAndSpokePrompt mounts 00_HUB.md + active phase spoke with visual-first explore guidance within token caps', () => {
  for (const spoke of ['WORKSPACE_INTAKE', 'CHARACTER_LOOKS', 'LOCATIONS_PROPS', 'MEDIA_READINESS']) {
    const prompt = buildHubAndSpokePrompt(spoke);
    assert.match(prompt, /ROLE & CORE MISSION/);
    assert.match(prompt, /VISUAL-FIRST SOCRATIC ELICITATION/);
    assert.match(prompt, /Nano Banana 2.1/);
    assert.doesNotMatch(prompt, /\bdirector\b/i);
    assert.ok(prompt.length < 4500, `Prompt length ${prompt.length} for ${spoke} stays well under cap`);
  }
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
      const row = { id, title: opts.title || 'New chat', workspace_id: null, updated_at: new Date(1000 + counter * 1000).toISOString() };
      rows.set(`${u}:${p}:${id}`, row);
      return row;
    },
    setConversationWorkspace: async (u, p, id, val) => {
      const row = { ...rows.get(`${u}:${p}:${id}`), ...val, updated_at: new Date(5000 + counter * 1000).toISOString() };
      rows.set(`${u}:${p}:${id}`, row);
      return row;
    },
  };
  const wsById = new Map();
  let wsSeq = 0;
  const workspace = async (_person, args) => {
    if (args.action === 'create') {
      const id = `workspace_${++wsSeq}`;
      const ws = { id, name: args.name, output: args.output, aspect_ratio: args.aspect_ratio };
      wsById.set(id, ws);
      return ws;
    }
    if (args.action === 'read') return wsById.get(args.workspace_id);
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

  // 3. Listing conversations auto-resumes the most recently updated workspace conversation (B)
  const listed = await service.list(person, project);
  assert.equal(listed.default_conversation_id, B);
  assert.equal(listed.last_workspace_conversation_id, B);
});
