import { test } from 'node:test';
import assert from 'node:assert/strict';
import { ROUTES, providerArguments } from '../src/core/execution/plates.js';
import { priceItems, tablePrice } from '../src/core/execution/waves.js';

// Scope: SAMO 04 route selection only. Legacy planner prompts are not certified by these tests.
// Model protocol verified read-only with Higgsfield models_search/models_get on 2026-10-19.
test('SAMO 04 cast turnaround requests the observed Seedream Flash model and landscape output', () => {
  assert.deepEqual(providerArguments(ROUTES.person_base), {
    tool: 'generate_image',
    prompt_field: 'params.prompt',
    arguments: { params: { model: 'seedream_5_0_flash', aspect_ratio: '16:9', resolution: '2k' } },
  });
  // The catalog states width/height are metadata only; never claim these enforce the specified pixel dimensions.
  assert.equal(ROUTES.person_base.args.width, undefined);
  assert.equal(ROUTES.person_base.args.height, undefined);
});

test('SAMO 04 cast identity and state edits keep the landscape sheet layout with the explicit fallback', () => {
  for (const name of ['person_age', 'wardrobe', 'condition']) {
    assert.deepEqual(providerArguments(ROUTES[name]), {
      tool: 'generate_image',
      prompt_field: 'params.prompt',
      arguments: { params: { model: 'nano_banana_2_1', aspect_ratio: '16:9', resolution: '2k' } },
      fallback_arguments: { params: { model: 'gpt_image_2_5', variant: 'flare', aspect_ratio: '16:9', quality: 'medium', resolution: '2k' } },
    }, name);
  }
});

test('SAMO 04 existing edit routes use Nano Banana primary and GPT flare medium fallback', () => {
  for (const [name, ratio] of Object.entries({ prop_mode: '1:1', place_landmark: '16:9', sublocation: '16:9', tour: '21:9', cover_edit: '2:3' })) {
    const planned = providerArguments(ROUTES[name]);
    assert.deepEqual(planned.arguments.params, { model: 'nano_banana_2_1', aspect_ratio: ratio }, name);
    assert.deepEqual(planned.fallback_arguments.params, {
      model: 'gpt_image_2_5', variant: 'flare', aspect_ratio: ratio, quality: 'medium',
    }, name);
  }
});

test('SAMO 04 comic page uses GPT flare high and a portrait Nano Banana fallback', () => {
  const planned = providerArguments(ROUTES.comic_page);
  assert.deepEqual(planned.arguments.params, { model: 'gpt_image_2_5', variant: 'flare', quality: 'high', aspect_ratio: '2:3' });
  assert.deepEqual(planned.fallback_arguments.params, { model: 'nano_banana_2_1', aspect_ratio: '2:3' });
});

test('SAMO 04 video and voiceover requests expose no unsupported alternate paid route', () => {
  for (const [name, mode] of [['clip', 'omni_reference'], ['clip_edit', 'video_edit']]) {
    const planned = providerArguments(ROUTES[name]);
    assert.deepEqual(planned.arguments.params, {
      model: 'seedance_2_5', mode, resolution: '480p', bitrate_mode: 'standard', generate_audio: true,
    });
    assert.equal(Object.hasOwn(planned, 'fallback_arguments'), false, name);
    assert.equal(Object.hasOwn(ROUTES[name], 'fallback'), false, name);
  }
  assert.deepEqual(providerArguments(ROUTES.voiceover, { voice_id: 'approved_voice' }), {
    tool: 'generate_audio',
    prompt_field: 'params.prompt',
    arguments: { params: { model: 'text2speech_v2', variant: 'elevenlabs', voice_type: 'preset', voice_id: 'approved_voice' } },
  });
});

test('SAMO 04 Seedream cast route has the specified deterministic estimate without a provider call', async () => {
  const params = providerArguments(ROUTES.person_base).arguments.params;
  assert.equal(tablePrice(params), 1);
  const quoted = await priceItems({}, [{
    key: 'character_evan_mercer_turnaround',
    tool: 'generate_image',
    model: params.model,
    params,
    fallback_params: null,
  }], { live: false });
  assert.equal(quoted.estimate_credits, 1);
  assert.equal(quoted.items[0].credits, 1);
  assert.equal(quoted.items[0].price_source, 'price_table');
});

test('SAMO quote rejects an unknown model cost instead of approving a zero estimate', async () => {
  const params = { model: 'unpriced_image_model' };
  assert.equal(tablePrice(params), null);
  await assert.rejects(priceItems({}, [{
    key: 'character_evan_mercer_turnaround',
    tool: 'generate_image',
    model: params.model,
    params,
    fallback_params: null,
  }], { live: false }), error => error.message === 'PLAN_REFUSED'
    && error.details.reason.includes('No price for unpriced_image_model')
    && error.details.missing.includes('character_evan_mercer_turnaround'));
});

test('SAMO cast sheet edits quote explicit 2k primary and fallback without widening unrelated edits', async () => {
  for (const name of ['person_age', 'wardrobe', 'condition']) {
    const planned = providerArguments(ROUTES[name]);
    const quoted = await priceItems({}, [{
      key: 'character_evan_mercer_' + name,
      tool: planned.tool,
      model: planned.arguments.params.model,
      params: planned.arguments.params,
      fallback_params: planned.fallback_arguments.params,
    }], { live: false });
    assert.equal(quoted.estimate_credits, 2, name);
    assert.equal(quoted.items[0].credits, 2, name);
    assert.equal(quoted.items[0].fallback_credits, 1, name);
  }
  assert.equal(tablePrice(providerArguments(ROUTES.cover_edit).arguments.params), 1.5);
  assert.equal(tablePrice(providerArguments(ROUTES.cover_edit).fallback_arguments.params), 0.5);
});
