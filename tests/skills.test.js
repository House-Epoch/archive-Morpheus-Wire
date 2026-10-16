import { test } from 'node:test';
import assert from 'node:assert/strict';
import { SKILLS, skillByName } from '../src/core/orchestration-skills.js';
import { ROUTES, VIDEO_RESOLUTION, providerArguments, providerMedias } from '../src/core/execution/plates.js';
import { applyVideoDefaults, promptSchema } from '../src/core/execution/jobs.js';
import { TOOLS } from '../src/core/tools/index.js';

// The live Higgsfield generate_* shape: params is an object (model, prompt, medias, open extras) or a string.
const higgsfield = name => ({ name, inputSchema: { type: 'object', required: ['params'], properties: { context: { type: 'string' }, params: { anyOf: [
  { type: 'object', additionalProperties: {}, required: ['model'], properties: { model: { type: 'string' }, prompt: { type: 'string' }, duration: { type: 'integer' },
    medias: { type: 'array', items: { type: 'object', properties: { role: { type: 'string' }, value: { type: 'string' } }, required: ['value', 'role'] } } } },
  { type: 'string' }] } } } });

const cell = v => v.trim().replace(/^`|`$/g, '');
const parseArgs = text => Object.fromEntries(text.split(',').map(s => s.trim()).filter(Boolean).map(s => s.split('=')).map(([k, v]) => [k, v === 'true' ? true : v === 'false' ? false : v]));

test('the provider skill route table is exactly the code routes', () => {
  const text = skillByName('morpheus_provider_execution').text;
  // The route table's rows: a route name, then its provider tool (the waves table also starts rows with a name).
  const rows = text.split('\n').filter(l => /^\| `[a-z_]+` \| `generate_[a-z]+` \|/.test(l)).map(l => l.split('|').slice(1, -1).map(cell));
  assert.deepEqual(rows.map(r => r[0]).sort(), Object.keys(ROUTES).sort(), 'every route has one row');
  for (const [name, tool, model, args, fallback, fallbackArgs] of rows) {
    const r = ROUTES[name];
    assert.deepEqual([tool, model, parseArgs(args), fallback, parseArgs(fallbackArgs)], [r.tool, r.model, r.args, r.fallback, r.fallback_args], 'route ' + name);
  }
});

test('every video route renders at 480p standard bitrate, fallbacks included', () => {
  for (const name of ['clip', 'clip_edit']) {
    assert.equal(ROUTES[name].args.resolution, VIDEO_RESOLUTION);
    assert.equal(ROUTES[name].args.bitrate_mode, 'standard');
  }
  assert.equal(ROUTES.clip.fallback_args.resolution, VIDEO_RESOLUTION);
  assert.equal(ROUTES.clip_edit.fallback_args.mode, 'std');
  assert.deepEqual(providerArguments(ROUTES.clip, { duration: 12 }), {
    tool: 'generate_video', prompt_field: 'params.prompt',
    arguments: { params: { model: 'seedance_2_5', mode: 'omni_reference', resolution: '480p', bitrate_mode: 'standard', generate_audio: true, duration: 12 } },
    fallback_arguments: { params: { model: 'grok_video_v15', resolution: '480p' } },
  });
  assert.deepEqual(providerMedias(ROUTES.clip_edit, [{ role: 'video', asset_id: 'a' }, { role: 'identity', asset_id: 'b' }]).map(m => m.role), ['video_references', 'image_references']);
});

test('prepare writes nested prompts and holds video to 480p unless the person asked for more', () => {
  const video = higgsfield('generate_video'), image = higgsfield('generate_image'), audio = higgsfield('generate_audio');
  assert.equal(promptSchema(video.inputSchema, 'params.prompt')?.type, 'string');
  assert.equal(promptSchema(video.inputSchema, 'prompt'), null);
  const bare = { params: { model: 'seedance_2_5', prompt: 'p' } };
  assert.equal(applyVideoDefaults(video, bare, 'params.prompt').params.resolution, '480p');
  assert.equal(bare.params.resolution, undefined, 'the caller\'s arguments are not changed');
  assert.equal(applyVideoDefaults(video, { params: { model: 'seedance_2_5', resolution: '480p' } }, 'params.prompt').params.resolution, '480p');
  assert.throws(() => applyVideoDefaults(video, { params: { model: 'seedance_2_5', resolution: '1080p' } }, 'params.prompt'), /video_resolution_above_default/);
  assert.throws(() => applyVideoDefaults(video, { params: { model: 'seedance_2_5', bitrate_mode: 'high' } }, 'params.prompt'), /video_resolution_above_default/);
  assert.equal(applyVideoDefaults(video, { params: { model: 'seedance_2_5', resolution: '1080p' } }, 'params.prompt', { allowAbove: true }).params.resolution, '1080p');
  assert.equal(applyVideoDefaults(video, { params: { model: 'kling_video_edit' } }, 'params.prompt').params.mode, 'std');
  assert.equal(applyVideoDefaults(video, { params: { model: 'kling_video_edit' } }, 'params.prompt').params.resolution, undefined);
  assert.throws(() => applyVideoDefaults(video, { params: { model: 'kling_video_edit', mode: 'pro' } }, 'params.prompt'), /video_resolution_above_default/);
  assert.deepEqual(applyVideoDefaults(image, { params: { model: 'gpt_image_2_5', resolution: '4k' } }, 'params.prompt'), { params: { model: 'gpt_image_2_5', resolution: '4k' } });
  assert.deepEqual(applyVideoDefaults(audio, { params: { model: 'text2speech_v2' } }, 'params.prompt'), { params: { model: 'text2speech_v2' } });
  // A video model named through a tool without "video" in its name is still held to 480p.
  assert.equal(applyVideoDefaults(higgsfield('generate'), { params: { model: 'seedance_2_5' } }, 'params.prompt').params.resolution, '480p');
  // A closed schema that has no resolution is left alone rather than sent an argument it would reject.
  const closed = { name: 'runway_video', inputSchema: { type: 'object', additionalProperties: false, properties: { prompt: { type: 'string' } } } };
  assert.deepEqual(applyVideoDefaults(closed, { prompt: 'p' }, 'prompt'), { prompt: 'p' });
});

// Names that read like a tool call in a skill must be a Morpheus tool or a named provider tool.
const PROVIDER_TOOLS = new Set(['generate_image', 'generate_video', 'generate_audio', 'media_import_url', 'list_voices']);
const TOOL_LIKE = /^(get|list|read|plan|set|complete|reopen|link|unlink|vault|run|prepare|execute|collect|cancel|recover|open|create|write|verify|reserve|finalize|select|refresh|query|save|update|graph|compile|generate)_[a-z0-9_]+$/;
test('every tool a skill names exists', () => {
  const tools = new Set(TOOLS.map(t => t.name));
  for (const s of SKILLS) {
    const named = [...s.text.matchAll(/`([a-z][a-z0-9_]+)`/g)].map(m => m[1]).filter(n => TOOL_LIKE.test(n));
    for (const n of named) assert.ok(tools.has(n) || PROVIDER_TOOLS.has(n), s.name + ' names `' + n + '`, which is not a tool');
  }
});

test('skills are substantial and carry no Electron-only commands as instructions', () => {
  for (const s of SKILLS) {
    assert.ok(s.text.length > 2500, s.name + ' is too thin (' + s.text.length + ' characters)');
    assert.ok(!/python -m cli\.morpheus_cli|morpheus-actions`? *\{/.test(s.text), s.name + ' tells the host to run a desktop command');
  }
});

test('the provider skill hands inputs to the service and never asks for hand uploads of results', () => {
  const text = skillByName('morpheus_provider_execution').text;
  assert.ok(text.includes('`inputs` = `prepare.medias`') && text.includes('collect_provider_job'));
  assert.ok(!/Stop and report which input is missing/.test(text), 'still stops on missing provider media ids');
  assert.ok(!/finalize_media_upload|reserve_media_upload/.test(text), 'still routes provider results through hand uploads');
  assert.ok(/Never upload a provider result by hand/.test(text));
});
