import test from 'node:test';
import assert from 'node:assert/strict';
import sharp from 'sharp';
import { executionTools } from '../src/core/tools/execution.js';
import { waveItems, waveItemRequest } from '../src/core/execution/waves.js';
import { auditBoardSlices, basisOf, boardSlices, boardVideoPrompt, loadVideoPromptPreset, openaiVideoPrompter, VIDEO_PROMPT_MODEL } from '../src/core/execution/video-prompt.js';
import { beatWindow, clipSeconds } from '../src/core/execution/routes.js';
import { stack } from './stack.js';
import { users } from './helpers.js';
import * as executionModule from '../src/core/tools/execution.js';

// The clip's video prompt (Nik 2026-10-31): one OpenAI vision call per director board (plus Step 1 audit when context radius exists), written when the wave is frozen, used at prepare.
// Fakes only: a fake fetch for the Responses API, a fake wave store, Story Atom and media store. Nothing is paid, nothing leaves the machine.
const OWNER = 'user_julie_writer', PROJECT = 'project_julie', WS = 'workspace_trailer', WAVE = 'wave_' + '1'.repeat(32);
const media = n => 'media_' + String(n).repeat(32).slice(0, 32);
const BOARD = 'time_point_0001', DIR_BOARD = media('d'), OTHER_BOARD = media('e'), STYLE = media('s');
const png = (width = 640, height = 360) => sharp({ create: { width, height, channels: 3, background: '#406080' } }).png().toBuffer();
const tp = (n, extra = {}) => ({ time_point: 'time_point_000' + n, source: 'Source line ' + n + '.', action: 'Action ' + n + '.', dialogue: [], cast: ['character_mara_quill'], props: ['prop_brass_key'], location: 'location_lighthouse', time_of_day: 'dusk', ...extra });
const BI = {
  node: BOARD, workspace_aspect_ratio_supported: true, workspace_aspect_ratio: '16:9', style_line: 'Graphic noir.', location: { node: 'location_lighthouse', name: 'The Lighthouse' }, props: [{ node: 'prop_brass_key', name: 'Brass Key' }],
  cast: [{ node: 'character_mara_quill', name: 'Mara Quill', billing: 1, sheet: 'skip',
    motion: [{ name: 'run', movement: 'runs up the stairs', intensity: 'fast', time_points: ['time_point_0001', 'time_point_0002'], per_time_point: [{ time_point: 'time_point_0001', movement: 'sprints', intensity: 'high' }, { time_point: 'time_point_0002', movement: 'slows', intensity: 'low' }] }],
    states: [{ name: 'soaked', wardrobe: 'yellow oilskin coat', time_points: ['time_point_0002', 'time_point_0003'] }] }],
  time_points: [tp(1), tp(2, { dialogue: [{ speaker: 'Mara Quill', line: 'Who left the light on?' }] }), tp(3), tp(4)],
};
const OK = text => ({ id: 'resp_1', output: [{ type: 'reasoning', summary: [] }, { type: 'message', content: [{ type: 'output_text', text }] }], usage: { input_tokens: 10, output_tokens: 20 } });
const fakeFetch = (reply = OK('0-8s: Mara Quill sprints.'), status = 200) => {
  const f = async (url, init) => {
    const res = typeof reply === 'function' ? reply(f.calls.length, JSON.parse(init.body)) : reply;
    f.calls.push({ url, init, body: JSON.parse(init.body) });
    return { ok: status < 400, status, json: async () => res };
  };
  f.calls = [];
  return f;
};

// ---------------------------------------------------------------- preset, prompter
test('the preset loads: v3 is the latest and has its text; v2 and v1 still load; an unknown version is refused', () => {
  const p = loadVideoPromptPreset();
  assert.equal(p.version, 'v3');
  assert.ok(p.text.startsWith('You write the video prompt for ONE clip') && p.text.length > 1000);
  assert.equal(loadVideoPromptPreset('v3').text, p.text);
  // D1: a board holds 1 to 6 frames; v3 is written for that, with 5- and 6-frame timing inside the 30 s clip.
  assert.match(p.text, /one to six storyboard frames/);
  assert.match(p.text, /1 to 6 frames; the clip is at most 30s/);
  assert.match(p.text, /`0-6s`, `6-12s`, `12-18s`, `18-24s`, `24-30s` for 5 frames; `0-5s` through `25-30s` for 6 frames/);
  assert.doesNotMatch(p.text, /1 to 4 cells|4-cell|up to four storyboard frames/);
  assert.match(loadVideoPromptPreset('v2').text, /1 to 4 cells/, 'v2 stays in place unchanged');
  assert.ok(loadVideoPromptPreset('v1').text.startsWith('You write the video prompt for ONE clip'));
  assert.throws(() => loadVideoPromptPreset('latest'), /video_prompt_preset_unknown/);
  assert.throws(() => loadVideoPromptPreset('v99'));
});

test('the prompter is null without OPENAI_API_KEY', () => {
  assert.equal(openaiVideoPrompter({}, fakeFetch()), null);
});

test('the prompter posts one Responses call: model, medium effort, preset as instructions, slices and a downscaled png board', async () => {
  const f = fakeFetch(OK('  **0-8s:** Mara Quill sprints.\n\n8-16s: She slows.  '));
  const prompter = openaiVideoPrompter({ OPENAI_API_KEY: 'sk-test' }, f);
  const slices = [{ window: '0-8s', verbatim: 'x' }];
  const out = await prompter({ instructions: 'THE PRESET', slices, image: await png(3200, 1600) });
  assert.equal(f.calls.length, 1);
  const { url, init, body } = f.calls[0];
  assert.equal(url, 'https://api.openai.com/v1/responses');
  assert.equal(init.headers.authorization, 'Bearer sk-test');
  assert.deepEqual([body.model, body.reasoning, body.instructions, body.max_output_tokens], [VIDEO_PROMPT_MODEL, { effort: 'medium' }, 'THE PRESET', 6000]);
  assert.match(body.prompt_cache_key, /^morpheus-video-prompt:[0-9a-f]{16}$/);
  assert.equal(VIDEO_PROMPT_MODEL, 'gpt-6-luna');
  const [text, image] = body.input[0].content;
  assert.equal(body.input[0].role, 'user');
  assert.deepEqual([text.type, text.text, image.type, image.detail], ['input_text', JSON.stringify(slices), 'input_image', 'high']);
  assert.ok(image.image_url.startsWith('data:image/png;base64,'));
  const meta = await sharp(Buffer.from(image.image_url.split(',')[1], 'base64')).metadata();
  assert.deepEqual([meta.format, meta.width, meta.height], ['png', 2048, 1024], 'fit inside 2048');
  assert.deepEqual(out, { text: '0-8s: Mara Quill sprints. 8-16s: She slows.', model: 'gpt-6-luna', usage: { input_tokens: 10, output_tokens: 20 }, response_id: 'resp_1' });
});

test('the prompter: base url and model overrides; an error status and an empty answer are plain errors; the text is capped', async () => {
  const f = fakeFetch(OK('word '.repeat(1000)));
  const out = await openaiVideoPrompter({ OPENAI_API_KEY: 'k', OPENAI_BASE_URL: 'https://oa.test/v9', OPENAI_VIDEO_PROMPT_MODEL: 'gpt-x' }, f)({ instructions: 'i', slices: [], image: await png() });
  assert.equal(f.calls[0].url, 'https://oa.test/v9/responses');
  assert.equal(f.calls[0].body.model, 'gpt-x');
  assert.ok(out.text.length <= 2400);
  const bad = openaiVideoPrompter({ OPENAI_API_KEY: 'k' }, fakeFetch({ error: { code: 'rate_limit_exceeded' } }, 429));
  await assert.rejects(async () => bad({ instructions: 'i', slices: [], image: await png() }), err => err.message === 'video_prompt_failed' && err.status === 502 && err.details.status === 429 && err.details.code === 'rate_limit_exceeded');
  const empty = openaiVideoPrompter({ OPENAI_API_KEY: 'k' }, fakeFetch({ output: [{ type: 'message', content: [{ type: 'refusal', refusal: 'no' }] }] }));
  await assert.rejects(async () => empty({ instructions: 'i', slices: [], image: await png() }), err => err.message === 'video_prompt_empty');
});

// ---------------------------------------------------------------- slices
test('boardSlices: four windows 0-8 / 8-16 / 16-24 / 24-30, verbatim words, names, movement and states; empty fields left out', () => {
  const slices = boardSlices(BI, 30);
  assert.deepEqual(slices.map(s => s.window), ['0-8s', '8-16s', '16-24s', '24-30s']);
  assert.equal(beatWindow(3, 30).join('-'), '24-30');
  assert.equal(slices[0].verbatim, 'Source line 1.');
  assert.deepEqual(slices[1].dialogue, [{ speaker: 'Mara Quill', line: 'Who left the light on?' }]);
  assert.ok(!('dialogue' in slices[0]), 'no dialogue, no field');
  assert.deepEqual([slices[0].cast, slices[0].props, slices[0].location, slices[0].time_of_day], [['Mara Quill'], ['Brass Key'], 'The Lighthouse', 'dusk']);
  assert.deepEqual(slices[0].movement, [{ who: 'Mara Quill', movement: 'sprints', intensity: 'high' }]);
  assert.deepEqual(slices[1].movement, [{ who: 'Mara Quill', movement: 'slows', intensity: 'low' }]);
  assert.ok(!('movement' in slices[2]) && !('states' in slices[0]));
  assert.deepEqual(slices[2].states, [{ who: 'Mara Quill', state: 'soaked', wardrobe: 'yellow oilskin coat' }]);
  assert.equal(boardSlices({ node: 'b', time_points: [{ time_point: 'time_point_0001', cast: ['character_old_ned'] }] })[0].cast[0], 'Old Ned', 'an unnamed node is prettified');
});

test('boardSlices with radius: attaches context_before, skipped, context_after, allowed_dialogue, forbidden_context_dialogue, and runs 2-step audit+prompt', async () => {
  const biWithRadius = {
    ...BI,
    time_points: [
      tp(2, { dialogue: [{ speaker: 'Mara Quill (V.O.)', line: 'Who left the light on?', delivery: 'voiceover', full_line: 'Tell me now: Who left the light on?' }] }),
      tp(4, { dialogue: [{ speaker: 'Ned (O.S.)', line: 'Down here!', delivery: 'off_screen' }] }),
    ],
    context_before: [{ time_point: 'time_point_0001', source: 'Mara climbs up.', action: 'Mara climbs up.', dialogue: [{ speaker: 'Mara Quill (V.O.)', line: 'Tell me now:', merged_into: 'time_point_0002' }, { speaker: 'Guard', line: 'Halt!' }], cast: ['character_mara_quill'] }],
    skipped: [{ time_point: 'time_point_0003', after_time_point: 'time_point_0002', source: 'Mara pauses on the landing.', action: 'Mara pauses on the landing.', dialogue: [{ speaker: 'Mara Quill', line: 'Skipped line.' }], cast: ['character_mara_quill'] }],
    context_after: [{ time_point: 'time_point_0005', source: 'Mara opens the lantern room.', action: 'Mara opens the lantern room.', dialogue: [], cast: ['character_mara_quill'] }],
    cut_from: { time_point: 'time_point_0000', location: 'location_dock', source: 'At the dock.' },
  };
  const slices = boardSlices(biWithRadius, 16);
  assert.equal(slices.has_radius, true);
  assert.equal(slices.context_before.length, 1);
  assert.equal(slices.skipped.length, 1);
  assert.equal(slices.context_after.length, 1);
  assert.deepEqual(slices.allowed_dialogue, [
    { window: '0-8s', speaker: 'Mara Quill (V.O.)', line: 'Tell me now: Who left the light on?', delivery: 'voiceover' },
    { window: '8-16s', speaker: 'Ned (O.S.)', line: 'Down here!', delivery: 'off_screen' },
  ]);
  assert.deepEqual(slices.forbidden_context_dialogue, [
    { time_point: 'time_point_0001', source_kind: 'context_before', speaker: 'Guard', line: 'Halt!' },
    { time_point: 'time_point_0003', source_kind: 'skipped', speaker: 'Mara Quill', line: 'Skipped line.' },
  ]);

  // 2-step openaiVideoPrompter: Step 1 (audit JSON) -> Step 2 (final clip prompt)
  const auditReply = JSON.stringify({
    entry_state: 'Mara reaches the top of the stairs from the landing.',
    exit_state: 'Mara turns toward the lantern room door.',
    slices: [
      { window: '0-8s', time_point: 'time_point_0002', action: 'Mara reaches the landing and looks up.', dialogue: [{ speaker: 'Mara Quill (V.O.)', line: 'Tell me now: Who left the light on?', delivery: 'voiceover' }], bridge_to_next: 'She steps past the landing.' },
      { window: '8-16s', time_point: 'time_point_0004', action: 'Mara pauses by the lantern room door.', dialogue: [{ speaker: 'Ned (O.S.)', line: 'Down here!', delivery: 'off_screen' }] },
    ],
    issues: [{ kind: 'split_quote_repaired', time_point: 'time_point_0002', detail: 'Joined split V.O. across 0001 and 0002.' }],
  });
  const f = fakeFetch(callIdx => (callIdx === 0 ? OK(auditReply) : OK('0-8s: Mara reaches the landing. 8-16s: Mara pauses by the door.')));
  const prompter = openaiVideoPrompter({ OPENAI_API_KEY: 'sk-test' }, f);
  const res = await prompter({ instructions: loadVideoPromptPreset().text, slices, image: await png() });
  assert.equal(f.calls.length, 2, 'Step 1 slice audit + Step 2 clip prompt');
  assert.deepEqual(res.issues, [{ kind: 'split_quote_repaired', time_point: 'time_point_0002', detail: 'Joined split V.O. across 0001 and 0002.' }]);
  assert.equal(res.text, '0-8s: Mara reaches the landing. 8-16s: Mara pauses by the door.');
});

test('basisOf is stable for the same preset, board and slices and changes with each', () => {
  const s = boardSlices(BI, 30), base = basisOf({ preset_version: 'v2', director_board: DIR_BOARD, slices: s });
  assert.match(base, /^[0-9a-f]{64}$/);
  assert.equal(base, basisOf({ preset_version: 'v2', director_board: DIR_BOARD, slices: boardSlices(BI, 30) }));
  assert.notEqual(base, basisOf({ preset_version: 'v1', director_board: DIR_BOARD, slices: s }));
  assert.notEqual(base, basisOf({ preset_version: 'v2', director_board: OTHER_BOARD, slices: s }));
  assert.notEqual(base, basisOf({ preset_version: 'v2', director_board: DIR_BOARD, slices: s.slice(1) }));
  const portrait = boardSlices(BI, 30, '9:16');
  assert.match(JSON.stringify(portrait), /workspace_aspect_ratio/);
  assert.notEqual(base, basisOf({ preset_version: 'v2', director_board: DIR_BOARD, slices: portrait }), 'the same board and story with a different workspace shape cannot reuse a prompt');
});

// ---------------------------------------------------------------- the wave freezes it
// A fake service: wave store (list/read), Story Atom, the media store with the board's links and one picture.
function harness({ videoPrompter, waves = [], bi = BI, links = { [bi.node]: [{ slot: 'director_board', role: 'board', media_id: DIR_BOARD, is_stale: false }] } } = {}) {
  const h = { logs: [], waves, links, prepared: [], bi };
  h.ctx = {
    owner: OWNER, config: { routesNotReady: new Set(['clip_extend']) }, videoPrompter, log: e => h.logs.push(e),
    repo: {
      wave: async (owner, action, p) => {
        if (action === 'list') return { waves: h.waves };
        if (action === 'read') return h.waves.find(w => w.wave_id === p.wave_id) ?? null;
        if (action === 'storyboard_read') return { board: p.board, approved: true };
        throw new Error('unexpected ' + action);
      },
      media: async (owner, action, p) => {
        if (action === 'node_links') return { links: h.links[p.node] ?? [] };
        if (action === 'media_capability') return { status: 'ready', media_id: p.media_id, object_path: 'o/' + p.media_id };
        throw new Error('unexpected ' + action);
      },
      download: async () => h.picture ??= await png(),
    },
    storyAtom: {
      requiredMedia: async () => [{ node: h.bi.node, slot: 'clip', kind: 'board', time_points: h.bi.time_points.map(t => t.time_point), ...(h.bi.duration_seconds ? { duration_seconds: h.bi.duration_seconds } : {}) }],
      boardInputs: async () => h.bi,
    },
  };
  return h;
}
const prompter = (text = 'GENERATED: 0-8s Mara Quill sprints up the stairs.') => { const f = async args => { f.calls.push(args); return { text, model: 'gpt-6-luna', usage: { total_tokens: 5 } }; }; f.calls = []; return f; };
const output = h => waveItems(h.ctx, PROJECT, WS, 'output');

test('an output wave puts video_prompt on the clip item with ONE call: preset as instructions, slices, the board picture', async () => {
  const vp = prompter(), h = harness({ videoPrompter: vp });
  const { items } = await output(h);
  const clip = items.find(i => i.route === 'clip');
  assert.equal(vp.calls.length, 1);
  assert.equal(vp.calls[0].instructions, loadVideoPromptPreset().text);
  assert.deepEqual(vp.calls[0].slices.map(s => s.window), ['0-8s', '8-16s', '16-24s', '24-30s']);
  assert.equal((await sharp(vp.calls[0].image).metadata()).width, 640);
  assert.deepEqual([clip.video_prompt.text, clip.video_prompt.preset, clip.video_prompt.model, clip.video_prompt.director_board], ['GENERATED: 0-8s Mara Quill sprints up the stairs.', 'v3', 'gpt-6-luna', DIR_BOARD]);
  assert.match(clip.video_prompt.basis, /^[0-9a-f]{64}$/);
  assert.ok(!Number.isNaN(Date.parse(clip.video_prompt.made_at)));
  assert.ok(JSON.stringify(clip.video_prompt).length < 4096);
  const made = h.logs.find(e => e.event === 'video_prompt_made');
  assert.deepEqual([made.board, made.model, made.basis], [BOARD, 'gpt-6-luna', clip.video_prompt.basis]);
  assert.deepEqual([clip.params.aspect_ratio, clip.workspace_aspect_version, clip.workspace_aspect_ratio], ['16:9', 1, '16:9']);
  const portrait = harness({ videoPrompter: null, bi: { ...BI, duration_seconds: 20, workspace_aspect_ratio: '9:16' } });
  const portraitClip = (await output(portrait)).items.find(i => i.route === 'clip');
  // The 720p default has no table price: its cost is information only (cost_info.known false), never a refusal.
  assert.deepEqual([portraitClip.seconds, portraitClip.credits, portraitClip.cost_info.known, portraitClip.params.aspect_ratio], [20, 0, false, '9:16']);
});

test('new clip quotes freeze only validated Seedance-compatible workspace ratios and reject unavailable or invalid API data', async () => {
  for (const ratio of ['16:9', '9:16', '1:1', '4:3', '3:4', '21:9']) {
    const h = harness({ videoPrompter: null, bi: { ...BI, workspace_aspect_ratio: ratio } });
    const clip = (await output(h)).items.find(i => i.route === 'clip');
    assert.deepEqual([clip.params.aspect_ratio, clip.workspace_aspect_version, clip.workspace_aspect_ratio], [ratio, 1, ratio]);
  }
  for (const ratio of ['4:5', '2:3', '3:2']) {
    const h = harness({ videoPrompter: null, bi: { ...BI, workspace_aspect_ratio: ratio } });
    await assert.rejects(output(h), err => err.message === 'workspace_aspect_unsupported_for_video' && err.status === 409 && err.details.ratio === ratio);
  }
  for (const bi of [
    (({ workspace_aspect_ratio_supported: _, ...rest }) => rest)(BI),
    { ...BI, workspace_aspect_ratio_supported: false },
    (({ workspace_aspect_ratio: _, ...rest }) => rest)(BI),
  ]) {
    const h = harness({ videoPrompter: null, bi });
    await assert.rejects(output(h), err => err.message === 'workspace_aspect_unavailable' && err.status === 409);
  }
  for (const ratio of [null, '', '5:4', undefined]) {
    const h = harness({ videoPrompter: null, bi: { ...BI, workspace_aspect_ratio: ratio } });
    await assert.rejects(output(h), err => err.message === 'workspace_aspect_invalid' && err.status === 409);
  }
});

test('a second freeze with a wave already holding the same basis makes zero calls and returns the identical record', async () => {
  const first = harness({ videoPrompter: prompter() });
  const frozen = (await output(first)).items.find(i => i.route === 'clip');
  const vp = prompter('SHOULD NOT BE USED');
  const again = harness({ videoPrompter: vp, waves: [{ wave_id: WAVE, workspace_id: WS, wave: 'output', items: [frozen] }] });
  const item = (await output(again)).items.find(i => i.route === 'clip');
  assert.equal(vp.calls.length, 0);
  assert.deepEqual(item.video_prompt, frozen.video_prompt);
  // A changed time point is a new basis: one new call.
  const changed = harness({ videoPrompter: vp, waves: again.waves, bi: { ...BI, time_points: [tp(1, { source: 'Another line.' }), ...BI.time_points.slice(1)] } });
  await output(changed);
  assert.equal(vp.calls.length, 1);
  const changedAspect = harness({ videoPrompter: vp, waves: again.waves, bi: { ...BI, workspace_aspect_ratio: '9:16' } });
  const portrait = (await output(changedAspect)).items.find(i => i.route === 'clip');
  assert.equal(vp.calls.length, 2, 'a different workspace shape cannot reuse the earlier prompt');
  assert.notEqual(portrait.video_prompt.basis, frozen.video_prompt.basis);
});

test('an item the caller did not include (or excluded) costs no model call', async () => {
  const vp = prompter(), h = harness({ videoPrompter: vp });
  const key = (await output(h)).items.find(i => i.route === 'clip').key;
  vp.calls.length = 0;
  const other = await waveItems(h.ctx, PROJECT, WS, 'output', { include: ['some_other_node:clip:some_other_node'] });
  assert.equal(other.items.length, 0);
  assert.equal(vp.calls.length, 0);
  assert.equal((await waveItems(h.ctx, PROJECT, WS, 'output', { exclude: [key] })).items.length, 0);
  assert.equal(vp.calls.length, 0);
  assert.equal((await waveItems(h.ctx, PROJECT, WS, 'output', { include: [key] })).items.length, 1);
  assert.equal(vp.calls.length, 1);
});

test('a failed call leaves the item without video_prompt, logs the error, and the wave still comes back', async () => {
  const boom = async () => { throw Object.assign(Error('video_prompt_failed'), { status: 502, details: { status: 500, code: 'server_error' } }); };
  const h = harness({ videoPrompter: boom });
  const { items } = await output(h);
  const clip = items.find(i => i.route === 'clip');
  assert.ok(clip && !('video_prompt' in clip));
  const failed = h.logs.find(e => e.event === 'video_prompt_failed');
  assert.deepEqual([failed.node, failed.error, failed.details.code], [BOARD, 'video_prompt_failed', 'server_error']);
});

test('no prompter, or no director board: no call, no video_prompt, the skip is logged', async () => {
  const none = harness({ videoPrompter: null });
  assert.ok(!('video_prompt' in (await output(none)).items.find(i => i.route === 'clip')));
  assert.equal(none.logs[0].event, 'video_prompt_skipped');
  const vp = prompter(), noBoard = harness({ videoPrompter: vp, links: {} });
  assert.ok(!('video_prompt' in (await output(noBoard)).items.find(i => i.route === 'clip')));
  assert.equal(vp.calls.length, 0);
  assert.deepEqual(noBoard.logs.map(e => [e.event, e.reason]), [['video_prompt_skipped', 'no_director_board']]);
  assert.equal(await boardVideoPrompt({ videoPrompter: null }, { bi: BI, director_board: DIR_BOARD }), null);
});

// ---------------------------------------------------------------- prepare uses it
const prepareWave = executionModule.executionTools.find(t => t.name === 'prepare_wave_item');
const TOOL = { name: 'generate_video', description: '', inputSchema: { type: 'object', properties: { params: { type: 'object', properties: {
  prompt: { type: 'string' }, model: { type: 'string' }, duration: { type: 'number' }, medias: { type: 'array' } } } } } };

async function prepareHarness({ video_prompt, links, bi = BI, videoPrompter = prompter() }) {
  const frozen = harness({ videoPrompter, bi });
  const item = (await output(frozen)).items.find(i => i.route === 'clip');
  const h = harness({ videoPrompter: null, links, bi, waves: [{ wave_id: WAVE, workspace_id: WS, wave: 'output', state: 'approved', version: 1, jobs: [],
    items: [video_prompt === undefined ? item : (({ video_prompt: _, ...rest }) => (video_prompt ? { ...rest, video_prompt } : rest))(item)] }] });
  h.item = item;
  h.ctx.providers = { session: async (provider, owner, fn) => fn({ tools: async () => [TOOL] }) };
  h.ctx.higgsfield = {};
  const base = h.ctx.repo.media;
  let derived = 0;
  h.ctx.repo.media = async (owner, action, p) => (action === 'audio_get' ? { a1: null } : action === 'derived_reserve' ? { media_id: media(++derived), object_path: 'd/' + derived }
    : action === 'derive_finalize' ? { media_id: p.media_id } : base(owner, action, p));
  h.ctx.repo.store = async () => {};
  h.ctx.repo.execution = async (owner, action, p) => { h.prepared.push(p); return { job_id: 'job_1', project_id: PROJECT, state: 'prepared', version: 1, spec: p.spec, outputs: [], inputs_bound: [] }; };
  h.ctx.storyAtom.graphFields = async () => ({ style_ref: STYLE, media_style: 'media_style' });
  h.ctx.storyAtom.linkMedia = async () => ({ delivered: true, held: false });
  h.ctx.config = { executionEnabled: true };
  return h;
}
const prepare = h => prepareWave.run(h.ctx, prepareWave.input.parse({ project_id: PROJECT, wave_id: WAVE, item: h.item.key, idempotency_key: 'video-prompt-0001' }));
const LINKS = { [BOARD]: [{ slot: 'director_board', role: 'board', media_id: DIR_BOARD, is_stale: false }] };

test('waveItemRequest carries the frozen video_prompt and aspect contract', async () => {
  const h = await prepareHarness({ links: LINKS });
  const request = await waveItemRequest(h.ctx, { project_id: PROJECT, wave_id: WAVE, item_key: h.item.key });
  assert.deepEqual(request.video_prompt, h.item.video_prompt);
  assert.deepEqual([request.workspace_aspect_version, request.workspace_aspect_ratio, request.arguments.params.aspect_ratio], [1, '16:9', '16:9']);
});

test('a portrait 20-second quote keeps its prompt basis and workspace aspect through prepare', async () => {
  const h = await prepareHarness({ bi: { ...BI, duration_seconds: 20, workspace_aspect_ratio: '9:16' }, links: LINKS });
  assert.deepEqual([h.item.params.aspect_ratio, h.item.workspace_aspect_version, h.item.workspace_aspect_ratio, h.item.credits], ['9:16', 1, '9:16', 0]);
  const request = await waveItemRequest(h.ctx, { project_id: PROJECT, wave_id: WAVE, item_key: h.item.key });
  assert.deepEqual([request.workspace_aspect_version, request.workspace_aspect_ratio, request.arguments.params.aspect_ratio], [1, '9:16', '9:16']);
  await prepare(h);
  const spec = h.prepared.at(-1).spec;
  assert.deepEqual([spec.arguments.params.aspect_ratio, spec.arguments.params.duration, spec.arguments.params.model], ['9:16', 20, 'seedance_2_5']);
  assert.deepEqual(spec.video_prompt, { preset: 'v3', basis: h.item.video_prompt.basis });
});

test('prepare: the prompt is the [ImageN] header then the generated text, not the beat lines; the inputs are unchanged', async () => {
  const h = await prepareHarness({ links: LINKS });
  const prepared = await prepare(h);
  const spec = h.prepared.at(-1).spec, prompt = spec.arguments.params.prompt;
  assert.equal(prepared.data.final_prompt, prompt, 'prepare_wave_item (clip) shows the exact Seedance prompt it froze');
  assert.ok(prompt.includes('[Image1] is the Director Board. [Image2] is the Style Reference Sheet. GENERATED: 0-8s Mara Quill sprints up the stairs.'), prompt);
  assert.ok(!prompt.includes('Source line 1') && !prompt.includes('Action 1') && !prompt.includes('speaks aloud on camera'), 'the hand-composed beats are not used');
  assert.ok(prompt.includes('Graphic noir.'), 'the style line stays');
  assert.deepEqual(spec.inputs.map(i => i.media_id), [DIR_BOARD, STYLE]);
  assert.deepEqual(spec.video_prompt, { preset: 'v3', basis: h.item.video_prompt.basis }, 'the job records what wrote the prompt');
  assert.equal(spec.arguments.params.duration, 30);
});

test('prepare: a changed workspace aspect is refused before media preparation', async () => {
  const h = await prepareHarness({ links: LINKS });
  h.bi = { ...h.bi, workspace_aspect_ratio: '9:16' };
  await assert.rejects(prepare(h), err => err.message === 'workspace_aspect_changed' && err.status === 409 && err.details.approved === '16:9' && err.details.current === '9:16');
  assert.equal(h.prepared.length, 0);
});

test('prepare: markerless legacy clip items preserve the old omitted aspect behavior', async () => {
  const h = await prepareHarness({ links: LINKS });
  const legacy = { ...h.waves[0].items[0] };
  delete legacy.workspace_aspect_version;
  delete legacy.workspace_aspect_ratio;
  legacy.params = { ...legacy.params };
  delete legacy.params.aspect_ratio;
  h.waves[0].items = [legacy];
  h.item = legacy;
  const request = await waveItemRequest(h.ctx, { project_id: PROJECT, wave_id: WAVE, item_key: h.item.key });
  assert.equal(request.workspace_aspect_version, undefined);
  h.bi = { ...h.bi, workspace_aspect_ratio: '9:16' };
  await prepare(h);
  assert.equal(h.prepared.at(-1).spec.arguments.params.aspect_ratio, undefined);
  assert.equal(h.prepared.at(-1).spec.arguments.params.duration, 30);
});

test('prepare: a director board that is not the one the prompt was written from is refused (board_changed) before anything is prepared', async () => {
  const h = await prepareHarness({ links: { [BOARD]: [{ slot: 'director_board', role: 'board', media_id: OTHER_BOARD, is_stale: false }] } });
  await assert.rejects(prepare(h), err => err.message === 'board_changed' && err.status === 409 && err.details.reason === 'director_board_changed' && err.details.approved === DIR_BOARD && err.details.now === OTHER_BOARD);
  assert.equal(h.prepared.length, 0);
});

test('prepare: an item with no video_prompt keeps the old composition exactly (the beat lines with their windows)', async () => {
  const h = await prepareHarness({ video_prompt: null, links: LINKS });
  await prepare(h);
  const spec = h.prepared.at(-1).spec, prompt = spec.arguments.params.prompt;
  assert.ok(prompt.includes('[Image2] is the Style Reference Sheet. 0–8s: Action 1. 8–16s: Action 2. Mara Quill speaks aloud on camera: "Who left the light on?" 16–24s: Action 3. 24–30s: Action 4.'), prompt);
  assert.ok(!('video_prompt' in spec));
});

test('the tool list still exposes prepare_wave_item and beatWindow stays exported from tools/execution.js', () => {
  assert.ok(executionTools.some(t => t.name === 'prepare_wave_item'));
  assert.equal(executionModule.beatWindow, beatWindow);
});

test('prepare: when grounding footage ([Video1]) is included, the prompt deterministically inserts the performance-decoupling instruction', async () => {
  const { GROUNDING_VIDEO_DECOUPLE_PREPROMPT } = await import('../src/core/prompts/presets.js');
  const DRIVE_VID = media(99);
  const linksWithVideo = {
    [BOARD]: [
      { slot: 'director_board', role: 'board', media_id: DIR_BOARD, is_stale: false },
      { slot: 'grounding_media', role: 'board', media_id: DRIVE_VID, is_stale: false },
    ],
  };
  const h = await prepareHarness({ links: linksWithVideo });
  const prepared = await prepare(h);
  const spec = h.prepared.at(-1).spec, prompt = spec.arguments.params.prompt;
  assert.equal(prepared.data.final_prompt, prompt);
  assert.ok(prompt.includes(`[Video1] is the Grounding Video. ${GROUNDING_VIDEO_DECOUPLE_PREPROMPT}`), prompt);
  assert.ok(prompt.includes('Use [Video1] only as a representative guide for spatial positioning'), prompt);
  assert.ok(prompt.includes('Decouple the acting from the reference video blocking and replace every stand-in proxy with real, natural, expressive human performance'), prompt);
  assert.deepEqual(spec.inputs.map(i => [i.media_id, i.role]), [[DIR_BOARD, 'image_references'], [STYLE, 'image_references'], [DRIVE_VID, 'video_references']]);
});

// ---------------------------------------------------------------- the stored wave
test('the real wave store keeps video_prompt on the item (request, read, list) and a second freeze finds it by basis', async t => {
  const s = await stack(); t.after(s.close);
  const vp = prompter(), h = harness({ videoPrompter: vp });
  const item = (await output(h)).items.find(i => i.route === 'clip');
  const w = await s.repo.wave(users[0], 'request', { project_id: PROJECT, workspace_id: WS, wave: 'output', items: [item], idempotency_key: 'video-prompt-wave-0001' });
  assert.deepEqual(w.items[0].video_prompt, item.video_prompt);
  assert.deepEqual([w.items[0].workspace_aspect_version, w.items[0].workspace_aspect_ratio], [1, '16:9']);
  assert.deepEqual((await s.repo.wave(users[0], 'read', { project_id: PROJECT, wave_id: w.wave_id })).items[0].video_prompt, item.video_prompt);
  const again = harness({ videoPrompter: vp });
  again.ctx.repo.wave = (owner, action, p) => (action === 'list' ? s.repo.wave(users[0], action, p) : Promise.reject(Error('unexpected ' + action)));
  const reused = (await output(again)).items.find(i => i.route === 'clip');
  assert.equal(vp.calls.length, 1, 'the listed wave held the basis: no second call');
  assert.deepEqual(reused.video_prompt, item.video_prompt);
  // The same request again (idempotent retry) matches the stored items exactly.
  assert.equal((await s.repo.wave(users[0], 'request', { project_id: PROJECT, workspace_id: WS, wave: 'output', items: [reused], idempotency_key: 'video-prompt-wave-0001' })).wave_id, w.wave_id);
});

// ---------------------------------------------------------------- a second, different story: the behavior is the same for every board
const DINER = {
  node: 'time_point_0201', workspace_aspect_ratio_supported: true, workspace_aspect_ratio: '16:9', style_line: 'Soft pastel.', location: { node: 'location_corner_diner', name: 'Corner Diner' }, props: [{ node: 'prop_coffee_pot', name: 'Coffee Pot' }],
  cast: [{ node: 'character_rosa_vega', name: 'Rosa Vega', billing: 1, sheet: 'skip', motion: [{ name: 'pour', per_time_point: [{ time_point: 'time_point_0201', movement: 'pours coffee', intensity: 'low' }] }] },
    { node: 'character_theo_park', name: 'Theo Park', billing: 2, sheet: 'skip', motion: [{ name: 'fidget', per_time_point: [{ time_point: 'time_point_0202', movement: 'taps the counter', intensity: 'medium' }] }] }],
  time_points: [
    { time_point: 'time_point_0201', source: 'Rosa pours Theo a coffee.', cast: ['character_rosa_vega', 'character_theo_park'], props: ['prop_coffee_pot'], location: 'location_corner_diner', time_of_day: 'morning', dialogue: [] },
    { time_point: 'time_point_0202', source: 'Theo asks about the bill.', cast: ['character_theo_park'], location: 'location_corner_diner', dialogue: [{ speaker: 'Theo Park', line: 'Is this on the house?' }] },
    { time_point: 'time_point_0203', source: 'Rosa smiles.', cast: ['character_rosa_vega'], location: 'location_corner_diner', dialogue: [{ speaker: 'Narrator V.O.', line: "Nobody ever paid at Rosa's." }] },
  ],
};
test('second story (diner, 3 time points): windows 0-8 / 8-16 / 16-24, names, verbatim dialogue and voiceover', () => {
  const seconds = clipSeconds(3);
  assert.equal(seconds, 24);
  const slices = boardSlices(DINER, seconds);
  assert.deepEqual(slices.map(s => s.window), ['0-8s', '8-16s', '16-24s']);
  assert.deepEqual(slices[0].cast, ['Rosa Vega', 'Theo Park']);
  assert.deepEqual([slices[0].props, slices[0].location, slices[0].movement], [['Coffee Pot'], 'Corner Diner', [{ who: 'Rosa Vega', movement: 'pours coffee', intensity: 'low' }]]);
  assert.deepEqual(slices[1].dialogue, [{ speaker: 'Theo Park', line: 'Is this on the house?' }]);
  assert.deepEqual(slices[1].movement, [{ who: 'Theo Park', movement: 'taps the counter', intensity: 'medium' }]);
  assert.deepEqual(slices[2].dialogue, [{ speaker: 'Narrator V.O.', line: "Nobody ever paid at Rosa's.", delivery: 'voiceover' }]);
  assert.equal(slices[2].dialogue[0].delivery, 'voiceover');
  assert.ok(!JSON.stringify(slices).includes('Mara') && !('dialogue' in slices[0]));
});

test('second story: the wave freezes the diner board own text and prepare uses it, not another board or the beat lines', async () => {
  const seen = [];
  const vp = async ({ slices }) => { seen.push(slices); return { text: 'DINER PLAN: ' + slices.map(s => s.window).join(' ') + ' Rosa Vega pours.', model: 'gpt-6-luna', usage: null }; };
  const h = await prepareHarness({ bi: DINER, videoPrompter: vp, links: { [DINER.node]: [{ slot: 'director_board', role: 'board', media_id: DIR_BOARD, is_stale: false }] } });
  assert.equal(seen.length, 1);
  assert.equal(h.item.video_prompt.text, 'DINER PLAN: 0-8s 8-16s 16-24s Rosa Vega pours.');
  await prepare(h);
  const spec = h.prepared.at(-1).spec, prompt = spec.arguments.params.prompt;
  assert.ok(prompt.includes('[Image1] is the Director Board. [Image2] is the Style Reference Sheet. DINER PLAN: 0-8s 8-16s 16-24s Rosa Vega pours.'), prompt);
  assert.ok(!prompt.includes('Rosa pours Theo') && !prompt.includes('Source line') && !prompt.includes('Mara'));
  assert.equal(spec.arguments.params.duration, 24);
  assert.deepEqual(spec.video_prompt, { preset: 'v3', basis: h.item.video_prompt.basis });
});
