// The route table (docs/samo 04 + 12 MEDIA WIRING, DECIDED · MODEL ROUTES): which model makes which generation, at what
// shape, and its route-table price. Deterministic config, no agent judgement. Route names are the required_media slots
// Story Atom sends (01 §3: required_media(workspace_id) → [{node, slot, kind}]).
//   Nano Banana 2.1       EVERY image (Nik 2026-10-29 22:45 MST: everything except exploration): on the person's Higgsfield when that is the
//                         provider (owner 2026-11-11), else on the Wallet's Replicate google/nano-banana-2.1 with grounding (replicate-images.js); thinking_level high: cast turnaround
//                         (EDIT of the template: image 1 template, image 2 style, optional image 3 photo), prop base and grid, location
//                         draft, every edit and multi-ingredient image, storyboards and comic pages (1.5 / 2k 2 / 4k 3 credits).
//                         GPT Image 2.5 flare high stays the fallback where one was set. Seedream 5 Flash is no longer routed.
//   Seedance 2.5          clips: omni_reference, 720p by default (CLIP_RESOLUTION), native audio, at most 30 s (4 time points x 8 s = 32 s, capped at Seedance's 30 s)
//   text2speech_v2        voiceover (Higgsfield, ElevenLabs engine)
import { coded } from '../prompts/route-prompts.js';

export const SEEDREAM = 'seedream_5_flash', NANO = 'nano_banana_2_1', GPT = 'gpt_image_2_5', SEEDANCE = 'seedance_2_5', SPEECH = 'text2speech_v2';
// GPT Image 2.5 on the OpenAI API (execution/openai-images.js), low quality: the cast sheet cells.
export const OPENAI_GPT = 'gpt_image_2_5_openai';
export const ZIMAGE = 'zimage_turbo'; // key spelled joined: the separated spelling is a swept old model name (tests/skills.test.js)
// THE MODEL REGISTRY (Phase 8, 2026-11-10): the single record of every generation model the stack routes or runs -
// its provider-side ids and its reference-priority order as DATA. Adapters read their provider id from here and
// carry no model literals of their own. ref_priority names the five reference jobs (plan principle 9: character =
// identity, location = the place's look, previs = space and camera, outline = composition and pose, previous_frame
// = continuity with the accepted frame before) in the order this model should receive them when a job's inputs
// are assembled; the prepare layer's declared input orders follow it, and the flagship routes (board_frame, clip)
// carry the same order on the route entry itself.
export const REF_JOBS = Object.freeze(['character', 'location', 'previs', 'outline', 'previous_frame']);
export const MODELS = Object.freeze({
  [NANO]: { label: 'Nano Banana 2.1', providers: { higgsfield: 'nano_banana_2_1', replicate: 'google/nano-banana-2.1' }, ref_priority: ['previs', 'character', 'location', 'previous_frame', 'outline'] },
  [GPT]: { label: 'GPT Image 2.5', providers: { higgsfield: 'gpt_image_2_5' }, ref_priority: ['character', 'location', 'previs', 'outline', 'previous_frame'] },
  [OPENAI_GPT]: { label: 'GPT Image 2.5 (OpenAI API)', providers: { openai: 'gpt-image-2.5-flare' }, ref_priority: ['character', 'location', 'previs', 'outline', 'previous_frame'] },
  [SEEDANCE]: { label: 'Seedance 2.5', providers: { higgsfield: 'seedance_2_5', higgsfield_endpoint: 'bytedance/seedance-2.5/reference-to-video', replicate: 'bytedance/seedance-2.5' }, ref_priority: ['previs', 'location', 'character', 'previous_frame', 'outline'] },
  [SEEDREAM]: { label: 'Seedream 5 Flash (unrouted legacy)', providers: { higgsfield: 'seedream_5_flash' }, ref_priority: ['character', 'location', 'previs', 'outline', 'previous_frame'] },
  [ZIMAGE]: { label: 'Z-Image Turbo', providers: { higgsfield: 'z_image', replicate: 'prunaai/z-image-turbo' }, ref_priority: ['location', 'character', 'previs', 'outline', 'previous_frame'] },
  [SPEECH]: { label: 'ElevenLabs TTS (Higgsfield text2speech_v2)', providers: { higgsfield: 'text2speech_v2' }, ref_priority: [] },
});
// What the person's Higgsfield account takes for the two picture models (owner ruling 2026-11-11: with Higgsfield as the provider, Nano Banana
// and Z-Image run there). From Higgsfield models_explore list (type image), read 2026-11-11: nano_banana_2_1 takes medias role image_references
// (no count limit stated), resolution, thinking_level and the ratios below; its Z-Image entry (Tongyi-MAI) takes a prompt and aspect_ratio only,
// no medias, no width or height. A shape outside these stays on the hosted route with a warning (jobs.js, compose/higgsfield-picture.js).
export const HIGGSFIELD_IMAGE = Object.freeze({
  [NANO]: { id: 'nano_banana_2_1', medias: true, aspects: Object.freeze(['auto', '1:1', '3:2', '2:3', '4:3', '3:4', '4:5', '5:4', '9:16', '16:9', '21:9', '4:1', '1:4', '8:1', '1:8']) },
  [ZIMAGE]: { id: 'z_image', medias: false, aspects: Object.freeze(['1:1', '4:3', '3:4', '16:9', '9:16']) },
});
// Why Higgsfield cannot take this shape (a plain sentence), or null when it can.
export function higgsfieldGap(model, { aspect_ratio, inputs = 0 } = {}) {
  const caps = HIGGSFIELD_IMAGE[model];
  if (!caps) return 'Higgsfield does not offer ' + (MODELS[model]?.label ?? model) + '.';
  if (inputs && !caps.medias) return 'Higgsfield ' + caps.id + ' takes no input pictures.';
  if (aspect_ratio && !caps.aspects.includes(aspect_ratio)) return 'Higgsfield ' + caps.id + ' has no ' + aspect_ratio + ' shape.';
  return null;
}
export const modelOf = key => MODELS[key] || null;
export const providerModelId = (key, provider) => MODELS[key]?.providers?.[provider] ?? null;
export const VIDEO_RESOLUTION = '720p';
// The clip resolution the configuration chose (config.js CLIP_RESOLUTION, applied at boot by app.js setClipResolution). The clip routes read it
// through getters, so the wave's route-table price and the prepared arguments follow the same value. A resolution with no PRICE_TABLE entry
// is priced as unknown (cost_info.known false) and never refused (owner decision 2026-11-09). Default: VIDEO_RESOLUTION (720p).
let clipResolution = VIDEO_RESOLUTION;
export const clipResolutionOf = () => clipResolution;
export function setClipResolution(value) { clipResolution = value ?? VIDEO_RESOLUTION; }
// 1 time point (25-token window) = 8 s. A board is the unit a clip is made from; its storyboard frames are generated one at a time,
// one per time point, and a board holds 1 to 6 frames (owner decision 2026-11-11: no fixed 4-cell size). BOARD_MAX_FRAMES is the
// structural cap; DEFAULT_BOARD_FRAMES is only how many consecutive time points plan_boards groups when nobody chose a size.
export const SECONDS_PER_TIME_POINT = 8, EXTEND_TAIL_SECONDS = 3;
export const BOARD_MIN_FRAMES = 1, BOARD_MAX_FRAMES = 6, DEFAULT_BOARD_FRAMES = 4;
// Seedance's documented provider limit is 30 s: a longer board is one clip of 30 s with its time windows scaled to fit; boards are never split.
export const SEEDANCE_MAX_SECONDS = 30;
export const CLIP_MAX_SECONDS = Math.min(BOARD_MAX_FRAMES * SECONDS_PER_TIME_POINT, SEEDANCE_MAX_SECONDS);
export const WORKSPACE_RATIOS = Object.freeze(['16:9', '9:16', '1:1', '4:5', '2:3', '3:2', '21:9', '4:3', '3:4']);
export const SEEDANCE_ASPECTS = Object.freeze(['16:9', '4:3', '1:1', '3:4', '9:16', '21:9']);
export const CLIP_ASPECT_VERSION = 1;
export function workspaceAspectOf(boardInputs) {
  if (boardInputs?.workspace_aspect_ratio_supported !== true) {
    throw coded('workspace_aspect_unavailable', { reason: 'workspace_aspect_capability_unavailable' }, 409);
  }
  if (!Object.hasOwn(boardInputs, 'workspace_aspect_ratio')) {
    throw coded('workspace_aspect_unavailable', { reason: 'workspace_aspect_value_missing' }, 409);
  }
  const ratio = boardInputs.workspace_aspect_ratio;
  if (typeof ratio !== 'string' || !WORKSPACE_RATIOS.includes(ratio)) {
    throw coded('workspace_aspect_invalid', { ratio: ratio ?? null }, 409);
  }
  return ratio;
}

const IMAGE = { tool: 'generate_image', media_role: 'image_references' };
// ratio 'workspace' = the person's chosen shape for the workspace: no aspect_ratio is written here, prepare fills it in.
const aspectArgs = ratio => (ratio === 'workspace' ? {} : { aspect_ratio: ratio });
// Nik 2026-10-29 22:45 MST: Nano Banana 2.1, high thinking, medium quality; 2026-10-30: "1k high thinking". Higgsfield's
// nano_banana_2_1 takes thinking_level (minimal | medium | high, default medium) and resolution (1k | 2k | 4k, default 1k); it has
// NO quality field and no `thinking` field (Higgsfield models_explore, checked 2026-10-29). Replicate's google/nano-banana-2.1 (Nik
// 2026-10-31, replicate-images.js) takes resolution 1K | 2K | 4K and no thinking level.
// Nik 2026-10-31 RESOLUTION: 1k for every image route by default; character reference sheets (the cast turnaround and its edits) 2k;
// storyboards 2k.
export const NANO_ARGS = Object.freeze({ thinking_level: 'high', resolution: '1k' });
const SHEET = { resolution: '2k' };
const nanoArgs = (ratio, extra = {}) => ({ ...NANO_ARGS, ...aspectArgs(ratio), ...extra });
// A text-only (or single-input) Nano Banana 2.1 image with no fallback: the routes that were Seedream 5 Flash until 2026-10-29.
// args: route arguments over the Nano defaults (a 2k sheet).
const text = (ratio, extra = {}, args = {}) => ({ ...IMAGE, model: NANO, args: nanoArgs(ratio, args), fallback: null, ...extra });
// Nik 2026-10-18: Nano Banana 2.1 for every edit / multi-ingredient image, even at 1.5 vs GPT medium.
const edit = (ratio, extra = {}, args = {}) => ({ ...IMAGE, model: NANO, args: nanoArgs(ratio, args), fallback: GPT, fallback_args: { variant: 'flare', quality: 'high', ...aspectArgs(ratio) },
  ...(ratio === 'workspace' ? { aspect: 'workspace' } : {}), ...extra });
// Source sizes (Figma 413:2401): cast/location views 16:9 2048×1152, icon and prop 1:1 2048×2048. Recorded as `size` on the
// route; the provider tool takes aspect_ratio, not a pixel size, so `size` is not sent with the job.
const LANDSCAPE = '2048x1152', SQUARE = '2048x2048';
const clipArgs = mode => ({ mode, bitrate_mode: 'standard', generate_audio: true, get resolution() { return clipResolution; } });

// wave: which generation wave counts the slot. max_jobs leaves room for one image retry prepared manually after confirmed failure;
// the clip's one automatic dialogue extension remains (03 dialogue overrun recovery).
export const ROUTES = Object.freeze({
  // Round 2 (Nik): an EDIT call on the service template; the inputs are set in prepareProviderJob (orderPresetInputs).
  cast_turnaround: text('16:9', { wave: 'references', size: '2048x1152', max_jobs: 2 }, SHEET),
  // CAST SHEET BY CELLS (EJ 2026-10-26): seven low-quality OpenAI pictures, one per cell of the cast guide, run by code
  // (compose/cast-cells.js), not a provider job; priced per picture (cells x the table price, EJ: 0.1 credit each). Since Nik's
  // 2026-10-29 Nano Banana rule a wave no longer picks it (waves.js): the cast sheet is cast_turnaround again. Kept for its history.
  cast_cells: { code: 'cast_cells', model: OPENAI_GPT, args: { quality: 'low' }, cells: 7, fallback: null, wave: 'references', size: '2048x1152', max_jobs: 2 },
  // Prop base (round 2, Nik): text only, 1:1. No template, no style image; the STYLE LINE is text.
  prop_base: text('1:1', { wave: 'references', size: SQUARE, max_jobs: 2 }),
  // Prop state grid (round 2): an EDIT of the base, which is the ONLY image input.
  // aspect 'grid': the canvas is the ratio of cols × rows for the cell count (propGridShape), set at prepare.
  prop_grid: text('workspace', { aspect: 'grid', wave: 'references', size: SQUARE, max_jobs: 2 }),
  identity_variant: edit('16:9', { wave: 'references', max_jobs: 2 }, SHEET),
  cast_state: edit('16:9', { wave: 'references', max_jobs: 2 }, SHEET),
  person_age: edit('16:9', { wave: 'references', max_jobs: 2 }, SHEET),
  wardrobe: edit('16:9', { wave: 'references', max_jobs: 2 }, SHEET),
  condition: edit('16:9', { wave: 'references', max_jobs: 2 }, SHEET),
  // Lead ruling (8.6): prop STATES are made only through the prop state grid (prop_grid). A single per-state
  // job is refused by routeOf (prop_state_via_grid); the entry stays so the table names the refused route.
  prop_mode: { ...edit('1:1', { wave: null, size: SQUARE, max_jobs: 2 }), refused: 'prop_state_via_grid' },
  // Step 1 of a location: dollhouse top-down draft (Seedream 5 Flash in round 2; Nano Banana 2.1 since 2026-10-29). Text only,
  // unless the person picked an exploration picture of the place: then it is image 1 (the optional step exploration, jobs.js).
  // Steps 2 and 3 are Nano Banana 2.1 edits.
  location_draft: text('16:9', { wave: 'references', size: LANDSCAPE, max_jobs: 2 }),
  location_icon: edit('1:1', { wave: 'references', size: SQUARE, max_jobs: 2 }),
  location_final: edit('16:9', { wave: 'references', size: LANDSCAPE, max_jobs: 2 }),
  location_state: edit('16:9', { wave: 'references', size: LANDSCAPE, max_jobs: 2 }),
  place_landmark: edit('16:9', { wave: 'references', max_jobs: 2 }),
  // A sub-location has no top-down of its own: only its step 2 perspective (1:1, the icon shape), an edit of the parent's
  // step 1 draft (INFERRED: the step 2 shape of the spec applies to the sub-location too).
  sublocation: edit('1:1', { wave: 'references', size: SQUARE, max_jobs: 2 }),
  tour: edit('21:9', { wave: 'references', max_jobs: 2 }),
  style_transfer: edit('16:9', { wave: 'references', max_jobs: 2 }),
  // The Studio's image card (Nik 2026-10-30: "the image isnt free"; "we dont peg it as free we just arent charging right now"):
  // one open-prompt picture, a normal paid job on the person's own Higgsfield account at its table price, approved only by their
  // Approve press on the card (POST /internal/job_approve). Never in a wave. No fallback, so the Nano Banana price the card shows
  // is the price; any workspace ratio, or the model's own when the card sends none.
  studio_image: text('workspace', { aspect: 'workspace', wave: null, max_jobs: 1 }),
  // A cast picture edit from the Studio's character card (Nik 2026-10-30, option A: "1.a."): one Nano Banana 2.1 edit at 1:1, 1k, high
  // thinking on the person's own Higgsfield account, image 1 the character's current picture and image 2 the style reference sheet.
  // The card's "Make this change" press is its approval (POST /internal/job_approve). Never in a wave; no fallback, so 1.5 credits is the price.
  cast_edit: text('1:1', { wave: null, size: SQUARE, max_jobs: 1 }),
  // Phase 5 (2026-11-10): a board is never one grid generation. The old 'storyboard' route (one 2016x1134 2x2 sheet
  // dissected into four frames) is deleted; board_frame is the only frame path — one image per time point, generated
  // one at a time, each with its own prompt carrying the accepted previous frame (see prepareBoardFrameItem).
  // board_frame: image 1 its staged render when the board has one, then its cast and location sheets, and the
  // accepted previous frame for continuity.
  board_frame: edit('16:9', { wave: 'storyboards', size: '1376x768', max_jobs: 2, ref_priority: ['previs', 'character', 'location', 'previous_frame', 'outline'] }),
  // A regenerate press or a frame edit is its own approval (01 §1); never counted in a wave. Single frames take the
  // workspace's chosen aspect (aspect: 'workspace'), not a fixed 16:9.
  frame_edit: edit('workspace', { wave: null, max_jobs: 1 }),
  frame_regenerate: edit('workspace', { wave: null, max_jobs: 1 }),
  // Nik 2026-11-03: regeneration is the original image into Nano Banana 2.1 with a prompt that opens with "Edit image" and says what to
  // change and how to correct it. Any linked image; it runs as a one-item wave, so its approval, job and link are the ordinary ones.
  image_edit: text('workspace', { aspect: 'workspace', wave: null, max_jobs: 1 }),
  // Comic pages were GPT Image 2.5 flare high with Nano Banana 2.1 as fallback; since 2026-10-29 the two are swapped.
  comic_page: edit('2:3', { wave: 'output', fallback_args: { variant: 'flare', quality: 'high', resolution: '2k', aspect_ratio: '2:3' }, max_jobs: 2 }),
  // video_role: the optional grounding-video slot (slot 6 of the clip inputs; node slot grounding_media, Nik 2026-10-31).
  clip: { tool: 'generate_video', media_role: 'image_references', video_role: 'video_references', wave: 'output', model: SEEDANCE, args: clipArgs('omni_reference'), aspect: 'workspace', workspace_aspects: SEEDANCE_ASPECTS, fallback: null, max_jobs: 2, per_second: true, ref_priority: ['previs', 'location', 'character', 'previous_frame', 'outline'] },
  // The one automatic dialogue extension: the clip's last seconds as the input video, the clip's matching settings.
  clip_extend: { tool: 'generate_video', media_role: 'image_references', video_role: 'video_references', wave: null, model: SEEDANCE,
    args: clipArgs('video_edit'), fallback: null, max_jobs: 1, per_second: true },
  voiceover: { tool: 'generate_audio', wave: 'output', model: SPEECH, args: { variant: 'elevenlabs', voice_type: 'preset' }, fallback: null, max_jobs: 1 },
  // Dedicated non-story outputs (audit #10): first-class routes with built-in prompts, not story routes borrowed
  // under another name. product_hero is grounded like a prop (GROUNDED_ROUTES below); music_video_clip is the clip
  // engine under its own route so a wave item can name it and preparation uses the clip path.
  product_hero: edit('workspace', { wave: 'output', size: SQUARE, max_jobs: 2 }),
  music_video_clip: { tool: 'generate_video', media_role: 'image_references', video_role: 'video_references', wave: 'output', model: SEEDANCE, args: clipArgs('omni_reference'), aspect: 'workspace', workspace_aspects: SEEDANCE_ASPECTS, fallback: null, max_jobs: 2, per_second: true, ref_priority: ['previs', 'location', 'character', 'previous_frame', 'outline'] },
});
// NOT READY YET (EJ 2026-10-27): routes with no built-in prompt that the first end-to-end test (graph, style, cast, one location,
// four storyboard frames) does not use. They stay in the table (prices, history), but the agent cannot start them: a wave leaves
// them out (unrouted, route_not_ready), prepare_provider_job refuses them, and a frame redo is refused. Their prompts come later.
// The list is the server's setting (config.js routesNotReady, env ROUTES_NOT_READY): this default unless the env names others; the
// test stack sets it empty so the job machinery these routes share stays tested.
export const ROUTES_NOT_READY = Object.freeze(new Set(['clip_extend']));
// The clip route (native Seedance on Morpheus Wire's own Higgsfield account) is ready exactly when the server key is set: config.js adds 'clip'
// to the default list when HIGGSFIELD_API_KEY is absent (reason: higgsfield_key_not_configured). clip_extend stays not ready (no tested extension path).
export const CLIP_NEEDS_NATIVE_KEY = 'clip';
// Every route on the native video model shares clip's key gate: ready exactly when the server key is set.
export const NATIVE_VIDEO_ROUTES = Object.freeze(['clip', 'music_video_clip']);
export const notReadyOf = ctx => ctx?.config?.routesNotReady ?? new Set();
// One plain sentence per route that is not ready: the reason every refusal (prepare, wave exclusion, frame redo) gives, whatever the surface.
export const ROUTE_NOT_READY_REASONS = Object.freeze({
  cast_state: 'Cast state pictures are not available yet: no tested state-edit engine on the native route.',
  person_age: 'Age variants of a person are not available yet: no tested age-edit engine on the native route.',
  wardrobe: 'Wardrobe pictures are not available yet: no tested wardrobe-edit engine on the native route.',
  condition: 'Condition pictures are not available yet: no tested condition-edit engine on the native route.',
  frame_edit: 'Frame edits are not available yet: no tested edit engine on the native route.',
  frame_regenerate: 'Frame regeneration is not available yet: no tested frame engine on the native route.',
  comic_page: 'Comic pages are not available yet: no tested page engine on the native route.',
  clip_extend: 'Clip extension is not available yet: no tested video-extension path on the native route.',
  clip: 'Clips are not available on this server right now: the native video key is not configured.',
  music_video_clip: 'Music video clips are not available on this server right now: the native video key is not configured.',
});
export const routeNotReadyReason = name => ROUTE_NOT_READY_REASONS[name] ?? 'This step is not available yet: no tested engine on the native route.';
// The refusal as data: a wave's unrouted row and a thrown refusal carry the same code, route and reason.
export const notReadyEntry = name => ({ code: 'route_not_ready', route: name, reason: routeNotReadyReason(name) });
export const routeNotReady = name => Object.assign(Error('route_not_ready'), { status: 409, category: 'invalid_input', details: { route: name, reason: routeNotReadyReason(name), ...(NATIVE_VIDEO_ROUTES.includes(name) ? { missing: 'native_video_key' } : {}) } });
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
// A clip lasts 8 s per time point (25 words = 1 time point = 8 s, hard rule), at most 30 s. Unknown length prices the maximum.
export const clipSeconds = (timePoints, explicitSeconds = null, tpRows = null) => {
  if (Number(explicitSeconds) > 0) return Math.min(CLIP_MAX_SECONDS, Math.max(1, Number(explicitSeconds)));
  if (Array.isArray(tpRows) && tpRows.some(t => Number(t?.duration_seconds) > 0)) {
    const sum = tpRows.reduce((acc, t) => acc + (Number(t?.duration_seconds) > 0 ? Number(t.duration_seconds) : SECONDS_PER_TIME_POINT), 0);
    return Math.min(CLIP_MAX_SECONDS, Math.max(1, Math.round(sum)));
  }
  return Math.min(CLIP_MAX_SECONDS, Math.max(SECONDS_PER_TIME_POINT, (timePoints || 0) * SECONDS_PER_TIME_POINT || CLIP_MAX_SECONDS));
};

// The provider arguments for a route: { params: { model, ...route args } }, the prompt at params.prompt.
export function providerArguments(name, extra = {}, { fallback = false } = {}) {
  const r = routeOf(name);
  if (!r) return null;
  if (fallback && !r.fallback) return null;
  return { tool: r.tool, prompt_field: 'params.prompt', arguments: { params: fallback ? { model: r.fallback, ...r.fallback_args, ...extra } : { model: r.model, ...r.args, ...extra } } };
}

// A time point's window in the clip's timed prompt: 8 s each, the last one's end clamped to the clip (4 frames: 0–8, 8–16, 16–24, 24–30; Nik 2026-10-31).
export const beatWindow = (idx, clipSeconds, count = null, tpRows = null) => {
  if (Array.isArray(tpRows) && tpRows.length > 0 && tpRows.some(t => Number(t?.duration_seconds) > 0)) {
    const weights = tpRows.map(t => (Number(t?.duration_seconds) > 0 ? Number(t.duration_seconds) : SECONDS_PER_TIME_POINT));
    const total = weights.reduce((a, b) => a + b, 0) || 1;
    const scale = total > clipSeconds ? clipSeconds / total : 1;
    const before = weights.slice(0, idx).reduce((a, b) => a + b, 0) * scale;
    const after = weights.slice(0, idx + 1).reduce((a, b) => a + b, 0) * scale;
    return [Math.round(before), idx === tpRows.length - 1 ? clipSeconds : Math.min(clipSeconds, Math.round(after))];
  }
  if (Number(count) > 1 && ((count - 1) * SECONDS_PER_TIME_POINT >= clipSeconds || (clipSeconds !== CLIP_MAX_SECONDS && clipSeconds !== count * SECONDS_PER_TIME_POINT))) {
    return [Math.round((idx * clipSeconds) / count), idx === count - 1 ? clipSeconds : Math.round(((idx + 1) * clipSeconds) / count)];
  }
  return [idx * SECONDS_PER_TIME_POINT, Math.min((idx + 1) * SECONDS_PER_TIME_POINT, clipSeconds)];
};

// The routes grounded by design (places and props). Since the live run of 2026-11-11 every Replicate dispatch is grounded (jobs.js
// replicateParams: ungrounded predictions failed at Replicate); this set is kept as the record of which routes need it for their content.
export const GROUNDED_ROUTES = Object.freeze(new Set(['prop_base', 'prop_grid', 'product_hero', 'location_draft', 'location_icon', 'location_final', 'location_state', 'place_landmark', 'sublocation']));
