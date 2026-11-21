import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';
import { SKILLS, skillByName } from '../src/core/orchestration-skills.js';
import { ROUTES, VIDEO_RESOLUTION, providerArguments } from '../src/core/execution/routes.js';
import { applyVideoDefaults, promptSchema } from '../src/core/execution/jobs.js';
import { TOOLS } from '../src/core/tools/index.js';

// The live Higgsfield generate_* shape: params is an object (model, prompt, medias, open extras) or a string.
const higgsfield = name => ({ name, inputSchema: { type: 'object', required: ['params'], properties: { context: { type: 'string' }, params: { anyOf: [
  { type: 'object', additionalProperties: {}, required: ['model'], properties: { model: { type: 'string' }, prompt: { type: 'string' }, duration: { type: 'integer' },
    medias: { type: 'array', items: { type: 'object', properties: { role: { type: 'string' }, value: { type: 'string' } }, required: ['value', 'role'] } } } },
  { type: 'string' }] } } } });

const cell = v => v.trim().replace(/^`|`$/g, '');
const none = v => (v === '—' ? null : v);
const parseArgs = text => text === '—' ? undefined : Object.fromEntries(text.split(',').map(s => s.trim()).filter(Boolean).map(s => s.split('=')).map(([k, v]) => [k, v === 'true' ? true : v === 'false' ? false : v]));

test('the provider skill route table is exactly the code routes', () => {
  const text = skillByName('morpheus_provider_execution').text;
  const rows = text.split('\n').filter(l => /^\| `[a-z_]+` \| `generate_[a-z]+` \|/.test(l)).map(l => l.split('|').slice(1, -1).map(cell));
  assert.deepEqual(rows.map(r => r[0]).sort(), Object.keys(ROUTES).filter(k => !ROUTES[k].code).sort(), 'every provider route has one row');
  for (const [name, tool, model, args, fallback, fallbackArgs] of rows) {
    const r = ROUTES[name];
    assert.deepEqual([tool, model, parseArgs(args), none(fallback), parseArgs(fallbackArgs)], [r.tool, r.model, r.args, r.fallback, r.fallback_args], 'route ' + name);
  }
});

test('route table (Nik 2026-10-29): every image route is Nano Banana 2.1 at high thinking, GPT flare high the edit fallback, Seedance clips at the configured resolution (720p by default)', () => {
  // Every provider image route: Higgsfield nano_banana_2_1 with thinking_level high, and no quality/thinking keys (not Nano fields);
  // 1k, except character reference sheets at 2k (Nik 2026-10-31).
  const SHEETS = new Set(['cast_turnaround', 'identity_variant', 'cast_state', 'person_age', 'wardrobe', 'condition']);
  for (const [name, r] of Object.entries(ROUTES).filter(([, r]) => r.tool === 'generate_image')) {
    assert.equal(r.model, 'nano_banana_2_1', name);
    assert.deepEqual([r.args.thinking_level, r.args.resolution], ['high', SHEETS.has(name) ? '2k' : '1k'], name);
    assert.deepEqual([r.args.quality, r.args.thinking], [undefined, undefined], name);
  }
  for (const name of ['cast_turnaround', 'prop_base', 'prop_grid', 'location_draft']) assert.equal(ROUTES[name].fallback, null, name);
  for (const name of ['identity_variant', 'cast_state', 'person_age', 'wardrobe', 'condition', 'prop_mode', 'location_icon', 'location_final', 'location_state',
    'place_landmark', 'sublocation', 'tour', 'style_transfer', 'board_frame', 'frame_edit', 'frame_regenerate', 'comic_page']) {
    assert.deepEqual([ROUTES[name].fallback, ROUTES[name].fallback_args.variant, ROUTES[name].fallback_args.quality], ['gpt_image_2_5', 'flare', 'high'], name);
  }
  assert.deepEqual([ROUTES.board_frame.args.aspect_ratio, ROUTES.board_frame.args.resolution], ['16:9', '1k']);
  assert.deepEqual([ROUTES.comic_page.args.aspect_ratio, ROUTES.comic_page.args.resolution, ROUTES.comic_page.fallback_args.resolution], ['2:3', '1k', '2k']);
  for (const name of ['clip', 'clip_extend']) {
    assert.equal(ROUTES[name].model, 'seedance_2_5');
    assert.equal(ROUTES[name].args.resolution, VIDEO_RESOLUTION);
    assert.equal(ROUTES[name].args.bitrate_mode, 'standard');
    assert.equal(ROUTES[name].args.generate_audio, true);
    assert.equal(ROUTES[name].fallback, null);
  }
  assert.equal(ROUTES.clip.args.mode, 'omni_reference');
  assert.deepEqual([ROUTES.voiceover.model, ROUTES.voiceover.args.variant], ['text2speech_v2', 'elevenlabs']);
  assert.deepEqual(providerArguments('clip', { duration: 30 }), {
    tool: 'generate_video', prompt_field: 'params.prompt',
    arguments: { params: { model: 'seedance_2_5', mode: 'omni_reference', resolution: '720p', bitrate_mode: 'standard', generate_audio: true, duration: 30 } },
  });
  assert.equal(providerArguments('clip', {}, { fallback: true }), null);
  assert.equal(providerArguments('cast_state', {}, { fallback: true }).arguments.params.model, 'gpt_image_2_5');
});

test('old model names are swept out of skills/ and src/', () => {
  const OLD = /soul[ _]?2|text2image_soul|z[ _]image|grok[ _]video|kling|seed[ _]audio|elevenlabs[ _]v4|media_style_sample|director_board_preset/i;
  const walk = dir => readdirSync(dir, { withFileTypes: true }).flatMap(e => e.isDirectory() ? walk(dir + '/' + e.name) : [dir + '/' + e.name]);
  // Higgsfield's own Z-Image id (owner ruling 2026-11-11) is named once, in the routes.js model registry and its capability table.
  const ALLOWED = /higgsfield: 'z_image'|id: 'z_image'/g;
  for (const file of [...walk('skills'), ...walk('src')].filter(f => /\.(md|js)$/.test(f))) {
    const hit = OLD.exec(readFileSync(file, 'utf8').replace(file.endsWith('execution/routes.js') ? ALLOWED : /$^/, ''));
    assert.equal(hit, null, file + ' still names ' + hit?.[0]);
  }
});

test('prepare writes nested prompts and fills the configured clip resolution (720p) when the caller sets none; a caller resolution is used as given', () => {
  const video = higgsfield('generate_video'), image = higgsfield('generate_image'), audio = higgsfield('generate_audio');
  assert.equal(promptSchema(video.inputSchema, 'params.prompt')?.type, 'string');
  assert.equal(promptSchema(video.inputSchema, 'prompt'), null);
  const bare = { params: { model: 'seedance_2_5', prompt: 'p' } };
  assert.equal(applyVideoDefaults(video, bare, 'params.prompt').params.resolution, '720p');
  assert.equal(bare.params.resolution, undefined, 'the caller\'s arguments are not changed');
  assert.equal(applyVideoDefaults(video, { params: { model: 'seedance_2_5', resolution: '480p' } }, 'params.prompt').params.resolution, '480p');
  // No price blocking (owner decision 2026-11-09): a higher resolution or bitrate is used as given, never refused.
  assert.equal(applyVideoDefaults(video, { params: { model: 'seedance_2_5', resolution: '1080p' } }, 'params.prompt').params.resolution, '1080p');
  assert.equal(applyVideoDefaults(video, { params: { model: 'seedance_2_5', bitrate_mode: 'high' } }, 'params.prompt').params.bitrate_mode, 'high');
  assert.equal(applyVideoDefaults(video, { params: { model: 'seedance_2_5', resolution: '1080p' } }, 'params.prompt', { allowAbove: true }).params.resolution, '1080p');
  assert.deepEqual(applyVideoDefaults(image, { params: { model: 'gpt_image_2_5', resolution: '4k' } }, 'params.prompt'), { params: { model: 'gpt_image_2_5', resolution: '4k' } });
  assert.deepEqual(applyVideoDefaults(audio, { params: { model: 'text2speech_v2' } }, 'params.prompt'), { params: { model: 'text2speech_v2' } });
  assert.equal(applyVideoDefaults(higgsfield('generate'), { params: { model: 'seedance_2_5' } }, 'params.prompt').params.resolution, '720p');
  const closed = { name: 'runway_video', inputSchema: { type: 'object', additionalProperties: false, properties: { prompt: { type: 'string' } } } };
  assert.deepEqual(applyVideoDefaults(closed, { prompt: 'p' }, 'prompt'), { prompt: 'p' });
});

// Names that read like a tool call in a skill must be a Morpheus tool or a named provider tool.
const PROVIDER_TOOLS = new Set(['generate_image', 'generate_video', 'generate_audio', 'media_import_url', 'list_voices']);
// Story Atom's own tools, named in the outside-host flow (the Studio's chat skills teach the same flow); they live in the Story Atom connector.
const STORY_ATOM_TOOLS = ['open_workspace', 'story_atom_projects', 'story_atom_start', 'story_atom_pregraph_start', 'story_atom_run', 'story_atom_pregraph_retry', 'story_atom_pregraph_recover',
  'story_atom_addsource_build', 'story_atom_add_source', 'story_atom_graph_note_write', 'story_atom_graph_note_inbox', 'story_atom_approval'];
const TOOL_LIKE = /^(get|list|read|plan|set|complete|reopen|link|unlink|vault|run|prepare|execute|collect|cancel|recover|open|create|write|verify|reserve|finalize|select|refresh|query|save|update|graph|compile|generate|estimate|request|raise|frame|rebase)_[a-z0-9_]+$/;
const ROUTE_OR_FIELD = new Set([...Object.keys(ROUTES), 'frame_flag', 'rebase_choices', 'raise_flag']);
test('every tool a skill names exists, and no skill names a deleted graph, vault, document or agent tool', () => {
  const tools = new Set(TOOLS.map(t => t.name));
  for (const s of SKILLS) {
    const named = [...s.text.matchAll(/`([a-z][a-z0-9_]+)`/g)].map(m => m[1]).filter(n => TOOL_LIKE.test(n) && !Object.keys(ROUTES).includes(n) && !/_(credits|id|key|version|field|hash)$/.test(n));
    for (const n of named) assert.ok(tools.has(n) || PROVIDER_TOOLS.has(n) || STORY_ATOM_TOOLS.includes(n), s.name + ' names `' + n + '`, which is not a tool');
    assert.ok(!/`(graph_node|save_graph|run_graph_batch|read_graph|query_graph|get_chr_window_graph|get_time_window|get_story_node|write_story_node|update_story_node|vault_[a-z_]+|list_documents|read_document|write_document|start_agent_task|plan_board)`/.test(s.text), s.name + ' names a deleted tool');
  }
  for (const n of ROUTE_OR_FIELD) assert.ok(tools.has(n) || ROUTES[n], n);
});

test('skills are substantial and carry no Electron-only commands as instructions', () => {
  for (const s of SKILLS) {
    assert.ok(s.text.length > 2500, s.name + ' is too thin (' + s.text.length + ' characters)');
    assert.ok(!/python -m cli\.morpheus_cli|morpheus-actions`? *\{/.test(s.text), s.name + ' tells the host to run a desktop command');
  }
});

test('the provider skill hands inputs to the service, sends tagged copies and never asks for hand uploads of results', () => {
  const text = skillByName('morpheus_provider_execution').text;
  assert.ok(text.includes('collect_provider_job') && text.includes('TAGGED copy'));
  assert.ok(!/APPROVE (widget|button)/.test(text) && /story_atom_approval/.test(text) && /contextual/.test(text), 'approval is by chat through story_atom_approval, no widget');
  assert.ok(!/A "yes" in chat is not an approval/.test(text),'saved-wave contextual conversation confirmation is supported');
  assert.ok(!/finalize_media_upload|reserve_media_upload/.test(text), 'still routes provider results through hand uploads');
  assert.ok(/Never upload a provider result by hand/.test(text));
  assert.ok(!/ceiling_credits|WAVE_BUDGET_EXCEEDED/.test(text), 'no budget ceiling');
});

// Contract §7 names: generate-references · media-style · media_style_sample (old names stay out).
test('repo renames: generate references and media style; the old names are gone from skills, code and policy', async () => {
  const { readdirSync, readFileSync } = await import('node:fs');
  const { SKILL_NAMES } = await import('../src/core/orchestration-skills.js');
  const { ROUTES } = await import('../src/core/execution/routes.js');
  for (const name of ['morpheus_generate_references', 'morpheus_media_style', 'morpheus_base_references', 'morpheus_state_references']) assert.ok(SKILL_NAMES.includes(name), name);
  const dirs = readdirSync(new URL('../skills/', import.meta.url));
  for (const dir of ['morpheus-generate-references', 'morpheus-media-style', 'morpheus_base_references', 'morpheus_state_references']) assert.ok(dirs.includes(dir), dir);
  assert.ok(!dirs.some(d => /reference.plates/.test(d)));
  assert.equal(ROUTES.media_style_sample, undefined, 'the media style trial is native and free: no paid route');
  const walk = dir => readdirSync(dir, { withFileTypes: true }).flatMap(e => e.isDirectory() ? walk(dir + e.name + '/') : [dir + e.name]);
  const { fileURLToPath } = await import('node:url');
  const root = fileURLToPath(new URL('../', import.meta.url)).replace(/\\/g, '/');
  const files = [...walk(root + 'skills/'), ...walk(root + 'src/')].filter(f => /\.(md|js)$/.test(f));
  const OLD = /reference[-_ ]plates?/i;
  for (const f of files) assert.ok(!OLD.test(readFileSync(f, 'utf8').replace(/skills\/(swap_reference_plate)\//g, '')), f);
});

// AGENTS.md describes the samo media-only role (served by get_agent_policy): no graph workflow, only real tools and skills.
test('AGENTS.md: the media-only role; every tool and skill it names exists; no graph, vault or project workflow', async () => {
  const { readFileSync } = await import('node:fs');
  const { TOOLS } = await import('../src/core/tools/index.js');
  const { SKILL_NAMES } = await import('../src/core/orchestration-skills.js');
  const text = readFileSync(new URL('../AGENTS.md', import.meta.url), 'utf8');
  const named = [...text.matchAll(/`([a-z][a-z0-9_]+)`/g)].map(m => m[1]);
  const tools = new Set(TOOLS.map(t => t.name));
  const known = new Set([...tools, ...SKILL_NAMES, 'story_map', 'narration_script', 'approval_table', 'arrangement', 'video_prompt', 'open_workspace', 'required_media', 'stale_set', 'story_atom_approval', 'present', 'confirm', 'approve', 'status', 'correction', 'style_ref', 'style_reference', 'cover', ...STORY_ATOM_TOOLS]);
  for (const n of named.filter(x => !x.startsWith('story_atom_'))) assert.ok(known.has(n), 'AGENTS.md names ' + n);   // Story Atom's tools are another service's
  for (const t of ['request_wave_approval', 'read_wave', 'prepare_provider_job', 'compose_board_sheets', 'start_assembly', 'read_assembly'])
    assert.ok(named.includes(t), t);
  assert.ok(!/graph_node|save_graph|vault_|morpheus_story_atom|write_story_node|create_project|verify_workspace|six-level|complete_level/.test(text));
  assert.match(text, /Story Atom\*\* owns users, projects, the graph/);
  assert.match(text, /the composed board is the director board; show both/);
  for (const f of ['../AGENTS.md', '../README.md']) assert.ok(!/reference[-_ ]plates?/i.test(readFileSync(new URL(f, import.meta.url), 'utf8')), f);
});

// DESIGN (connector, 2026-10-31): outside hosts are taught the Studio's flow. Graph is one pregraph call; corrections are Graph Notes; no windowing.
test('the outside-host flow is taught in the policy and the orchestrator skill, with no retired wording', () => {
  const policy = readFileSync(new URL('../AGENTS.md', import.meta.url), 'utf8');
  const skill = skillByName('morpheus_workflow_orchestrator').text;
  for (const [name, text] of [['AGENTS.md', policy], ['orchestrator skill', skill]]) {
    for (const needle of ['open_workspace', 'story_atom_start', 'story_atom_pregraph_start', 'story_atom_run', 'story_atom_pregraph_retry', 'story_atom_pregraph_recover', 'RUN_INTERRUPTED',
      'story_atom_graph_note_write', 'story_atom_graph_note_inbox', 'reserve_media_upload', 'finalize_media_upload', 'import_exploration_image', 'request_wave_approval', '25-word time points'])
      assert.ok(text.includes(needle), name + ' misses ' + needle);
    assert.ok(!/Story Atom's forms/.test(text), name + ' still says forms');
    assert.ok(!/story_atom_next|story_atom_submit/.test(text), name + ' teaches the retired window flow');
    assert.ok(!/5 ?s(econds)?.{0,20}time point/i.test(text.replace(/about every 5 seconds/g, '')), name + ' hard-codes the seconds per time point');
  }
});
