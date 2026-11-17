/**
 * Higgsfield-only ModelRegistry for Morpheus Wire v2 (Goal 9 / D-20261117).
 * Replicate fallback is retired; all image, video, and voice generation routes
 * strictly through Higgsfield using the user's BYO API key or connector.
 */

export const RETIRED_PROVIDERS = Object.freeze(['replicate']);

export const ModelRegistry = Object.freeze({
  provider: 'higgsfield',
  retiredProviders: RETIRED_PROVIDERS,
  models: Object.freeze({
    image: Object.freeze({
      kind: 'image',
      provider: 'higgsfield',
      modelId: 'nano_banana_2_1',
      displayName: 'Nano Banana 2.1',
      defaultResolution: '4K',
      supportedAspectRatios: Object.freeze(['2:3', '16:9', '9:16', '1:1']),
      capabilities: Object.freeze([
        'style_sheet',
        'identity',
        'character_sheet',
        'state_reference',
        'prop_identity',
        'location_reference',
        'storyboard_frame',
        'comic_page_native',
      ]),
      retiredFallbacks: RETIRED_PROVIDERS,
    }),
    video: Object.freeze({
      kind: 'video',
      provider: 'higgsfield',
      modelId: 'seedance_2_5',
      displayName: 'Seedance 2.5',
      capabilities: Object.freeze([
        'previs_video_guided',
        'storyboard_guided',
        'reference_guided',
        'audio_references',
        'tail_extension',
      ]),
      retiredFallbacks: RETIRED_PROVIDERS,
    }),
    tts: Object.freeze({
      kind: 'tts',
      provider: 'higgsfield',
      modelId: 'text2speech_v2',
      displayName: 'Text2Speech v2',
      capabilities: Object.freeze([
        'generate_audio_first',
        'voice_line',
        'dialogue_anchor',
      ]),
      retiredFallbacks: RETIRED_PROVIDERS,
    }),
  }),
});

export const ALLOWED_MODEL_IDS = Object.freeze([
  ModelRegistry.models.image.modelId,
  ModelRegistry.models.video.modelId,
  ModelRegistry.models.tts.modelId,
]);

/**
 * Resolves the single pinned Higgsfield model specification for a generation kind.
 * @param {'image' | 'video' | 'tts'} kind
 */
export function resolveModelForKind(kind) {
  const spec = ModelRegistry.models[kind];
  if (!spec) {
    throw new RangeError(`Unsupported generation kind "${kind}"; expected image | video | tts`);
  }
  return spec;
}

/**
 * Validates that a model selection obeys the Higgsfield-only ModelRegistry
 * and rejects retired providers (e.g., Replicate) or unpinned models.
 * @param {{ provider?: string, modelId?: string, kind?: 'image' | 'video' | 'tts' }} selection
 * @returns {{ valid: boolean, code?: string, detail?: string, spec?: unknown }}
 */
export function validateModelSelection(selection) {
  if (!selection || typeof selection !== 'object') {
    return { valid: false, code: 'invalid_model_selection', detail: 'Model selection must be an object' };
  }
  const provider = String(selection.provider ?? '').toLowerCase();
  if (RETIRED_PROVIDERS.includes(provider)) {
    return {
      valid: false,
      code: 'retired_provider_replicate',
      detail: `Provider "${selection.provider}" is retired; all generation runs through higgsfield`,
    };
  }
  if (provider !== 'higgsfield') {
    return {
      valid: false,
      code: 'unsupported_provider',
      detail: `Provider "${selection.provider}" is not supported; expected "higgsfield"`,
    };
  }
  const byId = Object.values(ModelRegistry.models).find((m) => m.modelId === selection.modelId);
  if (!byId) {
    return {
      valid: false,
      code: 'unsupported_model',
      detail: `Model "${selection.modelId}" is not in Higgsfield ModelRegistry (${ALLOWED_MODEL_IDS.join(', ')})`,
    };
  }
  if (selection.kind && byId.kind !== selection.kind) {
    return {
      valid: false,
      code: 'model_kind_mismatch',
      detail: `Model "${selection.modelId}" has kind "${byId.kind}", expected "${selection.kind}"`,
    };
  }
  return { valid: true, spec: byId };
}
