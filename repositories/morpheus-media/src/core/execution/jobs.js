import { createHash } from 'node:crypto';
import { providerById } from '../providers.js';
import { canonicalJson } from '../press.js';
import { toolContractHash, validateProviderArguments } from './provider-session.js';
import { EXTEND_TAIL_SECONDS, NANO, VIDEO_MODELS, WORKSPACE_RATIOS, clipResolutionOf, higgsfieldGap, providerArguments, providerModelId, routeOf, tablePrice } from './routes.js';
export { WORKSPACE_RATIOS };
import { bridgeInputs, dispatchArguments, expectedKind, ioFor, mediasField, payloadOf, pollStatuses, providerReportedAmount, receiptJobIds } from './provider-io.js';
import { extensionOf } from './provider-output.js';
import { SEEDANCE_PROMPT_MAX, seedancePrompt } from './native-higgsfield.js';
import { selectRoute, toolsOf, nativeSpec, usageAtSubmit, usageOf, withSession } from './native.js';
import { inputUrls, isPredictionId, nanoBananaInput, viaReplicate } from './replicate-images.js';
import { afterLink, generationInput, linkMedia } from './links.js';
import { STILL_MISSING, compareDialogue, extensionPrompt } from './dialogue.js';
import { dissectAfterIngest } from '../compose/service.js';
import { propGridShape } from '../compose/dissect.js';
import { PRESET_FIELDS, PRESET_ROUTES, PRESET_STEPS, graphAnswerFields, isSet, missingOptionalFields, missingPresetFields, orderPresetInputs, presetPrompt, propSliceFill, wardrobeSliceFill } from '../prompts/route-prompts.js';
import { makeStyleSheet } from '../compose/style-sheet.js';
import { locationContentsTags, subtractDialogue } from '../prompts/presets.js';
import { presetAssociation } from './preset-links.js';
import { EXPLORATION_SLOT } from './exploration-import.js';
import { legendLines } from './spatial-world.js';
import { castTemplateMediaId } from '../compose/cast-template.js';
import { STORYBOARD_GATED_ROUTES, assertStoryboardApproved } from './review.js';
import { PROCESS_VERSIONS } from './process-versions.js';

// Generations cut at known lines after they are stored (04 OUTPUT + DISSECT): a cast turnaround and its edits by default;
// a prop grid and a storyboard say what their cells are when they are prepared.
export const TURNAROUND_ROUTES = new Set(['cast_turnaround', 'identity_variant', 'cast_state', 'person_age', 'wardrobe', 'condition']);
const dissectFor = p => p.dissect ?? (TURNAROUND_ROUTES.has(p.route) ? { kind: 'turnaround' } : null);

const fail = (message, status = 400) => Object.assign(Error(message), { status });

/**
 * The one idempotency key of a wave job (audit B6): derived from the wave, the item and the frozen spec itself, so
 * whoever prepares the same request - approval, the Studio, an agent by hand, the queue - lands on the same key and
 * the SQL prepare returns the job that already exists instead of admitting a duplicate for the same output. A spec
 * that changed (a parent landed, a steer was added) hashes differently and is a new request: it supersedes by
 * output_key in SQL, never a same-key/different-spec conflict. Caller keys on wave jobs are therefore advisory only.
 */
export function waveJobKey(wave_id, item_key, spec) {
  const hash = createHash('sha256').update(canonicalJson(spec)).digest('hex').slice(0, 16);
  return (`prep_${wave_id}_${item_key}_${hash}`).replace(/[^a-z0-9_]/gi, '_').slice(0, 100);
}
// A wave job's key hashes its spec, so the same request lands on the same job. When that job already ended without a result
// (provider_failed or cancelled), preparing the item again is a NEW attempt: the key takes the dead job's id, so the store admits a
// new job (within the item's max_jobs) instead of handing back the failure. Repeating the call still lands on that new attempt.
const DEAD_JOB_STATES = new Set(['provider_failed', 'cancelled']);
export async function prepareWithKey(prepare, key, isWaveJob, attempts = 3) {
  let job = await prepare(key);
  for (let i = 0; isWaveJob && i < attempts && DEAD_JOB_STATES.has(job?.state); i++) {
    job = await prepare((key.slice(0, 60) + '_r' + String(job.job_id).replace(/^job_/, '').slice(0, 16)).replace(/[^a-z0-9_]/gi, '_'));
  }
  return job;
}
const execute = (ctx, action, p) => ctx.repo.execution(ctx.owner, action, p);
const providerFor = id => providerById(id) || (() => { throw fail('invalid_request'); })();
const enabled = ctx => { if (!ctx.config.executionEnabled) throw fail('provider_dispatch_disabled', 503); };
// Story Atom down (07): nothing new starts while it is unreachable; running jobs still finish and their results are held.
const storyAtomUp = ctx => { if (ctx.storyAtom?.isDown()) throw fail('story_atom_unavailable', 503); };

// THE final prompt of a job: the exact string its model receives. Every route freezes it in spec.arguments at prepare (the preset or the
// caller's prompt written at prompt_field); dispatch changes only the medias. Nothing re-composes it: a native Seedance job reads it through
// the same cut the dispatch applies (native-higgsfield.js seedancePrompt), every other route sends it unchanged.
export function finalPromptOf(spec) {
  const value = String(spec?.prompt_field || 'params.prompt').split('.').reduce((o, k) => (o && typeof o === 'object' ? o[k] : undefined), spec?.arguments);
  if (typeof value !== 'string') return null;
  return spec.native?.engine === 'higgsfield' ? seedancePrompt(value) : value;
}

// What to do about a failed job, in plain words, for the codes that have a known fix.
export const AUTH_FAILED = 'native_provider_auth_failed';
export const authFix = d => 'The Morpheus Wallet key for ' + (d?.engine === 'higgsfield' ? 'video (Higgsfield, HIGGSFIELD_API_KEY)' : 'images (Replicate, REPLICATE_API_TOKEN)') +
  ' was rejected' + (d?.status ? ' (HTTP ' + d.status + ')' : '') + ': the server key is invalid or expired. Nothing was made. Fix: the Morpheus Wire operator replaces that key on the server; ' +
  'meanwhile prepare the item again with provider higgsfield if the person has connected a Higgsfield account.';
const ERROR_FIX = { [AUTH_FAILED]: authFix };
// The stored error code of a provider refusal with no job id: a rejected server key keeps its own code; any other is provider_reported_error.
export const refusalCodeOf = response => (payloadOf(response)?.error === AUTH_FAILED ? AUTH_FAILED : 'provider_reported_error');
// A refusal's own words (the provider's error code and detail, as it sent them), for the job view and the flag.
export const refusalErrorOf = response => {
  if (!response?.isError) return null;
  const d = payloadOf(response) ?? {};
  const text = (response.content ?? []).map(c => (c?.type === 'text' ? String(c.text ?? '') : '')).join(' ').trim();
  const message = [d.error, d.detail ?? d.message].filter(v => typeof v === 'string' && v).join(': ') || text.slice(0, 300) || null;
  return { status: d.status ?? 'refused', message: message ? String(message).slice(0, 300) : null };
};

// Where a Nano Banana picture is made (owner ruling 2026-11-11, replacing Nik's 2026-10-31 "all on Replicate"): on the person's Higgsfield
// when that is the provider; on Replicate (the Morpheus Wallet's key) only for the Wallet, or for a shape Higgsfield cannot take, which is
// kept hosted with a warning. Returns { dispatch: 'replicate' | null, warning }.
export function imageDispatch(ctx, selection, toolName, params) {
  if (toolName !== 'generate_image' || params?.model !== NANO) return { dispatch: null, warning: null };
  if (selection.source === 'native') return { dispatch: 'replicate', warning: null };
  const gap = selection.provider === 'higgsfield' ? higgsfieldGap(NANO, { aspect_ratio: params.aspect_ratio, inputs: (params.medias ?? []).length }) : null;
  if (!gap || !ctx.replicate) return { dispatch: null, warning: null };
  return { dispatch: 'replicate', warning: { code: 'higgsfield_unsupported_kept_hosted', message: gap + ' This picture is made on the hosted route (Replicate, Morpheus Wallet key) instead.' } };
}
// Where a job was actually sent, for the job view: the engine, the model id there and whose account.
export function dispatchedOn(spec) {
  const model = spec?.arguments?.params?.model ?? null;
  if (spec?.dispatch === 'replicate') return { engine: 'replicate', model: providerModelId(model, 'replicate') ?? model, account: 'morpheus_wallet' };
  if (spec?.native) return { engine: spec.native.engine, model, account: 'morpheus_wallet' };
  return { engine: spec?.provider ?? null, model, account: 'person' };
}

export function jobView(job) {
  return {
    dispatched_on: dispatchedOn(job.spec),
    kind: 'morpheus.provider_job/v2', final_prompt: finalPromptOf(job.spec), job_id: job.job_id, project_id: job.project_id, workspace_id: job.workspace_id ?? null, version: job.version,
    // A prepared job whose parent image is not stored yet reads as waiting_parent (the store keeps it 'prepared', never approvable to run).
    state: job.spec.waiting_parent && job.state === 'prepared' ? 'waiting_parent' : job.state, provider: job.spec.provider, route: job.spec.route, tool: job.spec.tool, manifest_hash: job.manifest_hash,
    waiting_parent: job.spec.waiting_parent?.missing ?? null,
    output_key: job.output_key ?? null, superseded_by: job.superseded_by ?? null, extension_of: job.extension_of ?? null,
    approval_expires_at: job.approval_expires_at, reconciliation_due: job.reconciliation_due,
    error_code: job.error_code, provider_reported_error: job.response?.isError === true,
    ...(job.response?.isError ? { provider_error: refusalErrorOf(job.response) } : {}),
    ...(ERROR_FIX[job.error_code] ? { error_fix: ERROR_FIX[job.error_code](payloadOf(job.response)) } : {}),
    // The provider's own amount for this job (Rule-Clear-Authority detail 8), as it reported it; null when it reported none.
    provider_reported_amount: providerReportedAmount(job.response),
    // What the dispatch itself reported (a prompt cut to the model's limit on a job prepared before the prepare-time warning existed).
    dispatch_warnings: Array.isArray(payloadOf(job.response)?.warnings) ? payloadOf(job.response).warnings : [],
    // A native job (Morpheus Wire's own route, no connected provider): who it was made for, the route, the model and its estimate; null otherwise.
    native: job.spec.native ?? null, usage: usageOf(job),
    inputs: (job.spec.inputs || []).length, inputs_bound: (job.inputs_bound || []).map(({ ordinal, role, media_id, source }) => ({ ordinal, role, media_id, source })),
    association: job.spec.association || null, wave_id: job.wave_id || null, item_key: job.item_key || null,
    // A transport response is NOT media. Only ingested outputs are persisted.
    media_persisted: (job.outputs || []).some(o => o.status === 'ready'),
    media: (job.outputs || []).filter(o => o.status === 'ready').map(o => ({ media_id: o.media_id, mime_type: o.mime_type, size: o.size, sha256: o.sha256 })),
  };
}
export const jobResult = (job, extra = {}) => ({ data: { ...jobView(job), ...extra },
  meta: { 'mw/execution': { ...job, owner_user_id: undefined, lease_id: undefined } },
  summary: `Provider job ${job.job_id}: ${job.state}.` });

export async function providerTools(ctx, provider) {
  return ctx.providers.session(providerFor(provider), ctx.owner, session => session.tools());
}
// One level of a JSON schema: the named property, also inside an object branch of anyOf/oneOf (Higgsfield's params is
// "an object or a string").
const objectBranches = s => [s, ...(s?.anyOf || []), ...(s?.oneOf || [])].filter(x => x && (x.type === 'object' || x.properties));
const child = (s, key) => objectBranches(s).map(x => x.properties?.[key]).find(Boolean) || null;
const allowsKey = (s, key) => objectBranches(s).some(x => x.properties?.[key] || (x.additionalProperties !== undefined && x.additionalProperties !== false));
export function promptSchema(schema, field) {
  let s = schema;
  for (const key of field.split('.')) { s = child(s, key); if (!s) return null; }
  return s;
}
// Writes value at a dotted path, copying each object on the way so the caller's arguments are not changed.
export function setPath(args, field, value) {
  const keys = field.split('.'), out = { ...args };
  let at = out;
  for (const key of keys.slice(0, -1)) { at[key] = at[key] && typeof at[key] === 'object' && !Array.isArray(at[key]) ? { ...at[key] } : {}; at = at[key]; }
  at[keys.at(-1)] = value;
  return out;
}
// 04 route table: the model and the aspect ratio belong to the route. A caller may leave them out (the route's own are
// applied); any other value is refused with route_mismatch. A workspace route accepts its declared workspace aspect set.
export function routeArguments(name, route, args, promptField) {
  if (!String(promptField).startsWith('params.')) return args;
  const params = args?.params && typeof args.params === 'object' && !Array.isArray(args.params) ? args.params : {};
  const ratio = route.args?.aspect_ratio;
  const fields = [];
  // The route's fallback model is accepted by name (the wave lists it as the item's fallback): it runs with the fallback's own args.
  const fallback = Boolean(route.fallback) && params.model === route.fallback;
  if (params.model !== undefined && params.model !== route.model && !fallback) fields.push('model');
  if (params.aspect_ratio !== undefined) {
    const allowed = route.aspect === 'workspace' ? (route.workspace_aspects ?? WORKSPACE_RATIOS).includes(params.aspect_ratio) : params.aspect_ratio === ratio;
    if (!allowed) fields.push('aspect_ratio');
  }
  if (fields.length) throw Object.assign(fail('route_mismatch'), { details: { route: name, fields, models: [route.model, ...(route.fallback ? [route.fallback] : [])] } });
  const aspect = params.aspect_ratio ?? ratio;
  if (fallback) {
    // The main model's own arguments (thinking_level, resolution) do not apply to the fallback; its own do.
    const { thinking_level: _t, resolution: _r, ...rest } = params;
    return { ...args, params: { ...(route.fallback_args || {}), ...rest, model: route.fallback, ...(aspect !== undefined ? { aspect_ratio: aspect } : {}) } };
  }
  return { ...args, params: { ...(route.args || {}), ...params, model: route.model, ...(aspect !== undefined ? { aspect_ratio: aspect } : {}) } };
}
const VIDEO_TOOL = /video/i;
// Video renders at 480p standard bitrate unless the person asked for more: Higgsfield video models default to 720p.
// defaultResolution: the configured clip resolution (routes.js clipResolutionOf, CLIP_RESOLUTION; 480p unless configured).
export function applyVideoDefaults(tool, args, field, { allowAbove = false, defaultResolution = clipResolutionOf() } = {}) {
  const path = field.split('.').slice(0, -1);
  const container = path.reduce((o, k) => (o && typeof o === 'object' ? o[k] : undefined), args);
  const isVideo = VIDEO_TOOL.test(tool.name) || VIDEO_MODELS.has(container?.model);
  if (!isVideo || !container || typeof container !== 'object') return args;
  const at = key => [...path, key].join('.');
  // No price blocking (owner decision 2026-11-09): a caller's own resolution or bitrate is used as given, never refused.
  const containerSchema = path.reduce((s, k) => (s ? child(s, k) : null), tool.inputSchema);
  if (container.resolution != null || !allowsKey(containerSchema, 'resolution')) return args;
  return setPath(args, at('resolution'), defaultResolution);
}

// The prompt is code-filled from the route's template (04: schema → media, no agent judgement); it is written at
// prompt_field. Inputs are Morpheus media. A tag-role input names the node it is linked under (node); its name-tagged copy is
// the stored tagged variant, read at dispatch (provider-io.js bridgeInputs), so the frozen input carries the clean id.
// Story Atom's graph answer (graph_fields) for a route or a node. A Story Atom that cannot answer gives {}: a field it does not
// give stays missing and the route is refused, not guessed. An unreachable Story Atom is passed on (07).
async function storyAnswer(ctx, p, node) {
  try { return (await ctx.storyAtom?.graphFields?.(ctx.owner, { project_id: p.project_id, workspace_id: p.workspace_id ?? null, node })) ?? {}; }
  catch (error) { if (error.message === 'story_atom_unavailable') throw error; return {}; }
}
// Story Atom's graph fields for a preset route: what the caller gave, then STYLE LINE / CONTENTS read from Story Atom for whatever
// is still unset. `style`: the caller leaves the STYLE REFERENCE to the graph, so the answer is read even when every field is set.
// The node's own answer fills every field the caller left unset (graphAnswerFields): a partial `graph` adds to the graph, never replaces it.
const NODE_FIELDS = ['name', 'look', 'mark', 'appearance', 'age', 'wardrobe', 'people', 'contents', 'lighting', 'states', 'style_line', 'location_slice'];
export async function presetFields(ctx, p, style) {
  const fields = { ...(p.graph ?? {}) };
  const spec = PRESET_FIELDS[p.route];
  const unset = spec.fromStoryAtom.filter(k => !isSet(fields[k]));
  const wanted = [...spec.required, ...(spec.optional ?? [])].filter(k => !isSet(fields[k]));
  const answer = unset.length || style || (p.node && wanted.length) ? await storyAnswer(ctx, p, p.node ?? null) : {};
  for (const k of unset) if (answer[k] !== undefined) fields[k] = answer[k];
  const filled = p.node ? graphAnswerFields(answer) : {};
  for (const k of NODE_FIELDS) if (!isSet(fields[k]) && isSet(filled[k])) fields[k] = filled[k];
  // Round 2: a location slice given by the caller becomes the CONTENTS tags, built by code with the people stripped.
  if (isSet(fields.location_slice)) fields.contents = locationContentsTags(fields.location_slice);
  // Prop slice and wardrobe slice (Story Atom): name, look, wardrobe when the caller left them out (fB).
  Object.assign(fields, propSliceFill(fields), wardrobeSliceFill(fields));
  const missing = missingPresetFields(p.route, fields);
  // Only a field without which the job has no subject refuses it; the message names the node and field to fill.
  if (missing.length) throw Object.assign(fail('preset_field_missing'), { details: { route: p.route, node: p.node ?? null, missing,
    fix: 'Write ' + missing.join(', ') + ' on ' + (p.node ?? 'the node') + ' in Story Atom (story_atom_change), or pass graph.' + missing[0] + ', then prepare again.' } });
  return { fields, answer, optional_missing: missingOptionalFields(p.route, fields) };
}

// The current (not stale) link of one slot on a node: the graph's image for that step, or null.
async function slotLink(ctx, project_id, node, slot) {
  const links = (await ctx.repo.media(ctx.owner, 'node_links', { project_id, node })).links;
  return links.find(l => l.slot === slot && !l.is_stale) ?? null;
}

// Routes whose caller may leave a parent image out and let the graph supply it (the dependency tree). Caller inputs win.
// cast_turnaround takes Story Atom's STYLE REFERENCE and, when the person approved a portrait of this character, that portrait as
// image 3 (the photo step, optional: none is skipped, never waited on; EJ 2026-10-26). location_draft takes the place's picked
// exploration picture as image 1 (the exploration step, optional, EJ 2026-10-27). The others take the graph's own step images.
const CHAINED_STEPS = Object.freeze({ cast_turnaround: ['style', 'photo'], prop_base: ['photo'], location_draft: ['exploration', 'grounding'], ...PRESET_STEPS, location_icon: ['draft', 'style', 'grounding'] });
const OPTIONAL_STEPS = new Set(['photo', 'exploration', 'grounding', 'style']);
// Image routes whose own steps do not name the style reference: it is added as their last image (prepareProviderJob).
const STYLE_APPENDED_ROUTES = new Set(['identity_variant', 'wardrobe', 'cast_state', 'prop_base', 'product_hero', 'location_draft']);

// THE STYLE REFERENCE an image job takes (owner ruling 2026-11-11: the style reference is the style authority): the workspace's confirmed
// style_ref picture. When several pictures are linked as the style reference of the same media style node, they are stitched into ONE
// sheet (compose_style_sheet's own compositor) and that sheet is linked there as the style reference; its tagged copy carries the
// STYLE REFERENCE band like any single picture (links.js). The same set of pictures always gives the same sheet.
export const STITCHED_STYLE_SLOT = 'style_reference_stitched';
export async function styleReferenceImage(ctx, p, answer) {
  const node = answer.media_style ?? null;
  const one = media_id => ({ role: 'image_references', media_id, ...(node ? { node } : {}), step: 'style' });
  if (!node) return one(answer.style_ref);
  let links = [];
  try { links = (await ctx.repo.media(ctx.owner, 'node_links', { project_id: p.project_id, node }))?.links ?? []; } catch { links = []; }
  const here = l => !l.workspace_id || !p.workspace_id || l.workspace_id === p.workspace_id;
  const live = links.filter(l => l.role === 'style_ref' && !l.is_stale && l.is_current !== false && here(l));
  if (live.some(l => l.media_id === answer.style_ref && l.slot === STITCHED_STYLE_SLOT)) return one(answer.style_ref);
  const sources = [...new Set([answer.style_ref, ...live.filter(l => l.slot !== STITCHED_STYLE_SLOT).map(l => l.media_id)])].slice(0, 6);
  if (sources.length < 2) return one(answer.style_ref);
  const key = createHash('sha256').update([...sources].sort().join(',')).digest('hex').slice(0, 24);
  const made = live.find(l => l.slot === STITCHED_STYLE_SLOT && l.association_meta?.sources_key === key);
  if (made) return one(made.media_id);
  const sheet = (await makeStyleSheet(ctx, { project_id: p.project_id, ...(p.workspace_id ? { workspace_id: p.workspace_id } : {}),
    pictures: sources.map(media_id => ({ media_id })), selected_by_person: true, idempotency_key: 'style-stitch-' + key })).data;
  await linkMedia(ctx, p.project_id, { node, media_id: sheet.media_id, role: 'style_ref', slot: STITCHED_STYLE_SLOT, workspace_id: p.workspace_id ?? null,
    association_meta: { sources_key: key, stitched: sources.length } }, { idempotency_key: 'style-stitch-link-' + key });
  return one(sheet.media_id);
}
// A state route edits its state's own base: the slot of the base image on the state's of_node (identity sheet or prop base).
// Only a confirmed state may run (6.5). location_state has no wired base here: the caller's inputs stand.
const STATE_BASE_SLOT = Object.freeze({ cast_state: 'cast_turnaround', wardrobe: 'cast_turnaround', condition: 'cast_turnaround',
  prop_mode: 'prop_base', location_state: null });

// A character's identity fields (Story Atom graph_fields identity) say, or may say, they are under eighteen: an age under 18, the
// words teen/teenage/teenager/child/minor in the appearance, or no readable identity at all (fail closed).
export function mayBeMinor(identity) {
  if (!identity) return true;
  const age = Number(identity.age);
  if (identity.age != null && identity.age !== '' && Number.isFinite(age)) return age < 18;
  const text = String(identity.appearance ?? '');
  const stated = /\b(\d{1,2})[- ]?(?:year|yr)s?[- ]?old\b|\bage[d]? (\d{1,2})\b/i.exec(text);
  if (stated) return Number(stated[1] ?? stated[2]) < 18;
  return /\b(?:teen|teens|teenage|teenager|child|minor)\b/i.test(text);
}

// The approved portrait of p.node (its media id, or null): the rules of the photo step below, shared with the cast cells.
export async function approvedPortrait(ctx, p, identity) {
  if (!p.node) return null;
  const links = (await ctx.repo.media(ctx.owner, 'node_links', { project_id: p.project_id, node: p.node })).links ?? [];
  const here = l => Boolean(p.workspace_id) && l.workspace_id === p.workspace_id;
  // A portrait belongs to the person, not the workspace it was supplied on: the media pool is shared across the project. This workspace's comes first.
  const own = links.filter(l => ['reference', 'icon'].includes(l.role) && l.rebase === true && !l.is_stale && !String(l.slot ?? '').startsWith('cast_turnaround'))
    .sort((a, b) => Number(here(b)) - Number(here(a)) || Number(b.role === 'reference') - Number(a.role === 'reference'));
  if (!own.length) return null;
  const who = identity ?? (await storyAnswer(ctx, p, p.node)).identity;
  if (mayBeMinor(who) && own[0].association_meta?.safety !== 'clean') return null;
  return own[0].media_id;
}

// The current, not stale exploration picture of p.node that the person picked (import_exploration_image: role reference, slot
// EXPLORATION_SLOT, rebase true), or null. This workspace's link first, then one in no workspace.
async function explorationPicture(ctx, p) {
  if (!p.node) return null;
  const links = (await ctx.repo.media(ctx.owner, 'node_links', { project_id: p.project_id, node: p.node })).links ?? [];
  const here = l => Boolean(p.workspace_id) && l.workspace_id === p.workspace_id;
  const picked = links.filter(l => l.role === 'reference' && l.slot === EXPLORATION_SLOT && l.rebase === true && !l.is_stale
    && (!l.workspace_id || !p.workspace_id || here(l)))
    .sort((a, b) => Number(here(b)) - Number(here(a)));
  return picked[0]?.media_id ?? null;
}

// Grounding media (optional, a location's step 1): the current, not stale links of the node's grounding slots, top-down then left then
// right. Role board (internal, untagged); they go to the provider as plain image references with no node. This workspace's link first.
// A location's step 2 takes one picture from inside its world, when it has one.
export const GROUNDING_PERSPECTIVE_SLOT = 'grounding_perspective';
const WORLD_ASPECT = '16:9';
export const GROUNDING_LOCATION_SLOTS = Object.freeze(['grounding_top_down', 'grounding_left', 'grounding_right']);
// What each number in a place's grounding pictures is, stored with them when the world was made.
async function groundingLegendOf(ctx, p) {
  if (!p.node) return '';
  const links = (await ctx.repo.media(ctx.owner, 'node_links', { project_id: p.project_id, node: p.node })).links ?? [];
  const own = p.route === 'location_icon' ? links.find(l => l.slot === GROUNDING_PERSPECTIVE_SLOT && !l.is_stale)?.association_meta?.legend : null;
  return legendLines(own ?? links.find(l => l.slot === 'grounding_top_down' && !l.is_stale)?.association_meta?.legend);
}
export async function groundingPictures(ctx, p) {
  if (!p.node) return [];
  const links = (await ctx.repo.media(ctx.owner, 'node_links', { project_id: p.project_id, node: p.node })).links ?? [];
  const here = l => Boolean(p.workspace_id) && l.workspace_id === p.workspace_id;
  const out = [];
  for (const slot of p.route === 'location_icon' ? [GROUNDING_PERSPECTIVE_SLOT] : GROUNDING_LOCATION_SLOTS) {
    // A shot of the place's world carries a legend and belongs to the place, whichever workspace first needed it.
    const pick = links.filter(l => l.slot === slot && !l.is_stale && (!l.workspace_id || !p.workspace_id || here(l) || l.association_meta?.legend))
      .sort((a, b) => Number(here(b)) - Number(here(a)))[0];
    if (pick) out.push({ role: 'image_references', media_id: pick.media_id, step: 'grounding' });
  }
  return out;
}

// A location with a world. Its draft or perspective: the render, then one look-only picture, the exploration picture the person picked,
// else the style picture (none when the graph has neither). Its top-down comes after the perspective: the overhead render, then the
// perspective for materials. No draft. A perspective not stored yet is returned as { waiting }.
export async function worldRouteInputs(ctx, p, answer = {}) {
  if (p.route === 'location_final') {
    const perspective = await chainedImage(ctx, p, 'perspective', answer);
    return perspective.waiting ? { waiting: perspective.waiting } : [...await groundingPictures(ctx, p), perspective.image];
  }
  const picked = await chainedImage(ctx, p, 'exploration', answer);
  const style = picked.image || answer?.style_ref ? answer : await storyAnswer(ctx, p, p.node ?? null);
  const look = picked.image ?? (style?.style_ref ? await styleReferenceImage(ctx, p, style) : null);
  return [...await groundingPictures(ctx, p), ...(look ? [look] : [])];
}

// One chained step read from the graph. A parent image that is not stored yet is a waiting result, not a refusal. The style
// reference is Story Atom's: without one the route is refused (style_not_confirmed).
async function chainedImage(ctx, p, step, answer) {
  if (step === 'style') {
    // No style reference yet: the job goes ahead without it and says the look is unanchored (owner ruling 2026-11-11).
    if (!answer.style_ref) return { skip: true };
    return { image: await styleReferenceImage(ctx, p, answer) };
  }
  // The approved portrait: the person's own picture made the node's base (rebase), linked as its reference or icon in any workspace of
  // the project, never a crop of a sheet made earlier (slot cast_turnaround_*) and never a stale one. A character the graph says is under
  // eighteen (or whose age cannot be read) takes it only when the Studio's safety look passed it at link time (association_meta.safety
  // 'clean'); otherwise the sheet is drawn from the words alone, never from an unchecked picture.
  if (step === 'photo') {
    if (p.route === 'prop_base') {
      if (!p.node) return { skip: true };
      const links = (await ctx.repo.media(ctx.owner, 'node_links', { project_id: p.project_id, node: p.node })).links ?? [];
      const here = l => Boolean(p.workspace_id) && l.workspace_id === p.workspace_id;
      const own = links.filter(l => ['reference', 'icon'].includes(l.role) && l.rebase === true && !l.is_stale && !String(l.slot ?? '').startsWith('prop_'))
        .sort((a, b) => Number(here(b)) - Number(here(a)) || Number(b.role === 'reference') - Number(a.role === 'reference'));
      return own[0]?.media_id ? { image: { role: 'image_references', media_id: own[0].media_id, node: p.node, step } } : { skip: true };
    }
    const media_id = await approvedPortrait(ctx, p, answer.identity);
    return media_id ? { image: { role: 'image_references', media_id, node: p.node, step } } : { skip: true };
  }
  // The place's picked exploration picture: image 1 of its step 1 draft. Without one the draft is drawn from words alone.
  if (step === 'exploration') {
    const media_id = await explorationPicture(ctx, p);
    return media_id ? { image: { role: 'image_references', media_id, node: p.node, step } } : { skip: true };
  }
  // A sub-location's step 1 is its parent's draft (it has no top-down of its own).
  const parentDraft = step === 'draft' && p.route === 'sublocation';
  const node = parentDraft ? p.parent_node : p.node;
  if (!node) throw fail(parentDraft ? 'parent_node_required' : 'node_required');
  const slot = { draft: 'location_draft', perspective: 'location_icon', base: 'prop_base' }[step];
  const link = await slotLink(ctx, p.project_id, node, slot);
  return link ? { image: { role: 'image_references', media_id: link.media_id, node, step } } : { waiting: { step, node, slot } };
}

// A state route runs only for a confirmed state of this node (6.5). The answer is the graph's own state record: { node,
// of_node, confirmed, dropped }. Anything else, a state Story Atom does not know included, is state_not_confirmed.
// Advisory (agent steer): an unconfirmed, dropped or unknown state is a warning and the job goes ahead on its base (state?.of_node, else
// the parent the caller named). Returns the state record as Story Atom gave it, or null when it has none.
async function confirmedState(ctx, p, warnings) {
  if (!p.node) throw fail('state_node_required');
  const state = (await storyAnswer(ctx, p, p.node)).state ?? null;
  if (!state || state.node !== p.node || state.confirmed !== true || state.dropped === true || !state.of_node) {
    warnings.push({ code: 'state_not_confirmed', message: 'The state is not confirmed in Story Atom; the job is prepared on its base image.', node: p.node });
  }
  return state;
}
// A state route: its one input is its own base on of_node. A caller input is accepted only as that base; a state's media never
// feeds another state (state_from_state). For wardrobe on a wardrobe_* node, the base is the wearer's cast_turnaround sheet.
async function stateInputs(ctx, p, given, answer = {}, warnings = []) {
  // A caller input that is not the base, or a state's own media fed to another state, is accepted as given and warned (agent steer).
  const notIdentity = () => warnings.push({ code: 'state_input_not_identity', message: 'The caller input is not the base image of this state; it is used as given.', route: p.route });
  const fromState = () => warnings.push({ code: 'state_from_state', message: 'A state image is not a base for another state; the caller input is used as given.', route: p.route });
  if (p.route === 'wardrobe' && (String(p.node ?? '').startsWith('wardrobe_') || answer?.wardrobe_slice)) {
    const ans = answer?.wardrobe_slice || answer?.identity ? answer : await storyAnswer(ctx, p, p.node);
    const ownerNode = p.parent_node || ans?.wardrobe_slice?.worn_by || ans?.identity?.node;
    if (!ownerNode) throw fail('parent_node_required');
    if (given.some(i => String(i.node ?? '').startsWith('state_') || String(i.node ?? '').startsWith('wardrobe_'))) fromState();
    const base = STATE_BASE_SLOT[p.route];
    const own = await slotLink(ctx, p.project_id, ownerNode, base);
    if (given.length) {
      if (!own || given.some(i => i.media_id !== own.media_id)) notIdentity();
      return { requested: orderPresetInputs(p.route, given), waiting: [] };
    }
    return own ? { requested: [{ role: 'image_references', media_id: own.media_id, node: ownerNode }], waiting: [] }
      : { requested: [], waiting: [{ step: 'identity', node: ownerNode, slot: base }] };
  }
  const state = await confirmedState(ctx, p, warnings);
  if (given.some(i => String(i.node ?? '').startsWith('state_'))) fromState();
  const base = STATE_BASE_SLOT[p.route];
  if (!base) return { requested: orderPresetInputs(p.route, given), waiting: [] };
  const wardrobeParent = p.route === 'cast_state' && String(p.parent_node ?? '').startsWith('wardrobe_') ? p.parent_node : null;
  if (wardrobeParent) {
    const wSheet = (await slotLink(ctx, p.project_id, wardrobeParent, 'wardrobe')) || (await slotLink(ctx, p.project_id, wardrobeParent, 'cast_turnaround'));
    if (given.length) {
      if (!wSheet || given.some(i => i.media_id !== wSheet.media_id)) notIdentity();
      return { requested: orderPresetInputs(p.route, given), waiting: [] };
    }
    return wSheet ? { requested: [{ role: 'image_references', media_id: wSheet.media_id, node: wardrobeParent }], waiting: [] }
      : { requested: [], waiting: [{ step: 'wardrobe', node: wardrobeParent, slot: 'wardrobe' }] };
  }
  // The base is the confirmed state's of_node, else the parent the caller named. With neither, the caller's inputs stand or the route is refused.
  const baseNode = state?.of_node ?? p.parent_node ?? null;
  if (!baseNode) {
    if (given.length) return { requested: orderPresetInputs(p.route, given), waiting: [] };
    throw fail('state_base_unknown', 409);
  }
  const own = await slotLink(ctx, p.project_id, baseNode, base);
  if (given.length) {
    if (!own || given.some(i => i.media_id !== own.media_id)) notIdentity();
    return { requested: orderPresetInputs(p.route, given), waiting: [] };
  }
  return own ? { requested: [{ role: 'image_references', media_id: own.media_id, node: baseNode }], waiting: [] }
    : { requested: [], waiting: [{ step: 'identity', node: baseNode, slot: base }] };
}

// The inputs a route is prepared with: the caller's own, then each step it left out read from the graph. Returns { requested,
// waiting }; `waiting` lists the parent images not stored yet (the job is then prepared as waiting_parent, see below).
async function requestedInputs(ctx, p, answer, warnings = []) {
  // A caller that knows a parent is still being made (a board frame waiting for its frame 1) says so: the job waits for it.
  if (p.waiting_for?.length) return { requested: [], waiting: p.waiting_for };
  const given = p.inputs || [];
  if (p.route === 'identity_variant') {
    if (!p.parent_node) throw fail('parent_node_required');
    if (given.length) throw fail('identity_variant_input_fixed');
    const sheet = await slotLink(ctx, p.project_id, p.parent_node, 'cast_turnaround');
    if (sheet) return { requested: [{ role: 'image_references', media_id: sheet.media_id, node: p.parent_node }], waiting: [] };
    const portrait = await approvedPortrait(ctx, { ...p, node: p.parent_node }, answer?.identity);
    if (portrait) return { requested: [{ role: 'image_references', media_id: portrait, node: p.parent_node }], waiting: [] };
    return { requested: [], waiting: [{ step: 'identity', node: p.parent_node, slot: 'cast_turnaround' }] };
  }
  if (STATE_BASE_SLOT[p.route] !== undefined) return stateInputs(ctx, p, given, answer, warnings);
  const steps = CHAINED_STEPS[p.route];
  if (!steps) return { requested: orderPresetInputs(p.route, given), waiting: [] };
  if (['location_draft', 'location_icon', 'location_final'].includes(p.route) && await groundingLegendOf(ctx, p)) {
    const requested = await worldRouteInputs(ctx, p, answer);
    return requested.waiting ? { requested: [], waiting: [requested.waiting] } : { requested, waiting: [] };
  }
  const filled = [...given], waiting = [];
  for (const step of steps) {
    if (given.some(i => i.step === step)) continue;
    if (step === 'grounding') { filled.push(...await groundingPictures(ctx, p)); continue; }
    const found = await chainedImage(ctx, p, step, answer);
    if (found.skip && OPTIONAL_STEPS.has(step)) continue;
    if (found.waiting) waiting.push(found.waiting); else filled.push(found.image);
  }
  // The step shape is checked on what is known; a waiting step is a placeholder that carries only its step name.
  const checked = orderPresetInputs(p.route, [...filled, ...waiting.map(w => ({ role: 'image_references', media_id: null, step: w.step }))]);
  return { requested: waiting.length ? [] : checked, waiting };
}

export async function prepareProviderJob(ctx, p) {
  const base = routeOf(p.route);
  if (!base) throw fail('invalid_request');
  // Advisory warnings (agent steer): a workflow refusal becomes a warning the job carries; the final prompt is returned before any spend.
  const warnings = [];
  // A clip only from an approved storyboard (Nik: the board is internal, the storyboard is what the person approves). Checked before anything is stored.
  const gate = await assertStoryboardApproved(ctx, p);
  warnings.push(...(Array.isArray(gate) ? gate : []));
  const preset = PRESET_ROUTES.has(p.route);
  // A caller prompt (prompt_override first) replaces a preset route's template, with a warning. A non-preset route needs one.
  const override = preset ? (p.prompt_override ?? p.prompt) : undefined;
  if (override !== undefined) warnings.push({ code: 'preset_prompt_replaced', message: 'The caller prompt replaced the route template.', route: p.route });
  let prompt = preset ? undefined : (p.prompt_override ?? p.prompt);
  if (!preset && p.prompt_override !== undefined && p.prompt !== undefined) warnings.push({ code: 'prompt_overridden', message: 'prompt_override replaced the route prompt.', route: p.route });
  if (!preset && !prompt) throw fail('invalid_request');
  const dissect = dissectFor(p);
  if (p.route === 'prop_grid' && dissect?.kind !== p.route) throw fail(p.route + '_dissect_required');
  // THE route choice (native.js): the connected provider when the person has it and the agent named it, else the route's native engine.
  const selection = await selectRoute(ctx, { route: p.route, provider: p.provider });
  const toolName = p.tool ?? base.tool;
  const tool = (await toolsOf(ctx, selection, providerTools)).find(t => t.name === toolName);
  if (!tool) throw fail('provider_tool_not_found', 404);
  if (promptSchema(tool.inputSchema, p.prompt_field)?.type !== 'string') throw fail('provider_prompt_field_invalid');
  let route = base, answer = {}, readInputs = null, frozen = p.arguments;
  if (preset) {
    const style = (CHAINED_STEPS[p.route] ?? []).includes('style') && !(p.inputs || []).some(i => i.step === 'style');
    let read;
    try { read = await presetFields(ctx, p, style); }
    catch (error) {
      // A caller prompt covers a missing template field (warned). prop_grid still needs its states to set the canvas, so it is refused.
      const fallback = { ...(p.graph ?? {}) };
      if (override === undefined || error.message !== 'preset_field_missing' || (p.route === 'prop_grid' && !Array.isArray(fallback.states))) throw error;
      warnings.push({ code: 'preset_field_missing', message: 'The route template has missing graph fields; the caller prompt is used as written.', missing: error.details?.missing, route: p.route });
      read = { fields: fallback, answer: {} };
    }
    const fields = read.fields;
    answer = read.answer;
    if (p.route === 'prop_grid') {
      // The canvas is the shape of the cells (base + states): the dissect's square-cell check reads the same shape.
      const cells = fields.states.length + 1;
      if (dissect.cells.length !== cells) throw fail('prop_grid_cells_mismatch', 400);
      route = { ...base, args: { ...base.args, aspect_ratio: propGridShape(cells).aspect_ratio } };
    }
    const frames = p.route === 'storyboard' ? dissect.board.time_points.map(tp => {
      const cleanVrb = subtractDialogue(tp.verbatim, tp.dialogue);
      const cleanAct = subtractDialogue(tp.action, tp.dialogue) || cleanVrb || tp.action || tp.verbatim;
      return { action: cleanAct, ...(tp.action && cleanVrb && cleanAct !== cleanVrb ? { verbatim: cleanVrb } : {}), ...(tp.shot ? { shot: tp.shot } : {}), ...(tp.time_of_day ? { time_of_day: tp.time_of_day } : {}), ...(tp.where ? { where: tp.where } : {}) };
    }) : undefined;
    // The photo line follows the inputs actually sent: the caller's, or the approved portrait read from the graph.
    const chosen = await requestedInputs(ctx, p, answer, warnings);
    // The STYLE REFERENCE goes in as an input of every image route that edits or draws a look (owner ruling 2026-11-11): a route
    // whose steps do not name it (a sheet edit, a prop, a text-only draft) takes it as its last image, said in one line of the prompt.
    let styleAppended = null;
    if (STYLE_APPENDED_ROUTES.has(p.route) && !chosen.waiting.length && ![...(p.inputs || []), ...chosen.requested].some(i => i.step === 'style')) {
      const sa = answer?.style_ref || Object.keys(answer ?? {}).length ? answer : await storyAnswer(ctx, p, p.node ?? null);
      if (sa?.style_ref) {
        chosen.requested = [...chosen.requested, await styleReferenceImage(ctx, p, sa)];
        styleAppended = chosen.requested.length;
        if (!answer?.style_ref) answer = { ...answer, style_ref: sa.style_ref, media_style: sa.media_style };
      }
    }
    readInputs = chosen;
    const photo = [...(p.inputs || []), ...chosen.requested].some(i => i.step === 'photo');
    const exploration = [...(p.inputs || []), ...chosen.requested].some(i => i.step === 'exploration');
    const grounding = [...(p.inputs || []), ...chosen.requested].filter(i => i.step === 'grounding').length;
    const style_image = [...(p.inputs || []), ...chosen.requested].some(i => i.step === 'style');
    const groundingLegend = grounding ? await groundingLegendOf(ctx, p) : '';
    prompt = override !== undefined ? override : presetPrompt(p.route, { ...fields, frames, photo, exploration, style_image, ...(grounding ? { grounding, groundingLegend } : {}) });
    if (styleAppended && override === undefined) prompt = `${prompt.trim()}\nImage ${styleAppended} is the STYLE REFERENCE: take only its colour palette and rendering, never a face, body, object or place from it.`;
    if (typeof p.graph?.director_note === 'string' && p.graph.director_note.trim()) {
      prompt = `${prompt.trim()} Director note: ${p.graph.director_note.trim()}`;
    }
    // Missing descriptive fields and a missing look are warnings that name the node and field, never refusals (owner ruling 2026-11-11).
    const lacking = (read.optional_missing ?? []).filter(k => !(k === 'style_line' && style_image));
    if (lacking.length) warnings.push({ code: 'graph_field_missing', node: p.node ?? null, fields: lacking, route: p.route,
      message: 'The graph gives no ' + lacking.join(', ') + ' for ' + (p.node ?? 'this node') + '; the job was prepared without it. For a closer result write it on ' + (p.node ?? 'the node') + ' (story_atom_change) and prepare again.' });
    const takesStyle = (CHAINED_STEPS[p.route] ?? []).includes('style') || STYLE_APPENDED_ROUTES.has(p.route);
    if (takesStyle && !style_image) warnings.push(isSet(fields.style_line)
      ? { code: 'style_reference_missing', message: 'No style reference is confirmed; the look comes from the style line only. Next: make or link the style reference (generate_style_reference or compose_style_sheet, then link it as style_ref).', route: p.route }
      : { code: 'style_unanchored', message: 'No style reference and no style line: the look is unanchored. Next: make or link the style reference (generate_style_reference or compose_style_sheet, then link it as style_ref).', route: p.route });
    // A world's perspective is 16:9, whatever an older wave froze.
    if (p.route === 'location_icon' && groundingLegend) {
      route = { ...base, args: { ...base.args, aspect_ratio: WORLD_ASPECT } };
      frozen = { ...p.arguments, params: { ...(p.arguments?.params ?? {}), aspect_ratio: WORLD_ASPECT } };
    }
  }
  // Readiness (advisory): a storyboard or board frame with no confirmed style reference is made without it, and the caller is told.
  if (['storyboard', 'board_frame'].includes(p.route)) {
    const sa = Object.keys(answer ?? {}).length ? answer : await storyAnswer(ctx, p, p.node ?? null);
    if (!sa.style_ref) warnings.push({ code: 'style_not_confirmed', message: 'No style reference is confirmed yet; the result is made without it.' });
  }
  // The redo note and the caller's append follow the template (or the override) and its director note.
  if (typeof p.redo_note === 'string' && p.redo_note.trim() && !prompt.includes(p.redo_note.trim())) prompt = `${prompt.trim()} Redo note: ${p.redo_note.trim()}`;
  if (typeof p.prompt_append === 'string' && p.prompt_append.trim()) prompt = `${prompt.trim()} ${p.prompt_append.trim()}`;
  // A Seedance job's text is cut to SEEDANCE_PROMPT_MAX at dispatch (native-higgsfield.js seedancePrompt): the cut is reported, never silent.
  const onSeedance = ['clip', 'clip_extend'].includes(p.route) || (selection.source === 'native' && VIDEO_MODELS.has(base.model));
  if (onSeedance && prompt.trim().length > SEEDANCE_PROMPT_MAX) warnings.push({ code: 'prompt_truncated', from: prompt.trim().length, to: SEEDANCE_PROMPT_MAX });
  let args = applyVideoDefaults(tool, setPath(routeArguments(p.route, route, frozen, p.prompt_field), p.prompt_field, prompt.trim()), p.prompt_field, { allowAbove: p.allow_above_480p === true });
  // The fallback model has no hosted (Wallet) engine: it runs on a connected Higgsfield account only, and is refused here, not at submit.
  if (selection.source === 'native' && args.params?.model && args.params.model !== base.model) {
    throw Object.assign(fail('native_route_unavailable', 409), { details: { route: p.route, model: args.params.model,
      reason: 'The fallback model ' + args.params.model + ' runs on a connected Higgsfield account; pass provider higgsfield, or prepare the item again on the route model.' } });
  }
  const { requested, waiting } = readInputs ?? await requestedInputs(ctx, p, answer, warnings);
  const inputs = [];
  // A waiting job has no inputs yet: a prepare under a new idempotency_key reads them once the parents are stored.
  if (!waiting.length) {
    // The service imports the cast template. A supplied portrait stays ahead of it as image 1; with none the template is image 1.
    const template = p.route === 'cast_turnaround' ? [{ role: 'image_references', media_id: await castTemplateMediaId(ctx, p.project_id) }] : [];
    const ordered = [...requested.filter(i => template.length && i.step === 'photo'), ...template, ...requested.filter(i => !(template.length && i.step === 'photo'))];
    for (const i of ordered) inputs.push({ role: i.role, media_id: await generationInput(ctx, p.project_id, i.media_id, { node: i.node ?? null, role: i.role, also: p.workspace_id ? [p.workspace_id] : [] }), ...(i.node ? { node: i.node } : {}) });
  }
  const medias_field = inputs.length ? mediasField(p.prompt_field) : null;
  if (inputs.length) {
    ioFor(selection.provider);
    if (promptSchema(tool.inputSchema, medias_field)?.type !== 'array') throw fail('provider_medias_field_invalid');
    if (medias_field.split('.').reduce((o, k) => (o && typeof o === 'object' ? o[k] : undefined), args) !== undefined) throw fail('provider_medias_conflict');
    args = setPath(args, medias_field, inputs.map(i => ({ role: i.role, value: i.media_id })));
  }
  validateProviderArguments(tool, args);
  const { dispatch, warning: dispatchWarning } = imageDispatch(ctx, selection, toolName, args.params);
  if (dispatchWarning) warnings.push(dispatchWarning);
  const wave = p.wave_id ? { wave_id: p.wave_id, item_key: p.item_key } : {};
  // A location or prop preset output is linked by its route (preset-links.js) unless the caller gives an association.
  const found = p.association ?? presetAssociation(p.route, { node: p.node, parent_node: p.parent_node });
  // What made this: a rebuild wave reads it to find work an older process made.
  const association = found && PROCESS_VERSIONS[p.route] ? { ...found, association_meta: { ...found.association_meta, made_with: PROCESS_VERSIONS[p.route] } } : found;
  const spec = {
    kind: 'morpheus.provider_request/v2', provider: selection.provider, route: p.route, tool: toolName, tool_description: tool.description || '',
    arguments: args, prompt_field: p.prompt_field, schema_hash: toolContractHash(tool),
    // Where the picture is made (imageDispatch): Replicate only for the Wallet, or a shape the person's Higgsfield cannot take.
    ...(dispatch ? { dispatch } : {}),
    ...(selection.source === 'native' ? { native: nativeSpec(ctx, selection, { route: p.route, params: args.params ?? {}, seconds: route.per_second ? args.params?.duration ?? null : null }) } : {}),
    ...(inputs.length ? { inputs, medias_field } : {}), ...(association ? { association } : {}),
    ...(p.dialogue?.length ? { dialogue: p.dialogue } : {}), ...(p.tag_details ? { tag_details: p.tag_details } : {}),
    // Which video prompt preset and basis wrote a clip's prompt (tools/execution.js prepareClipItem, Nik 2026-10-31).
    ...(p.video_prompt ? { video_prompt: p.video_prompt } : {}),
    // A board frame's manifest (who and what its picture shows): the vision verdict checks the frame against it.
    ...(p.frame_manifest ? { frame_manifest: p.frame_manifest } : {}),
    // The board a gated clip was approved under: the automatic extension is gated on the same board later.
    ...(STORYBOARD_GATED_ROUTES.has(p.route) ? { board: p.node ?? null } : {}),
    ...(dissect ? { dissect } : {}), ...(waiting.length ? { waiting_parent: { missing: waiting } } : {}),
  };
  const prepareWith = idempotency_key => execute(ctx, 'prepare', { project_id: p.project_id, idempotency_key, ...wave,
    ...(p.workspace_id ? { workspace_id: p.workspace_id } : {}), ...(p.output_key ? { output_key: p.output_key } : {}), spec });
  let job = await prepareWithKey(prepareWith, wave.wave_id ? waveJobKey(wave.wave_id, wave.item_key, spec) : p.idempotency_key, Boolean(wave.wave_id));
  const readiness = { warnings, readiness: { ready: warnings.length === 0, codes: warnings.map(w => w.code) } };
  if (!waiting.length) return jobResult(job, readiness);
  const list = waiting.map(w => w.step + ' of ' + w.node).join('; ');
  return { ...jobResult(job, { ...readiness, waiting_parent: waiting }),
    summary: `Job ${job.job_id} waits for its parent image (${list}). It is not submitted. Prepare it again with a new idempotency_key once the parent is stored; the waiting job is never submitted and can be cancelled.` };
}

const CLAIMED_JOB_STATES = new Set(['dispatching', 'response_received', 'needs_reconciliation', 'cancelled', 'ingested', 'provider_failed']);

// The params a Replicate (Nano Banana) dispatch sends: the frozen params with Google search grounding ON for every route (Nik 2026-10-31).
// Search is never a priced argument. Grounding per route (GROUNDED_ROUTES only) was tried on 2026-11-09 and every ungrounded call then
// failed at Replicate (live run 2026-11-11: RefreshError invalid_grant on all cast sheets and storyboard frames), so it is on for all.
export const replicateParams = (_spec, params) => ({ ...params, search: true });

export async function executeProviderJob(ctx, p) {
  enabled(ctx);
  const existing = await execute(ctx, 'read', p);
  // Never re-submit a previously claimed request, including an unknown outcome.
  if (CLAIMED_JOB_STATES.has(existing.state)) return jobResult(existing);
  if (existing.state !== 'approved') throw Object.assign(fail('APPROVAL_REQUIRED', 403), { details: { reason: 'This job waits for approval through Story Atom story_atom_approval; a plain chat yes is not approval' } });
  // A job waiting for a parent image has no inputs: it is never submitted, even when it was approved.
  if (existing.spec.waiting_parent) throw Object.assign(fail('parent_not_ready', 409), { details: { missing: existing.spec.waiting_parent.missing } });
  storyAtomUp(ctx);
  return withSession(ctx, existing.spec, async session => {
    const tools = await session.tools();
    const tool = tools.find(t => t.name === existing.spec.tool);
    if (!tool || toolContractHash(tool) !== existing.spec.schema_hash) throw fail('provider_contract_changed', 409);
    validateProviderArguments(tool, existing.spec.arguments);
    // Inputs reach the provider only now, for an approved job, seconds before dispatch (signed URLs last five minutes).
    const replicate = viaReplicate(ctx, existing.spec);
    const bindings = await bridgeInputs(ctx, session, tools, existing, execute, replicate ? { upload: url => ctx.replicate.upload(url) } : {});
    const args = dispatchArguments(existing.spec, bindings);
    validateProviderArguments(tool, args);
    // The Replicate input is checked here too (ratio, resolution, input count), so a refused shape never reaches the claim.
    if (replicate) nanoBananaInput(args.params, inputUrls(args.params));
    // Credentials, tool discovery, input binding and argument checks all happen BEFORE claiming.
    // If the background queue runner claimed the job while this call was bridging inputs, return the current job state.
    let claimed;
    try {
      claimed = await execute(ctx, 'claim', { project_id: p.project_id, job_id: p.job_id, expected_version: p.expected_version });
    } catch (error) {
      if (error.message === 'APPROVAL_REQUIRED' || error.message === 'REVISION_CONFLICT') {
        const latest = await execute(ctx, 'read', p).catch(() => null);
        if (latest && CLAIMED_JOB_STATES.has(latest.state)) return jobResult(latest);
      }
      throw error;
    }
    try {
      const response = replicate ? await ctx.replicate.submit(replicateParams(claimed.spec, args.params)) : await session.call(claimed.spec.tool, args);
      return jobResult(await execute(ctx, 'response', { project_id: p.project_id, job_id: p.job_id, lease_id: claimed.lease_id, response: usageAtSubmit(ctx, claimed, response) }));
    } catch {
      // Once submitted, even a timeout might have spent credits. Do not infer failure or retry.
      try {
        return jobResult(await execute(ctx, 'uncertain', { project_id: p.project_id, job_id: p.job_id, lease_id: claimed.lease_id }));
      } catch {
        return { data: { ...jobView(claimed), reconciliation_required: true, receipt_persistence: 'unconfirmed' },
          summary: 'Submission outcome could not be recorded. Do not resubmit; read this job and reconcile it after the lease expires.' };
      }
    }
  });
}

const flagKind = (ctx, job, kind, message) => ctx.storyAtom.raiseFlag(ctx.owner, { project_id: job.project_id, kind, node: job.spec.association?.node ?? null, message });
// The provider's own reason for a failed job, as it reported it: { status, message } from the first failed status that carries one.
export const providerErrorOf = statuses => {
  const s = (statuses ?? []).find(x => x?.state === 'failed' && typeof x.error === 'string' && x.error) ?? (statuses ?? []).find(x => x?.state === 'failed');
  return s ? { provider_job_id: s.job_id ?? null, status: s.status ?? 'failed', message: s.error ?? null } : null;
};
// What the agent can do next about a failed job: a new attempt of the same item, or the route's fallback model where one is set.
export const failureNext = job => {
  const route = routeOf(job.spec?.route);
  return 'Prepare the item again (prepare_wave_item, same wave and item: it is a new attempt)'
    + (route?.fallback ? ', or on its fallback model (prepare_wave_item with model ' + route.fallback + ', on a connected Higgsfield account)' : '') + '.';
};
const flagFailure = (ctx, job, code, providerError = null) => flagKind(ctx, job, 'provider_failure',
  'The ' + (job.spec.route || 'media') + ' job ' + job.job_id + ' failed at the provider (' + code + (providerError?.message ? ': ' + providerError.message : '') + '). Nothing was linked. ' + failureNext(job));

// 16: a job still running 15 minutes after its receipt is needs_check. It is never resubmitted; one flag says so.
// The receipt time is the job's updated_at (set when the response was recorded). ctx.clock is injectable for tests.
export const NEEDS_CHECK_MS = 15 * 60 * 1000;
// Process-local until a persisted needs_check state exists (see the report): a restart may raise the flag once more.
const needsCheckFlagged = new Set();

// The fallback route on the same inputs: the job's own params (prompt, medias, ratio) with the route's fallback model and args.
const fallbackArguments = job => ({ ...job.spec.arguments, params: { ...(job.spec.arguments.params || {}), ...providerArguments(job.spec.route, {}, { fallback: true }).arguments.params } });

// 03 price rule (Lead decision): a fallback is covered by the original approval only when its route-table price is at most
// the approved item's price. Both are priced on the arguments each job would submit. An unknown price is not covered.
export function fallbackPrices(job, args) {
  const route = routeOf(job.spec?.route);
  const p = job.spec?.arguments?.params || {};
  const routeDefault = Boolean(route && p.model === route.model && Object.entries(route.args || {}).every(([k, v]) => p[k] === v));
  return { approved: tablePrice(p), fallback: tablePrice(args.params || {}), routeDefault };
}
// No price blocking (owner decision 2026-11-09): the fallback is covered by the item's approval whatever its price; prices are information only.
const isCovered = () => true;

// A re-submission of the same frozen job (04, 03 retry once). The store creates the retry approved when the original approval
// covers it, otherwise prepared (waiting for a fresh APPROVE). Only an approved retry is submitted, through the same gate as
// any approved job. A job that is itself a retry never retries again, so a chain is at most two submissions. Returns
// { retry, submitted } with submitted null while the retry waits. Throws when an approved retry cannot be submitted.
async function resubmit(ctx, p, job, reason, args, covered) {
  if (job.retry_of) throw Object.assign(fail('retry_exhausted', 409), { details: { job_id: job.job_id } });
  const retry = await execute(ctx, 'prepare_retry', { project_id: p.project_id, retry_of: job.job_id, reason, covered, idempotency_key: 'retry-' + job.job_id,
    spec: { ...job.spec, arguments: args } });
  if (retry.state !== 'approved') return { retry, submitted: null };
  // An uncovered retry must never stay approved: the queue would submit it at the higher price without a new APPROVE.
  if (!covered) {
    await execute(ctx, 'cancel', { project_id: p.project_id, job_id: retry.job_id }).catch(() => null);
    throw Object.assign(fail('APPROVAL_REQUIRED', 403), { details: { job_id: retry.job_id } });
  }
  let submitted;
  try {
    submitted = await executeProviderJob(ctx, { project_id: p.project_id, job_id: retry.job_id, expected_version: retry.version });
  } catch (error) {
    await execute(ctx, 'cancel', { project_id: p.project_id, job_id: retry.job_id }).catch(() => null);
    throw error;
  }
  // The original is closed once its retry is submitted, so a later collect of it cannot run its checks or fallback again.
  await execute(ctx, 'ingest_fail', { project_id: p.project_id, job_id: job.job_id, error_code: 'superseded_by_retry' });
  return { retry, submitted: { ...submitted, data: { ...submitted.data, retry_of: job.job_id, retry_reason: reason },
    summary: `Job ${job.job_id} was re-submitted as ${retry.job_id} (${reason}). Collect the new job.` } };
}

// 16: the provider still runs after 15 minutes: needs_check, one flag, nothing else. Before that the job keeps polling.
async function stillRunning(ctx, job, statuses, running) {
  const elapsed = (ctx.clock ? ctx.clock() : Date.now()) - Date.parse(job.updated_at);
  const provider = { provider_status: 'running', provider_jobs: statuses.map(({ job_id, state }) => ({ job_id, state })) };
  if (!(elapsed >= NEEDS_CHECK_MS)) return { ...jobResult(job, { ...provider, poll_after_seconds: 10 }),
    summary: `The provider is still working (${running} of ${statuses.length} running). Nothing is stored yet.` };
  if (!needsCheckFlagged.has(job.job_id)) {
    await flagKind(ctx, job, 'needs_check', 'The ' + (job.spec.route || 'media') + ' job ' + job.job_id + ' has run at the provider for over 15 minutes. It was not resubmitted; check it at the provider.');
    needsCheckFlagged.add(job.job_id);
  }
  return { ...jobResult(job, { ...provider, state: 'needs_check' }), summary: 'The provider has not finished after 15 minutes. Flagged for a check; nothing was resubmitted.' };
}

// The aspect ratio the job asked for (spec params aspect_ratio "W:H" gives W/H). Absent, 'auto' or malformed: no ratio check.
export function expectedRatio(job) {
  const m = /^(\d+):(\d+)$/.exec(job.spec.arguments?.params?.aspect_ratio ?? '');
  return m && Number(m[2]) > 0 ? Number(m[1]) / Number(m[2]) : null;
}

// 03/04: a definite provider failure (never an unknown submit outcome) gets the route's fallback once, on the same inputs.
// A fallback the approval does not cover (priced above the approved item, or the approval has lapsed) is prepared and
// waits for a fresh APPROVE, with one flag that says why. If the fallback cannot start, or this job is already a retry,
// the job fails and is flagged.
async function failedAtProvider(ctx, p, job, code, providerError = null) {
  const route = routeOf(job.spec.route);
  let waiting = null;
  if (expectedKind(job.spec.tool) !== 'image' && !job.retry_of && route?.fallback) {
    const args = fallbackArguments(job);
    const prices = fallbackPrices(job, args);
    const covered = isCovered(prices);
    try {
      const { retry, submitted } = await resubmit(ctx, p, job, 'fallback', args, covered);
      if (submitted) return submitted;
      waiting = { retry, prices, covered };
    } catch { /* the fallback did not start: the failure stands */ }
  }
  const failed = await execute(ctx, 'ingest_fail', { project_id: p.project_id, job_id: job.job_id, error_code: code });
  const why = providerError ? { provider_error: providerError } : {};
  if (waiting) {
    await flagKind(ctx, failed, 'provider_failure', fallbackWaitingMessage(job, code, waiting));
    return { ...jobResult(failed, { ...why, fallback_job_id: waiting.retry.job_id, fallback_state: waiting.retry.state }),
      summary: `Job ${job.job_id} failed at the provider. Its fallback ${waiting.retry.job_id} is prepared and waits for a fresh APPROVE.` };
  }
  await flagFailure(ctx, failed, code, providerError);
  return { ...jobResult(failed, { ...why, provider_reported_error: Boolean(providerError?.message) || failed.response?.isError === true, next: failureNext(failed) }),
    summary: `Job ${job.job_id} failed at the provider${providerError?.message ? ': ' + providerError.message : ''}. ${failureNext(failed)}` };
}
function fallbackWaitingMessage(job, code, { prices, covered }) {
  const why = covered ? 'the original approval has lapsed'
    : prices.approved === null || prices.fallback === null ? 'its price cannot be checked against the approved item'
      : 'the fallback costs ' + prices.fallback + ' credits, above the approved item at ' + prices.approved;
  return 'The ' + (job.spec.route || 'media') + ' job ' + job.job_id + ' failed at the provider (' + code + '). Its fallback was prepared, not submitted: '
    + why + '. Nothing was linked; a fresh APPROVE is needed to run the fallback.';
}

// 03 AUTO CHECKS: an output that fails its checks is never stored. It is retried ONCE with the same frozen spec (the
// output arrived, so the submit outcome is known); a retry that fails its checks too is flagged and stops.
async function failedChecks(ctx, p, job, problems) {
  const found = problems.map(x => x?.code ?? x).join(', ');
  if (expectedKind(job.spec.tool) !== 'image') {
    try {
      const { submitted } = await resubmit(ctx, p, job, 'auto_check', job.spec.arguments, true);
      if (submitted) return submitted;
    } catch { /* no retry left or it could not start: stop below */ }
  }
  const failed = await execute(ctx, 'ingest_fail', { project_id: p.project_id, job_id: job.job_id, error_code: 'auto_check_failed' });
  await flagKind(ctx, failed, 'auto_check_failed', 'The output of job ' + job.job_id + ' failed its checks (' + found + ') and was not stored.');
  return jobResult(failed);
}

// After response_received: poll the provider's own job (its read-only status tool, so no spend and no new approval),
// then download, verify, store and finalize every result, linked with the job's frozen association (in request order:
// a slower older job lands in version history, never over a newer one). Then hand the links to Story Atom (held while it
// is unreachable), and check a clip's dialogue.
// The vision verdict of a stored result against its references (ctx.visionVerdict). No vision model is wired: app.js does not set the hook,
// so the verdict is not_run. A hook that throws gives an error verdict; it never fails a stored job. Shape: { status, mismatches: [{ what, expected, found }] }.
const VERDICT_STATUSES = new Set(['match', 'mismatch', 'not_run', 'error']);
export async function visionVerdictOf(ctx, job, files) {
  if (typeof ctx.visionVerdict !== 'function') return { status: 'not_run', reason: 'no_vision_hook', mismatches: [] };
  try {
    const v = await ctx.visionVerdict({ job, files, references: job.spec.inputs ?? [], manifest: job.spec.frame_manifest ?? null });
    if (!VERDICT_STATUSES.has(v?.status)) return { status: 'error', reason: 'invalid_verdict', mismatches: [] };
    const mismatches = Array.isArray(v.mismatches) ? v.mismatches.map(m => ({ what: String(m?.what ?? ''), expected: m?.expected ?? null, found: m?.found ?? null })) : [];
    return { status: v.status, ...(v.reason !== undefined ? { reason: String(v.reason) } : {}), mismatches };
  } catch (error) {
    return { status: 'error', reason: String(error?.message ?? error), mismatches: [] };
  }
}

export async function collectProviderJob(ctx, p) {
  let job = await execute(ctx, 'read', p);
  const link = p.link !== false;
  if (job.state === 'provider_failed' || job.state === 'ingested') return jobResult(job);
  if (job.state !== 'response_received') throw fail('invalid_state', 409);
  const io = ioFor(job.spec.provider);
  const replicate = viaReplicate(ctx, job.spec);
  const receipt = replicate ? payloadOf(job.response) : null;
  const ids = replicate ? (isPredictionId(receipt?.job_id) ? [receipt.job_id] : []) : receiptJobIds(job.response).slice(0, io.maxJobs);
  if (!ids.length) {
    // A rejected server key is named (with its fix in error_fix); any other provider refusal stays provider_reported_error.
    if (job.response?.isError) return failedAtProvider(ctx, p, job, refusalCodeOf(job.response), refusalErrorOf(job.response));
    throw fail('provider_receipt_unrecognized', 502);
  }
  // A Replicate prediction is read with GET /v1/predictions/{id} (reads only); everything else with the provider's own status tool.
  const statuses = replicate ? await ctx.replicate.statuses(ids) : await withSession(ctx, job.spec, async session => {
    const poll = (await session.tools()).find(t => t.name === io.pollTool);
    if (!poll) throw fail('provider_tool_not_found', 404);
    const args = { jobs: ids.map((job_id, index) => ({ index, job_id })), timeout_seconds: Math.min(p.wait_seconds ?? 0, io.maxWaitSeconds) };
    validateProviderArguments(poll, args);
    return pollStatuses(await session.call(io.pollTool, args), ids);
  });
  const running = statuses.filter(s => s.state === 'running');
  if (running.length) return stillRunning(ctx, job, statuses, running.length);
  // A native job's id belongs to Morpheus Wire's own account: it is never offered to a person's provider as a reusable job id (provider-io.js).
  const outputs = statuses.flatMap(s => (s.state === 'done' ? s.urls.map((url, n) => ({ provider_job_id: (job.spec.native ? 'native:' : '') + (n ? s.job_id + ':' + n : s.job_id), url })) : []));
  if (!outputs.length) {
    if (statuses.every(s => s.state === 'failed')) return failedAtProvider(ctx, p, job, 'provider_job_failed', providerErrorOf(statuses));
    job = await execute(ctx, 'ingest_fail', { project_id: p.project_id, job_id: job.job_id, error_code: 'provider_output_missing' });
    await flagFailure(ctx, job, 'provider_output_missing');
    return jobResult(job);
  }
  const kind = expectedKind(job.spec.tool);
  // Every output is downloaded and checked before anything is stored: one failed check holds the whole job back.
  const downloads = [];
  const expectRatio = expectedRatio(job);
  for (const out of outputs) downloads.push({ out, file: await ctx.outputs(job.spec.provider, out.url, { expectedKind: kind, expectRatio }) });
  const problems = downloads.flatMap(({ file }) => file.problems ?? []);
  if (problems.length) return failedChecks(ctx, p, job, problems);
  const media = [], links = [], files = [];
  let associationError = null;
  for (const [k, { out, file }] of downloads.entries()) {
    const slot = await execute(ctx, 'ingest_reserve', { project_id: p.project_id, job_id: job.job_id, provider_job_id: out.provider_job_id,
      filename: 'output_' + k + '.' + extensionOf(file.mime), mime_type: file.mime, size: file.size });
    if (!slot.media_id) break; // another collector finished this job
    if (slot.status === 'pending') await ctx.repo.store(slot.object_path, file.bytes, file.mime);
    const done = await execute(ctx, 'ingest_finalize', { project_id: p.project_id, job_id: job.job_id, media_id: slot.media_id, sha256: file.sha256,
      width: file.width, height: file.height, source_host: file.source_host, link: link && k === 0 });
    if (done.association_error) associationError = done.association_error;
    if (done.association?.links) links.push(...done.association.links);
    media.push(slot.media_id);
    files.push({ media_id: slot.media_id, ...file });
  }
  job = media.length ? await execute(ctx, 'ingest_complete', { project_id: p.project_id, job_id: job.job_id, media_ids: media }) : await execute(ctx, 'read', p);
  const after = links.length ? await afterLink(ctx, p.project_id, links) : { held: false };
  if (associationError) await ctx.storyAtom.raiseFlag(ctx.owner, { project_id: p.project_id, kind: 'link_failed', node: job.spec.association?.node ?? null,
    message: 'The result of job ' + job.job_id + ' was stored but could not be linked (' + associationError + ').' });
  let dissected = null;
  // Stored without linking (link false): nothing is cut or linked either; the crops follow when it is linked and cut later.
  if (job.spec.dissect && link && files[0] && job.state === 'ingested') {
    try { dissected = await dissectAfterIngest(ctx, job, files[0]); }
    catch (error) {
      await ctx.storyAtom.raiseFlag(ctx.owner, { project_id: p.project_id, kind: 'dissect_failed', node: job.spec.association?.node ?? null,
        message: 'The result of job ' + job.job_id + ' was stored but could not be cut at its known lines (' + error.message + ').' });
      dissected = { error: error.message };
    }
  }
  // The verdict is data for the reviewer. A redo is only suggested (a positive retry_budget on the job and a mismatch): nothing is spent here.
  const verdict = files.length ? await visionVerdictOf(ctx, job, files) : null;
  const redo = verdict?.status === 'mismatch' && Number.isInteger(job.spec.retry_budget) && job.spec.retry_budget > 0;
  const dialogue = ['clip', 'clip_extend'].includes(job.spec.route) && files[0] ? await checkClipDialogue(ctx, job, files[0]) : null;
  const recomposed = job.state === 'ingested' && !associationError ? await recomposeEditedBoard(ctx, job) : null;
  return { ...jobResult(job, { association_error: associationError, links_held: after.held, dialogue, dissected, ...(recomposed ? { recomposed } : {}), verdict, ...(redo ? { redo_suggested: true } : {}) }),
    summary: `Stored ${media.length} verified output${media.length === 1 ? '' : 's'}${links.length ? (after.held ? '; links held until Story Atom is back' : ' and linked them') : ''}.` };
}

// An edited storyboard frame takes its place on its board at once, the way a new storyboard composes its board. A failure is flagged; the edit stands.
export async function recomposeEditedBoard(ctx, job, compose = composeBoardTool) {
  const link = job.spec?.association;
  const node = job.spec?.route === 'image_edit' && link?.role === 'frame' ? link.association_meta?.board_node : null;
  if (!node || !job.workspace_id) return null;
  try {
    const { data } = await compose(ctx, { project_id: job.project_id, workspace_id: job.workspace_id, node });
    return { board: node, media_id: data?.media_id ?? null };
  } catch (error) {
    await ctx.storyAtom.raiseFlag(ctx.owner, { project_id: job.project_id, kind: 'recompose_failed', node, message: 'The edited frame was saved, but its board could not be recomposed (' + error.message + ').' });
    return { board: node, error: error.message };
  }
}
const composeBoardTool = async (ctx, p) => {
  const { composeTools } = await import('../tools/compose.js');
  return composeTools.find(t => t.name === 'compose_director_board').run(ctx, p);
};

// Whisper check of a rendered clip, and its ONE automatic dialogue extension (03).
export async function checkClipDialogue(ctx, job, file) {
  const timePoints = job.spec.dialogue || [];
  const record = (outcome, extra = {}) => execute(ctx, 'dialogue_check', { project_id: job.project_id, job_id: job.job_id, outcome, ...extra });
  if (!timePoints.some(tp => (tp.lines || []).length)) { await record('complete', { struck: timePoints.map(t => t.time_point) }); return { outcome: 'complete', struck: timePoints.map(t => t.time_point) }; }
  const flag = (kind, message, node = null) => ctx.storyAtom.raiseFlag(ctx.owner, { project_id: job.project_id, kind, node, message });
  let transcript;
  try {
    if (!ctx.transcribe) throw fail('transcription_unavailable', 503);
    transcript = await ctx.transcribe(file.bytes, file.mime);
  } catch (error) {
    await record('unavailable');
    await flag('dialogue_check_unavailable', 'The dialogue of clip ' + file.media_id + ' could not be checked (' + error.message + ').');
    return { outcome: 'unavailable' };
  }
  const result = compareDialogue(transcript, timePoints);
  if (result.complete) { await record('complete', { struck: result.struck }); return { outcome: 'complete', struck: result.struck }; }
  if (job.extension_of || job.spec.route === 'clip_extend') {
    await record('flagged', { struck: result.struck, missing: result.missing });
    await flag('dialogue_incomplete', STILL_MISSING, result.first_missing);
    return { outcome: 'flagged', struck: result.struck, missing: result.missing };
  }
  // The automatic extension is a paid job that starts with no person's request. With price approval removed (owner decision 2026-11-09) it
  // starts only when the server opts in (config autoClipExtension, AUTO_CLIP_EXTENSION=true); otherwise the gap is flagged for the person.
  if (ctx.config?.autoClipExtension !== true) {
    await record('flagged', { struck: result.struck, missing: result.missing });
    await flag('dialogue_incomplete', 'The dialogue of clip ' + file.media_id + ' is incomplete from ' + result.first_missing + '. The automatic extension is off (AUTO_CLIP_EXTENSION); extend or redo the clip on request.', result.first_missing);
    return { outcome: 'flagged', struck: result.struck, missing: result.missing, reason: 'auto_extension_off' };
  }
  try {
    // The extension is a clip of the same board: it starts only while that board is still approved (it bypasses prepare).
    await assertStoryboardApproved(ctx, { project_id: job.project_id, workspace_id: job.workspace_id ?? null, route: 'clip_extend',
      node: job.spec.board ?? null, association: job.spec.association, inputs: job.spec.inputs ?? [] }, { strict: true });
    if (!ctx.trimTail) throw fail('trim_unavailable', 503);
    const tail = await ctx.trimTail(file.bytes, EXTEND_TAIL_SECONDS);
    const slot = await ctx.repo.media(ctx.owner, 'derive_clean_reserve', { project_id: job.project_id, of_media_id: file.media_id, kind: 'morpheus.clip_tail/v1',
      filename: 'tail.mp4', mime_type: 'video/mp4', size: tail.length });
    await ctx.repo.store(slot.object_path, tail, 'video/mp4');
    await ctx.repo.media(ctx.owner, 'derive_finalize', { project_id: job.project_id, media_id: slot.media_id });
    const route = routeOf('clip_extend');
    const params = { ...(job.spec.arguments.params || {}), ...route.args, model: route.model, prompt: extensionPrompt(result.remaining, job.spec.tag_details) };
    delete params.medias;
    const inputs = [{ role: route.video_role, media_id: slot.media_id }];
    const spec = { kind: 'morpheus.provider_request/v2', provider: job.spec.provider, route: 'clip_extend', tool: job.spec.tool, tool_description: job.spec.tool_description || '',
      arguments: { ...job.spec.arguments, params: { ...params, medias: inputs.map(i => ({ role: i.role, value: i.media_id })) } }, schema_hash: job.spec.schema_hash,
      inputs, medias_field: 'params.medias', dialogue: result.remaining, ...(job.spec.tag_details ? { tag_details: job.spec.tag_details } : {}),
      ...(job.spec.native ? { native: { ...job.spec.native, route: 'clip_extend', estimate: { ...job.spec.native.estimate, credits: tablePrice({ model: route.model, ...route.args }, EXTEND_TAIL_SECONDS) } } } : {}),
      ...(job.spec.association ? { association: { ...job.spec.association, slot: 'clip_extension' } } : {}) };
    const extension = await execute(ctx, 'prepare_extension', { project_id: job.project_id, extension_of: job.job_id, idempotency_key: 'extend-' + job.job_id, spec });
    await record('extended', { struck: result.struck, missing: result.missing });
    return { outcome: 'extended', struck: result.struck, missing: result.missing, extension_job_id: extension.job_id };
  } catch (error) {
    await record('flagged', { struck: result.struck, missing: result.missing });
    await flag('dialogue_incomplete', 'The dialogue of clip ' + file.media_id + ' is incomplete from ' + result.first_missing + ' and the automatic extension could not start (' + error.message + ').', result.first_missing);
    return { outcome: 'flagged', struck: result.struck, missing: result.missing };
  }
}

// A job that failed at the provider is read with the provider's own reason: its status is read again (a read, never a submission),
// since the store keeps only the error code. A reason that cannot be read now leaves provider_error null.
export async function providerErrorFor(ctx, job) {
  if (job.state !== 'provider_failed' || job.error_code !== 'provider_job_failed') return null;
  try {
    if (job.spec?.dispatch === 'replicate') {
      const id = payloadOf(job.response)?.job_id;
      if (!ctx.replicate || !isPredictionId(id)) return null;
      return providerErrorOf(await ctx.replicate.statuses([id]));
    }
    const io = ioFor(job.spec.provider);
    const ids = receiptJobIds(job.response).slice(0, io.maxJobs);
    if (!ids.length) return null;
    return providerErrorOf(await withSession(ctx, job.spec, async session => {
      const poll = (await session.tools()).find(t => t.name === io.pollTool);
      return poll ? pollStatuses(await session.call(io.pollTool, { jobs: ids.map((job_id, index) => ({ index, job_id })), timeout_seconds: 0 }), ids) : [];
    }));
  } catch { return null; }
}
export const readProviderJob = async (ctx, p) => {
  const job = await execute(ctx, 'read', p);
  const why = await providerErrorFor(ctx, job);
  return why ? { ...jobResult(job, { provider_error: why, provider_reported_error: Boolean(why.message), next: failureNext(job) }) } : jobResult(job);
};

// A manual image retry creates a fresh frozen job only after a confirmed failure. It never dispatches;
// the normal wave approval and one-shot execution claim remain the only paid submission path.
export async function manualRetryImageJob(ctx, p) {
  const original = await execute(ctx, 'read', p);
  if (original.state !== 'provider_failed' || expectedKind(original.spec?.tool) !== 'image'
    || (original.outputs || []).some(o => o.status === 'ready')) throw fail('manual_retry_unavailable', 409);
  const retry = await ctx.repo.executionManualRetry(ctx.owner, { project_id: p.project_id, job_id: p.job_id });
  return { ...jobResult(retry, { manual_retry_of: original.job_id }),
    summary: `Prepared one manual image retry ${retry.job_id} for confirmed failure ${original.job_id}. It requires fresh approval and has not been submitted.` };
}
export const cancelProviderJob = async (ctx, p) => jobResult(await execute(ctx, 'cancel', p));
export const recoverProviderJob = async (ctx, p) => jobResult(await execute(ctx, 'recover', p));
// Rows that name a job (events, a wave's jobs and items) read back with that job's final prompt, from the job's stored spec (no second composition).
// One read per distinct job; a job that cannot be read leaves final_prompt null rather than failing the listing.
export async function withFinalPrompts(ctx, project_id, rows, jobIdOf = r => r.job_id) {
  const ids = [...new Set(rows.map(jobIdOf).filter(Boolean))];
  const prompts = new Map(await Promise.all(ids.map(async job_id => [job_id, await execute(ctx, 'read', { project_id, job_id }).then(j => finalPromptOf(j.spec), () => null)])));
  return rows.map(r => ({ ...r, final_prompt: prompts.get(jobIdOf(r)) ?? null }));
}
export const executionUpdates = async (ctx, p) => {
  const data = await execute(ctx, 'events', p);
  return { data: { ...data, events: await withFinalPrompts(ctx, p.project_id, data.events ?? []) },
  summary: 'Committed execution events. Advance the cursor only after applying them; read changed jobs for their current state.' };
};
