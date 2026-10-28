// The route table (docs/samo 04 + 12 MEDIA WIRING, DECIDED · MODEL ROUTES): which model makes which generation, at what
// shape, and its route-table price. Deterministic config, no agent judgement. Route names are the required_media slots
// Story Atom sends (01 §3: required_media(workspace_id) → [{node, slot, kind}]).
//   Seedream 5 Flash      cast turnaround (EDIT of the template: image 1 template, image 2 style, optional image 3 photo; 1 credit) + prop grid (text-only, 1 credit)
//                         + location step 1 draft (text only, or image 1 = the picked exploration picture of the place; 1 credit)
//   Nano Banana 2.1       every EDIT and MULTI-INGREDIENT image (1.5); GPT Image 2.5 flare high is its fallback
//   GPT Image 2.5 flare   comic pages only (high, 2:3); Nano Banana 2.1 is its fallback
//   Seedance 2.5          clips: omni_reference, 480p, native audio, at most 30 s
//   text2speech_v2        voiceover (Higgsfield, ElevenLabs engine)
import { coded } from '../prompts/route-prompts.js';

export const SEEDREAM = 'seedream_5_flash', NANO = 'nano_banana_2_1', GPT = 'gpt_image_2_5', SEEDANCE = 'seedance_2_5', SPEECH = 'text2speech_v2';
// GPT Image 2.5 on the OpenAI API (execution/openai-images.js), low quality: the cast sheet cells.
export const OPENAI_GPT = 'gpt_image_2_5_openai';
export const VIDEO_RESOLUTION = '480p';
export const CLIP_MAX_SECONDS = 30, SECONDS_PER_TIME_POINT = 5, EXTEND_TAIL_SECONDS = 3;

const IMAGE = { tool: 'generate_image', media_role: 'image_references' };
// ratio 'workspace' = the person's chosen shape for the workspace: no aspect_ratio is written here, prepare fills it in.
const aspectArgs = ratio => (ratio === 'workspace' ? {} : { aspect_ratio: ratio });
const text = (ratio, extra = {}) => ({ ...IMAGE, model: SEEDREAM, args: aspectArgs(ratio), fallback: null, ...extra });
// Nik 2026-10-18: Nano Banana 2.1 for every edit / multi-ingredient image, even at 1.5 vs GPT medium.
const edit = (ratio, extra = {}) => ({ ...IMAGE, model: NANO, args: aspectArgs(ratio), fallback: GPT, fallback_args: { variant: 'flare', quality: 'high', ...aspectArgs(ratio) },
  ...(ratio === 'workspace' ? { aspect: 'workspace' } : {}), ...extra });
// Source sizes (Figma 413:2401): cast/location views 16:9 2048×1152, icon and prop 1:1 2048×2048. Recorded as `size` on the
// route; the provider tool takes aspect_ratio, not a pixel size, so `size` is not sent with the job.
const LANDSCAPE = '2048x1152', SQUARE = '2048x2048';
const CLIP_ARGS = { mode: 'omni_reference', resolution: VIDEO_RESOLUTION, bitrate_mode: 'standard', generate_audio: true };

// wave: which generation wave counts the slot. max_jobs: jobs one approved item may run (the image's one automatic retry
// after a failed check, 03 §7; the clip's one automatic dialogue extension, 03 dialogue overrun recovery).
export const ROUTES = Object.freeze({
  // Round 2 (Nik): an EDIT call on the service template; the inputs are set in prepareProviderJob (orderPresetInputs).
  cast_turnaround: text('16:9', { wave: 'references', size: '2048x1152', max_jobs: 2 }),
  // CAST SHEET BY CELLS (EJ 2026-10-26): the wave's cast sheet. Seven low-quality OpenAI pictures, one per cell of the cast guide, run
  // by code (compose/cast-cells.js), not a provider job; priced per picture (cells x the table price, EJ: 0.1 credit each).
  cast_cells: { code: 'cast_cells', model: OPENAI_GPT, args: { quality: 'low' }, cells: 7, fallback: null, wave: 'references', size: '2048x1152', max_jobs: 2 },
  // Prop base (round 2, Nik): text only, Seedream 5 Flash, 1:1. No template, no style image; the STYLE LINE is text.
  prop_base: { ...IMAGE, model: SEEDREAM, args: aspectArgs('1:1'), fallback: null, wave: 'references', size: SQUARE, max_jobs: 2 },
  // Prop state grid (round 2): an EDIT of the base, which is the ONLY image input. Seedream 5 Flash, 1 credit.
  // aspect 'grid': the canvas is the ratio of cols × rows for the cell count (propGridShape), set at prepare.
  prop_grid: { ...IMAGE, model: SEEDREAM, args: {}, fallback: null, aspect: 'grid', wave: 'references', size: SQUARE, max_jobs: 2 },
  identity_variant: edit('16:9', { wave: 'references', max_jobs: 2 }),
  cast_state: edit('16:9', { wave: 'references', max_jobs: 2 }),
  person_age: edit('16:9', { wave: 'references', max_jobs: 2 }),
  wardrobe: edit('16:9', { wave: 'references', max_jobs: 2 }),
  condition: edit('16:9', { wave: 'references', max_jobs: 2 }),
  // Lead ruling (8.6): prop STATES are made only through the prop state grid (prop_grid, Seedream 5 Flash). A single per-state
  // job is refused by routeOf (prop_state_via_grid); the entry stays so the table names the refused route.
  prop_mode: { ...edit('1:1', { wave: null, size: SQUARE, max_jobs: 2 }), refused: 'prop_state_via_grid' },
  // Step 1 of a location: dollhouse top-down draft, Seedream 5 Flash, 1 credit (round 2 locked routes; the earlier Nano Banana draft
  // is superseded). Text only, unless the person picked an exploration picture of the place: then it is image 1 (the optional
  // step exploration, jobs.js). Steps 2 and 3 are Nano Banana 2.1 edits.
  location_draft: { tool: 'generate_image', model: SEEDREAM, args: { aspect_ratio: '16:9' }, fallback: null, media_role: 'image_references',
    wave: 'references', size: LANDSCAPE, max_jobs: 2 },
  location_icon: edit('1:1', { wave: 'references', size: SQUARE, max_jobs: 2 }),
  location_final: edit('16:9', { wave: 'references', size: LANDSCAPE, max_jobs: 2 }),
  location_state: edit('16:9', { wave: 'references', size: LANDSCAPE, max_jobs: 2 }),
  place_landmark: edit('16:9', { wave: 'references', max_jobs: 2 }),
  // A sub-location has no top-down of its own: only its step 2 perspective (1:1, the icon shape), an edit of the parent's
  // step 1 draft (INFERRED: the step 2 shape of the spec applies to the sub-location too).
  sublocation: edit('1:1', { wave: 'references', size: SQUARE, max_jobs: 2 }),
  tour: edit('21:9', { wave: 'references', max_jobs: 2 }),
  style_transfer: edit('16:9', { wave: 'references', max_jobs: 2 }),
  // One 21:9 generation per board, 3024×1296, then dissected into six frames (04 Storyboard).
  storyboard: edit('21:9', { wave: 'storyboards', size: '3024x1296', args: { aspect_ratio: '21:9', resolution: '4k', quality: 'high', thinking: 'high' }, fallback_args: { variant: 'flare', quality: 'high', aspect_ratio: '21:9' }, max_jobs: 2 }),
  // A regenerate press or a frame edit is its own approval (01 §1); never counted in a wave. Single frames take the
  // workspace's chosen aspect (aspect: 'workspace'), not a fixed 16:9. Storyboards keep their 21:9 template.
  frame_edit: edit('workspace', { wave: null, max_jobs: 1 }),
  frame_regenerate: edit('workspace', { wave: null, max_jobs: 1 }),
  comic_page: { ...IMAGE, wave: 'output', model: GPT, args: { variant: 'flare', quality: 'high', resolution: '2k', aspect_ratio: '2:3' }, fallback: NANO, fallback_args: { aspect_ratio: '2:3' }, max_jobs: 2 },
  clip: { tool: 'generate_video', media_role: 'image_references', wave: 'output', model: SEEDANCE, args: CLIP_ARGS, fallback: null, max_jobs: 2, per_second: true },
  // The one automatic dialogue extension: the clip's last seconds as the input video, the clip's matching settings.
  clip_extend: { tool: 'generate_video', media_role: 'image_references', video_role: 'video_references', wave: null, model: SEEDANCE,
    args: { ...CLIP_ARGS, mode: 'video_edit' }, fallback: null, max_jobs: 1, per_second: true },
  voiceover: { tool: 'generate_audio', wave: 'output', model: SPEECH, args: { variant: 'elevenlabs', voice_type: 'preset' }, fallback: null, max_jobs: 1 },
});
// NOT READY YET (EJ 2026-10-27): routes with no built-in prompt that the first end-to-end test (graph, style, cast, one location,
// six storyboard frames) does not use. They stay in the table (prices, history), but the agent cannot start them: a wave leaves
// them out (unrouted, route_not_ready), prepare_provider_job refuses them, and a frame redo is refused. Their prompts come later.
// The list is the server's setting (config.js routesNotReady, env ROUTES_NOT_READY): this default unless the env names others; the
// test stack sets it empty so the job machinery these routes share stays tested.
export const ROUTES_NOT_READY = Object.freeze(new Set(['cast_state', 'person_age', 'wardrobe', 'condition', 'frame_edit', 'frame_regenerate', 'comic_page', 'clip', 'clip_extend']));
export const notReadyOf = ctx => ctx?.config?.routesNotReady ?? new Set();
export const routeNotReady = name => Object.assign(Error('route_not_ready'), { status: 409, category: 'invalid_input', details: { reason: 'route_not_ready', route: name } });
export function assertRouteReady(ctx, name) { if (notReadyOf(ctx).has(name)) throw routeNotReady(name); }
export const VIDEO_MODELS = new Set([SEEDANCE]);
export const routeOf = name => {
  const route = ROUTES[name] || null;
  if (route?.refused) throw coded(route.refused, { route: name });
  return route;
};

// Route-table prices in Higgsfield credits (01 rule 12: the only cost shown, at APPROVE; no ledger, no ceiling).
export const PRICE_TABLE = Object.freeze({
  checked: '2026-10-19',
  entries: [
    { model: SEEDREAM, credits: 1 },
    { model: NANO, match: { resolution: '4k' }, credits: 3 },
    { model: NANO, match: { resolution: '2k' }, credits: 2 },
    { model: NANO, credits: 1.5 },
    { model: GPT, match: { quality: 'high', resolution: '4k' }, credits: 4.25 },
    { model: GPT, match: { quality: 'high', resolution: '2k' }, credits: 2.75 },
    { model: GPT, match: { quality: 'high' }, credits: 2.75 },
    { model: GPT, match: { quality: 'medium' }, credits: 0.5 },
  // EJ 2026-10-26: one low-quality OpenAI picture (about $0.006 at cost).
  { model: OPENAI_GPT, match: { quality: 'low' }, credits: 0.1 },
    { model: SEEDANCE, match: { mode: 'omni_reference', resolution: '480p' }, per_second: 3 },
    { model: SEEDANCE, match: { mode: 'video_edit', resolution: '480p' }, per_second: 3 },
    { model: SPEECH, credits: 0.15 },
  ],
});
const round2 = n => Math.round(n * 100) / 100;
export function tablePrice(params, seconds = null) {
  const e = PRICE_TABLE.entries.find(x => x.model === params.model && Object.entries(x.match || {}).every(([k, v]) => params[k] === v));
  if (!e) return null;
  return e.per_second ? (seconds ? round2(e.per_second * seconds) : null) : e.credits;
}
// A clip lasts 5 s per time point (25 words = 1 time point = 5 s, hard rule), at most 30 s. Unknown length prices the maximum.
export const clipSeconds = timePoints => Math.min(CLIP_MAX_SECONDS, Math.max(SECONDS_PER_TIME_POINT, (timePoints || 0) * SECONDS_PER_TIME_POINT || CLIP_MAX_SECONDS));

// The provider arguments for a route: { params: { model, ...route args } }, the prompt at params.prompt.
export function providerArguments(name, extra = {}, { fallback = false } = {}) {
  const r = routeOf(name);
  if (!r) return null;
  if (fallback && !r.fallback) return null;
  return { tool: r.tool, prompt_field: 'params.prompt', arguments: { params: fallback ? { model: r.fallback, ...r.fallback_args, ...extra } : { model: r.model, ...r.args, ...extra } } };
}

// Cheaper Nano Banana 2.1 provider selector (Nik 2026-10-27, D-20261027-046 & D-20261027-049):
// - 4K grids ($0.099 / 3.0 credits vs Replicate $0.136+): Higgsfield API nano_banana_2_1
// - 2K resolution ($0.066 / 2.0 credits tie): Higgsfield API nano_banana_2_1
// - 1K multi-image edits (with image_references): Higgsfield API nano_banana_2_1 ($0.0495 / 1.5 credits)
// - 1K single-image text-only upgrade (no reference images): Replicate google/nano-banana-2.1 ($0.034 vs $0.0495)
export function selectNanoBananaProvider({ resolution = '1k', hasReferenceImages = false } = {}) {
  const res = String(resolution || '1k').toLowerCase();
  if (res === '4k' || res === '2k' || hasReferenceImages) {
    return { provider: 'higgsfield', model: NANO, resolution: res };
  }
  return { provider: 'replicate', model: 'google/nano-banana-2.1', resolution: '1k' };
}
