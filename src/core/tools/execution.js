import { createHash } from 'node:crypto';
import { z } from 'zod';
import { cancelProviderJob, collectProviderJob, presetFields, executeProviderJob, executionUpdates, manualRetryImageJob, prepareProviderJob, providerTools, readProviderJob, recoverProviderJob, styleReferenceImage } from '../execution/jobs.js';
import { toolContractHash } from '../execution/provider-session.js';
import { CLIP_ASPECT_VERSION, ROUTES, assertRouteReady, beatWindow, clipSeconds, routeOf, BOARD_MAX_FRAMES } from '../execution/routes.js';
import { assertCastSheets, clipAspectOf, coded, waveItemRequest, validateBoardFrameContext } from '../execution/waves.js';
import { bytesOf, composeBoardSheets, dissectAfterIngest, storeDerived } from '../compose/service.js';
import { resolveAt, reuseFor } from '../compose/reference-sheets.js';
import { NO_MOUTHING, audioWindow, cutAudio, deliveryOf, lipsyncFor } from '../execution/audio-segment.js';
import { currentSlots, linkMedia } from '../execution/links.js';
import { refuseSafetyMark } from '../execution/exploration-import.js';
import { subtractDialogue, clipPromptPieces, budgetClipPrompt, imageEditPrompt, outputFraming, GROUNDING_VIDEO_DECOUPLE_PREPROMPT } from '../prompts/presets.js';
import { SEEDANCE_PROMPT_MAX } from '../execution/native-higgsfield.js';
import { assertStoryboardApproved } from '../execution/review.js';
import { presetAssociation } from '../execution/preset-links.js';
import { castCellsRunKey, makeCastCells } from '../compose/cast-cells.js';
import { ensureLocationWorld } from '../execution/spatial-world.js';
import { ensureBoardScene } from '../execution/spatial-scene.js';
import { PRESET_ROUTES, graphAnswerFields } from '../prompts/route-prompts.js';
import { jobId, mediaId, nodeId, projectId, slotId, timePoint, waveId, workspaceId } from '../ids.js';
import { role } from './schemas.js';
import { GROUNDING_SENTENCE, assertGroundingFits, boardTimePointsOf, groundingMedia, linkGrounding } from '../execution/grounding.js';
import { auditBoardSlices } from '../execution/video-prompt.js';

const project = { project_id: projectId };
const job = { ...project, job_id: jobId };
const version = { expected_version: z.number().int().positive() };
const provider = z.enum(['higgsfield', 'runway']);
// A job runs on Higgsfield (the person's connected account) or on the Morpheus Wallet (Morpheus Wire's own hosted routes). Runway is accepted
// as a choice the person can make in the Studio and refused with provider_not_supported (no input/output bridge here, PROVIDER_IO).
// Optional: left out, the provider selected in the person's account (read by this service), else the Wallet (execution/native.js selectRoute).
const jobProvider = z.enum(['higgsfield', 'runway', 'morpheus_wallet']).optional();
const PROVIDER_OPTIONAL = 'provider is OPTIONAL: left out, the job runs on the provider currently selected in the person\'s account, else on the Morpheus Wallet. ' +
  'When the person names one, pass it: higgsfield (their connected Higgsfield account: Nano Banana images are made there too) or morpheus_wallet (hosted: images on Replicate Nano Banana 2.1, clips on Seedance). ' +
  'dispatched_on says where a job went. A missing or expired connection is refused with provider_not_connected; runway with provider_not_supported. ';
// A wave item's key, as the wave stores it (node:slot or node:slot:time_point).
const itemKey = z.string().regex(/^[a-z0-9_]+(:[a-z0-9_]+){0,4}$/);
// An input: the provider medias role and the Morpheus media item it carries. A reference, icon, state, sheet or style reference
// names the node it is linked under (node); it is sent as its name-tagged copy, stamped when the job is dispatched.
// step names an input of a preset route (location_final: perspective = image 1, draft = image 2; location_icon: draft;
// cast_turnaround: style = image 2 (the STYLE REFERENCE, required), photo = image 3 (the person's own photo, optional)).
const input = z.object({ role: z.string().regex(/^[a-z_]{1,40}$/), media_id: mediaId, node: nodeId.optional(), step: z.enum(['draft', 'perspective', 'style', 'base', 'photo', 'exploration', 'grounding']).optional() }).strict();
// The graph fields a preset route builds its prompt from (the caller gives fields, never the prompt). Unset STYLE LINE and
// CONTENTS are read from Story Atom. A cast uses appearance, age, wardrobe and mark; a prop uses look.
const graphFields = z.object({ name: z.string().trim().min(1).max(100).optional(), look: z.string().max(2000).optional(), mark: z.string().max(200).optional(),
  appearance: z.string().max(2000).optional(), age: z.string().max(100).optional(), wardrobe: z.string().max(2000).optional(),
  contents: z.array(z.string().max(200)).max(50).optional(), lighting: z.string().max(200).optional(), states: z.array(z.string().max(200)).max(35).optional(),
  style_line: z.string().max(2000).optional(), director_note: z.string().max(1000).optional(), staging: z.string().max(1000).optional(),
  // The full Story Atom location slice (node, description, sub-locations, props, fixtures, layout notes, interior|exterior).
  // Built into CONTENTS tags by code with all people and cast and their actions stripped (presets.js locationContentsTags).
  location_slice: z.record(z.string(), z.unknown()).optional() }).strict();
// Where the stored result lands: link_media fields, frozen with the job (01 §3; time_point is the snap-back).
const target = z.object({ node: nodeId, time_point: timePoint.optional() }).strict();
const association = z.object({ role, node: nodeId.optional(), targets: z.array(target).min(1).max(30).optional(), slot: slotId.optional(),
  workspace_id: workspaceId.optional(), time_point: timePoint.optional(), rebase: z.boolean().optional(), label: z.string().max(100).optional(),
  association_meta: z.record(z.string(), z.unknown()).optional() }).strict().refine(a => Boolean(a.node) !== Boolean(a.targets), 'node or targets is required');
// A clip's time points and their dialogue lines, in clip order: what the Whisper check compares (03).
// What a generation is cut into after it is stored (04 OUTPUT + DISSECT): a cast turnaround into its crops, a prop grid
// into its cells. (Phase 5: the storyboard grid dissect is gone with its route — a frame is stored whole, never cut.)
const dissect = z.discriminatedUnion('kind', [
  z.object({ kind: z.literal('turnaround'), mark: z.boolean().optional() }).strict(),
  z.object({ kind: z.literal('prop_grid'), cells: z.array(z.object({ node: nodeId }).strict()).min(1).max(36) }).strict(),
]);
const dialogue = z.array(z.object({ time_point: timePoint, lines: z.array(z.string().max(2000)).max(20) }).strict()).max(BOARD_MAX_FRAMES);
const read = { bucket: 'media_drive', scope: ['projects:read', 'media:read'], readOnly: true, render: 'json' };
const write = { bucket: 'media_drive', scope: ['projects:write', 'media:write'], mutation: true, render: 'json' };
// The graph is the source (Nik): a wave item is prepared from the approved wave's own record. The route, node, parent, tool and
// priced params are the item's; the inputs (template, style reference, parent sheet, chained images) and the prompt fields come
// from the graph. Only the wave, the item key and the provider are named; nothing here submits a job.
// The prompt steer of a wave item (agent steer): prompt_override replaces the route's prompt, prompt_append adds to it, redo_note is the
// person's note for a redo. Every prepare of a wave item takes them, so the same steer reaches every route.
const steerOf = (p, request) => ({ prompt_override: p.prompt_override, prompt_append: p.prompt_append, redo_note: request.redo_note });
// Adds advisory warnings to a prepared result and recomputes its readiness (no warnings, no change).
const withWarnings = (r, extra) => {
  if (!r?.data || !extra?.length) return r;
  const warnings = [...(r.data.warnings ?? []), ...extra];
  return { ...r, data: { ...r.data, warnings, readiness: { ready: warnings.length === 0, codes: warnings.map(w => w.code) } } };
};
export async function prepareWaveItem(ctx, p) {
  const wave = await ctx.repo.wave(ctx.owner, 'read', { project_id: p.project_id, wave_id: p.wave_id });
  if (!wave) throw coded('WAVE_UNKNOWN', 404, { wave_id: p.wave_id });
  if (wave.state !== 'approved') throw coded('WAVE_NOT_APPROVED', 403, { wave_id: p.wave_id, state: wave.state });
  const stored = await waveItemRequest(ctx, { project_id: p.project_id, wave_id: p.wave_id, item_key: p.item });
  // model: the item's fallback model (the wave lists it), after the route model failed at the provider; route_mismatch for any other.
  const request = p.model ? { ...stored, arguments: { ...stored.arguments, params: { ...(stored.arguments?.params ?? {}), model: p.model } } } : stored;
  // The same gate as prepare_provider_job: a route not ready is refused before anything is stored.
  assertRouteReady(ctx, request.route);
  // Optional grounding media: refused before anything is stored when a key does not fit the item's route.
  assertGroundingFits(request.route, p.grounding_media);
  if (['location_draft', 'location_icon', 'location_final'].includes(request.route)) await ensureLocationWorld(ctx, { project_id: p.project_id, workspace_id: request.workspace_id, node: request.node });
  if (request.route === 'location_draft') await linkGrounding(ctx, { project_id: p.project_id, workspace_id: request.workspace_id, route: request.route, node: request.node, grounding: p.grounding_media });
  // Phase 5: grounding cells given with a frame item are that frame's staged render: link them before the prepare reads
  // the time point's grounding_frame slot, so the render is image 1 of this frame's job.
  if (request.route === 'board_frame' && p.grounding_media?.cells) await linkGrounding(ctx, { project_id: p.project_id, workspace_id: request.workspace_id, route: 'board_frame', node: request.node, grounding: p.grounding_media, boardTimePoints: await boardTimePointsOf(ctx, { project_id: p.project_id, workspace_id: request.workspace_id, node: request.node, dissect: request.dissect }) });
  if (request.route === 'board_frame') return prepareBoardFrameItem(ctx, p, request);
  if (request.route === 'image_edit') {
    const { edit: { change, media_id, association }, ...job } = request;
    return prepareProviderJob(ctx, { ...job, prompt: imageEditPrompt(change), inputs: [{ role: 'image_references', media_id }], association, provider: p.provider, idempotency_key: p.idempotency_key, prompt_field: 'params.prompt', ...steerOf(p, request) });
  }
  if (request.route === 'clip' || request.route === 'music_video_clip') return prepareClipItem(ctx, p, request);
  if (request.route === 'cast_cells') {
    // A cast sheet has no prompt: a steer sent with it is not used, and the result says so.
    const started = await startCastCellsItem(ctx, p, request);
    const unused = [
      ...(p.prompt_override !== undefined || p.prompt_append !== undefined ? [{ code: 'prompt_not_applicable', message: 'A cast sheet has no prompt; the prompt given was not used.', route: 'cast_cells' }] : []),
      ...(request.redo_note ? [{ code: 'redo_note_not_applicable', message: 'A cast sheet made cell by cell has no prompt; the redo note was not used.', route: 'cast_cells' }] : []),
    ];
    return unused.length ? withWarnings(started, unused) : started;
  }
  const { state_nodes = [], ...graph } = await itemGraph(ctx, p, request);
  // A prop's grid cuts into the prop and each of its confirmed states, in the order the prompt lists them.
  const dissect = request.route === 'prop_grid' ? { dissect: { kind: 'prop_grid', cells: [request.node, ...state_nodes].map(node => ({ node })) } } : {};
  // The prompt field is the provider's default: a wave item never names its own.
  return prepareProviderJob(ctx, { ...request, ...dissect, graph, provider: p.provider, idempotency_key: p.idempotency_key, prompt_field: 'params.prompt', ...steerOf(p, request) });
}
// A storyboard item of an approved wave builds its own inputs (EJ 2026-10-26): Story Atom gives the board holding the item's time point
// (cells with verbatim source, location, cast, props, style line, and each entity's confirmed states with their time points); this
// service resolves each entity's pictures from its own links in this workspace (cast sheet crops, the location's icon and top-down,
// sub-location icons, prop cells, the same for each state); compose_board_sheets builds the cell guide and the location, cast and prop
// sheets, each entity at the state covering its time points (MEDIA_LOCKED §3); the cut plan freezes the cells, the sidebar cast and the
// top-down for the director board. A missing reference refuses the item before anything is stored (references_missing).
const CAST_CROPS = { front: 'front', back: 'back', icon: 'icon', eyes: 'eyes', back_of_head: 'back_head', mark: 'mark' };
// A state's pictures, in the shape of its base's: a state sheet is cut at the base sheet's lines and its icon is state_icon; a place
// state is an edit of the top-down and keeps the base's eye-level icon; a prop state is its grid cell.
async function stateImages(kind, state, slotsOf, base) {
  const { links, slot } = await slotsOf(state.node);
  const cur = links.filter(l => !l.is_stale);
  const crop = suffix => cur.find(l => l.slot && l.slot !== 'state_icon' && l.slot.endsWith('_' + suffix))?.media_id;
  const pick = o => Object.fromEntries(Object.entries(o).filter(([, v]) => v));
  if (kind === 'cast') return pick({ ...Object.fromEntries(Object.entries(CAST_CROPS).filter(([k]) => k !== 'icon').map(([k, v]) => [k, crop(v)])), icon: slot('state_icon') });
  if (kind === 'location') return pick({ topdown: cur.find(l => l.slot === 'location_state' || l.role === 'state')?.media_id, icon: base.icon });
  return pick({ cell: cur.find(l => l.slot === 'prop_grid_cell')?.media_id ?? slot('prop_base') });
}
// A state with no picture of its own and no twin with one (reuseFor source null) has no look to draw yet: it is left out, so the
// entity is drawn from its identity at that time point and the state is named in omitted (a state picture is made by its own
// references route, which may not be ready: cast_state is in ROUTES_NOT_READY by default). Before this a pinned state with no
// picture resolved to empty images and refused the board as references_missing.
async function statesOf(kind, entity, slotsOf, base, omitted = []) {
  const out = [];
  for (const s of entity.states ?? []) out.push({ node: s.node, time_points: s.time_points ?? [], differences: s.differences ?? null, images: await stateImages(kind, s, slotsOf, base) });
  const served = reuseFor(out);
  for (const [i, st] of out.entries()) if (served[i].source === null) omitted.push({ node: st.node, kind: 'state' });
  return out.filter((_, i) => served[i].source !== null);
}
// A frame's manifest from Story Atom: who and what the frame's picture shows at its time point (t.frame_manifest, or bi.frame_manifests
// keyed by time_point). Null when Story Atom has sent none.
export function frameManifestOf(bi, time_point) {
  const own = (bi?.time_points ?? []).find(t => t.time_point === time_point)?.frame_manifest;
  if (own && typeof own === 'object') return own;
  return (bi?.frame_manifests ?? []).find(m => m?.time_point === time_point) ?? null;
}
// What a manifest shows: the cast nodes of its visible people, and the prop nodes of props_visible (each a string or { node }).
// A visible persona's performer (the person behind it, Story Atom's persona_of) counts as shown too: these lists only filter the
// board's own cast, so the performer's reference is kept exactly when Story Atom put that person on the board (a reveal frame),
// and never added otherwise. A prop Story Atom could not match to a node arrives as { name }: it has no reference, so it is
// returned in prop_names and named in a warning rather than dropped without a word.
export function visibleOf(manifest) {
  const nodeOf = v => (typeof v === 'string' ? v : v?.node) || null;
  const unique = list => [...new Set(list.map(nodeOf).filter(Boolean))];
  const visible = manifest?.visible ?? [], props = manifest?.props_visible ?? [];
  const performers = [...new Set(visible.map(v => (v && typeof v.performer === 'string' ? v.performer : null)).filter(Boolean))];
  const prop_names = [...new Set(props.map(v => (v && typeof v === 'object' && !v.node && typeof v.name === 'string' ? v.name.trim() : null)).filter(Boolean))];
  return { cast: [...new Set([...unique(visible), ...performers])], performers, props: unique(props), prop_names };
}
/**
 * The manifest as prompt staging (audit #9): one compact line naming, per visible person, where they stand on
 * screen, what they face, their posture, speech and occlusion, then the camera. Names come from the board's cast
 * (namesByNode); an unnamed node keeps its id. Empty string when the manifest carries none of it.
 */
export function manifestStaging(manifest, namesByNode = {}) {
  if (!manifest) return '';
  const people = (manifest.visible ?? []).map(v => {
    const node = (typeof v === 'string' ? v : v?.node) || null;
    if (!node) return null;
    const bits = [v?.screen_position, v?.facing ? `facing ${v.facing}` : null, v?.posture, v?.speaking ? 'speaking' : null,
      v?.occluded ? 'partly hidden' : null, v?.coverage].filter(Boolean);
    return bits.length ? `${namesByNode[node] || node}: ${bits.join(', ')}` : null;
  }).filter(Boolean);
  const cam = manifest.camera ?? {};
  const camera = [cam.shot, cam.angle, cam.pose].filter(Boolean);
  return [...people, ...(camera.length ? [`Camera: ${camera.join(', ')}`] : [])].join('; ');
}

// Board sheets for one compose are built once per call context (audit #9): an approval preparing every frame of a
// wave reuses the identical sheets instead of recomposing them per frame. Keyed by the full compose arguments, so
// a different cast, layout or time-point set never reads another frame's sheets. A failed compose is not kept.
async function composeBoardSheetsCached(ctx, args) {
  const cache = ctx._boardSheetsCache ??= new Map();
  const key = createHash('sha256').update(JSON.stringify(args)).digest('hex');
  if (!cache.has(key)) cache.set(key, composeBoardSheets(ctx, args).catch(error => { cache.delete(key); throw error; }));
  return cache.get(key);
}

export const unresolvedPropsWarning = manifests => {
  const names = [...new Set((manifests ?? []).flatMap(m => visibleOf(m).prop_names))];
  return names.length ? [{ code: 'props_unresolved', message: 'These props are in the frame manifest but match no prop node, so they have no reference and are drawn from the words only: ' + names.join(', ') + '.', props: names }] : [];
};
// The grid reads the manifests only when every time point of the board has one; a partial set is no basis for a cut, so the board keeps
// today's plan and says which time points lack a manifest.
const manifestsOf = bi => {
  const tps = bi.time_points ?? [];
  if (!tps.length) return { manifests: null, missing: [] };
  const found = tps.map(t => frameManifestOf(bi, t.time_point));
  const missing = tps.filter((_, i) => !found[i]).map(t => t.time_point);
  return { manifests: missing.length ? null : found, missing };
};
const noManifestWarning = time_points => ({ code: 'frame_manifest_missing', message: 'Story Atom sent no frame manifest for these time points, so their cast and props are read from the words: ' + time_points.join(', ') + '.', time_points });

// A person's linked base picture: their current reference or icon that is not a crop of a sheet, the base (rebase) first, then the
// exploration base. Null when they have none.
export function basePictureOf(links = []) {
  const own = (links ?? []).filter(l => ['reference', 'icon'].includes(l.role) && !l.is_stale && l.is_current !== false
    && !/^(cast_turnaround|wardrobe|cast_state|state_icon)/.test(String(l.slot ?? '')));
  own.sort((a, b) => Number(b.rebase === true) - Number(a.rebase === true) || Number(b.slot === 'exploration_base') - Number(a.slot === 'exploration_base')
    || Number(b.role === 'reference') - Number(a.role === 'reference'));
  return own[0]?.media_id ?? null;
}
// The board inputs and cut plan from Story Atom's board read (bi) and each node's current links (slotsOf(node, also) → { slot(name), links }).
// omitted names the props and sub-locations that go in with no picture (props may be left out, PLAN-007 M4), so the prepare says so.
export async function storyboardPlan(bi, slotsOf) {
  // A cast member whose sheet is neither 'skip' nor a media id is left out (sheet_missing) and named in warnings, never a refusal (agent steer).
  const sheetFilled = c => c.sheet === 'skip' || /^media_[0-9a-f]{32}$/.test(String(c.sheet ?? ''));
  // With every time point's frame manifest, the board holds only what its frames show (visible people, props_visible); see manifestsOf.
  const { manifests, missing: noManifest } = manifestsOf(bi);
  const visibleCast = manifests ? new Set(manifests.flatMap(m => visibleOf(m).cast)) : null;
  const visibleProps = manifests ? new Set(manifests.flatMap(m => visibleOf(m).props)) : null;
  assertCastSheets({ ...bi, cast: (bi.cast ?? []).filter(sheetFilled) });
  const cast = [], sidebar = [], omitted = [], sheetless = [], fromBase = [];
  for (const c of bi.cast ?? []) {
    // Skipped by the person's choice: drawn from the words in the cells, no sheet pieces.
    if (c.sheet === 'skip') { omitted.push({ node: c.node, kind: 'cast' }); continue; }
    // On the board but in no frame's visible list: no reference, named as such.
    if (visibleCast && !visibleCast.has(c.node)) { omitted.push({ node: c.node, kind: 'cast', reason: 'not_visible' }); continue; }
    if (!sheetFilled(c)) {
      // No sheet yet: the person's linked base picture (their reference, e.g. the exploration base) is their reference in each frame
      // (live run 2026-11-11: frames went out with no picture of either character while both had one linked). None: the words only.
      const base = basePictureOf((await slotsOf(c.node, c.same_as_members)).links);
      if (!base) { sheetless.push(c); omitted.push({ node: c.node, kind: 'cast', reason: 'sheet_missing' }); continue; }
      fromBase.push(c);
      cast.push({ node: c.node, name: c.name, billing: c.billing, ...(c.people > 1 ? { people: c.people } : {}), images: { front: base } });
      sidebar.push({ node: c.node, icon: base });
      continue;
    }
    const { slot } = await slotsOf(c.node, c.same_as_members);
    const crop = name => slot('cast_turnaround_' + name);
    const images = Object.fromEntries(Object.entries(CAST_CROPS).map(([k, v]) => [k, crop(v)]).filter(([, v]) => v));
    const rest = ['profile_left', 'profile_right'].map(crop).filter(Boolean);
    const states = await statesOf('cast', c, slotsOf, undefined, omitted);
    for (const o of c.outfits ?? []) {
      if (states.some(s => s.node === o.node)) continue;
      const imgs = await stateImages('cast', { node: o.node }, slotsOf, undefined);
      if (!Object.keys(imgs).length) { omitted.push({ node: o.node, kind: 'wardrobe' }); continue; }
      if (Object.keys(imgs).length) {
        states.push({
          node: o.node,
          time_points: o.time_points ?? [],
          differences: [o.name, o.appearance].filter(Boolean).join(': ') || null,
          images: imgs,
        });
      }
    }
    cast.push({ node: c.node, name: c.name, billing: c.billing, ...(c.people > 1 ? { people: c.people } : {}), images: { ...images, ...(rest.length ? { rest } : {}) }, ...(states.length ? { states } : {}) });
    const sheetId = slot('cast_turnaround') || (typeof c.sheet === 'string' && c.sheet !== 'skip' ? c.sheet : undefined);
    let sidebarEntry = { node: c.node, ...Object.fromEntries(['front', 'back', 'icon', 'eyes', 'mark'].map(k => [k, crop(k)]).filter(([, v]) => v)), ...(crop('strip') ? { strip: crop('strip') } : {}), ...(sheetId ? { sheet: sheetId } : {}) };
    const boardTpSet = new Set((bi.time_points ?? []).map(t => t.time_point));
    let dominantOutfit = null;
    let dominantCount = 0;
    for (const o of c.outfits ?? []) {
      const count = (o.time_points ?? []).filter(tp => boardTpSet.has(tp)).length;
      if (count > dominantCount) {
        dominantOutfit = o;
        dominantCount = count;
      }
    }
    if (dominantOutfit?.node) {
      const { links: oLinks, slot: oSlot } = await slotsOf(dominantOutfit.node);
      const oCur = oLinks.filter(l => !l.is_stale);
      const oCrop = suffix => oCur.find(l => l.slot && l.slot !== 'state_icon' && l.slot.endsWith('_' + suffix))?.media_id;
      const oSheet = oSlot('wardrobe') || oSlot('cast_state');
      const oIcon = oSlot('state_icon');
      const oPieces = Object.fromEntries([
        ['front', oCrop('front')],
        ['back', oCrop('back')],
        ['icon', oIcon],
        ['eyes', oCrop('eyes')],
        ['strip', oCrop('strip')],
        ['sheet', oSheet],
      ].filter(([, v]) => v));
      if (Object.keys(oPieces).length) {
        sidebarEntry = { ...sidebarEntry, state_node: dominantOutfit.node, ...oPieces };
      }
    }
    sidebar.push(sidebarEntry);
    for (const o of c.outfits ?? []) {
      if (!o?.node || o.node === dominantOutfit?.node || !(o.time_points ?? []).some(tp => boardTpSet.has(tp))) continue;
      const { links: oLinks, slot: oSlot } = await slotsOf(o.node);
      const oCur = oLinks.filter(l => !l.is_stale);
      const oCrop = suffix => oCur.find(l => l.slot && l.slot !== 'state_icon' && l.slot.endsWith('_' + suffix))?.media_id;
      const oPieces = Object.fromEntries([['front', oCrop('front')], ['back', oCrop('back')], ['icon', oSlot('state_icon')], ['eyes', oCrop('eyes')], ['strip', oCrop('strip')], ['sheet', oSlot('wardrobe') || oSlot('cast_state')]].filter(([, v]) => v));
      if (Object.keys(oPieces).length) sidebar.push({ ...sidebarEntry, state_node: o.node, ...oPieces });
    }
  }
  const warnings = [
    ...(sheetless.length
      ? [{ code: 'CAST_SHEET_MISSING', message: 'These cast members have no cast sheet and no linked picture, so they are drawn from the words only: ' + sheetless.map(c => c.name || c.node).join(', ') + '. Make their cast sheet (references wave), or link a picture with link_node_media {node, media_id, role: "reference"}.', cast: sheetless.map(c => ({ node: c.node, name: c.name ?? null })) }]
      : []),
    ...(fromBase.length
      ? [{ code: 'cast_base_picture_used', message: 'No cast sheet yet for ' + fromBase.map(c => c.name || c.node).join(', ') + ': their linked picture is their reference.', cast: fromBase.map(c => ({ node: c.node, name: c.name ?? null })) }]
      : []),
    ...(noManifest.length ? [noManifestWarning(noManifest)] : []),
    ...unresolvedPropsWarning(manifests),
  ];
  let location;
  if (bi.location) {
    const { slot } = await slotsOf(bi.location.node, bi.location.same_as_members);
    const subs = [];
    for (const s of bi.location.sublocations ?? []) {
      const icon = (await slotsOf(s.node)).slot('location_icon');
      if (icon) subs.push({ node: s.node, icon, connections: s.connections ?? 0 });
      else omitted.push({ node: s.node, kind: 'sublocation' });
    }
    // The top-down is step 3, or step 1 when the person chose to keep it (that choice is linked in the same slot, preset-links.js).
    // The draft is never taken on its own: a place with neither is refused (references_missing).
    const base = { topdown: slot('location_topdown'), icon: slot('location_icon') };
    // A place without its top-down and eye-level pictures never holds the board: it goes in without its sheet, named in omitted.
    if (!base.topdown || !base.icon) omitted.push({ node: bi.location.node, kind: 'location' });
    else {
      const states = await statesOf('location', bi.location, slotsOf, base, omitted);
      location = { node: bi.location.node, name: bi.location.name, ...base, sublocations: subs, ...(states.length ? { states } : {}) };
    }
  }
  const props = [];
  for (const pr of bi.props ?? []) {
    if (visibleProps && !visibleProps.has(pr.node)) continue;
    const { links, slot } = await slotsOf(pr.node, pr.same_as_members);
    const cell = links.find(l => !l.is_stale && l.slot === 'prop_grid_cell' && l.role === 'icon')?.media_id ?? slot('prop_base');
    const states = await statesOf('prop', pr, slotsOf, undefined, omitted);
    if (cell) props.push({ node: pr.node, name: pr.name, connections: pr.connections ?? 0, cell, ...(states.length ? { states } : {}) });
    else omitted.push({ node: pr.node, kind: 'prop' });
  }
  const time_points = [];
  // A cell's people and props are its frame manifest's visible ones, when every time point has one.
  const shown = manifests ? t => visibleOf(frameManifestOf(bi, t.time_point)) : null;
  for (const t of bi.time_points) {
    const tpSlots = await slotsOf(t.time_point);
    const grounding = tpSlots.slot('grounding_frame');
    const outline = tpSlots.slot('grounding_outline');
    const cleanSource = t.source ? subtractDialogue(t.source, t.dialogue) : '';
    const cleanAction = t.action ? (subtractDialogue(t.action, t.dialogue) || t.action) : '';
    time_points.push({ time_point: t.time_point, ...(t.location ? { location: t.location } : {}), ...(t.parent_location ? { parent_location: t.parent_location } : {}),
      ...(t.time_of_day ? { time_of_day: t.time_of_day } : {}), ...(cleanSource ? { source: cleanSource } : {}), ...(t.dialogue?.length ? { dialogue: t.dialogue } : {}),
      cast: shown ? shown(t).cast : t.cast ?? [], props: shown ? shown(t).props : t.props ?? [], ...(cleanAction ? { action: cleanAction } : {}), ...(grounding ? { grounding_media: grounding } : {}), ...(outline ? { outline_media: outline } : {}) });
  }
  const compose = {
    node: bi.node,
    layout: 'shots',
    time_points,
    cast,
    ...(location ? { location } : {}),
    props,
    ...(bi.style_ref ? { style_ref: bi.style_ref } : {}),
    ...(bi.media_style ? { media_style: bi.media_style } : {}),
    ...(bi.style_line ? { style_line: bi.style_line } : {}),
  };
  const dissect = { kind: 'storyboard', board: { node: bi.node, time_points: bi.time_points.map(boardCell),
    cast: sidebar, ...(location?.topdown ? { location_topdown: location.topdown } : {}) } };
  return { compose, dissect, omitted, warnings, base_cast: fromBase.map(c => c.node) };
}

// The approved board is the one priced: its time points are frozen on the wave item, and an item whose board has since moved in the
// graph is refused (board_changed) rather than prepared from a board the person did not approve.
// One cell of a storyboard's plan: its source, action and dialogue, the composed staging as the shot, and Story Atom's own staging line
// (staging) apart from it, which a single frame paints from.
export const boardCell = t => ({ time_point: t.time_point, verbatim: t.source ?? '', ...(t.action ? { action: t.action } : {}), ...(t.staging ? { shot: t.staging } : {}), ...(t.story_staging ? { staging: t.story_staging } : {}), ...(t.time_of_day ? { time_of_day: t.time_of_day } : {}), ...(t.sublocation_name ? { where: t.sublocation_name } : {}), dialogue: t.dialogue ?? [] });

export async function composePreStoryboardInputs(bi, auditor = null) {
  const audited = await auditBoardSlices(bi, { bi, prompter: auditor ?? null });
  const repaired = audited?.repaired_slices ?? [];
  const nextTps = (bi.time_points ?? []).map((tp, idx) => {
    const rep = repaired[idx] ?? null;
    const outfitsAtTp = (bi.cast ?? []).flatMap(c =>
      (c.outfits ?? [])
        .filter(o => Array.isArray(o.time_points) && o.time_points.includes(tp.time_point))
        .map(o => `${c.name ?? c.node} wearing ${[o.name, o.appearance].filter(Boolean).join(': ')}`)
    );
    const statesAtTp = (rep?.states ?? []).map(s => [s.who, s.state, s.condition].filter(Boolean).join(' ')).filter(Boolean);
    const movementAtTp = (rep?.movement ?? []).map(m => `${m.who}: ${m.movement}`).filter(Boolean);
    const shotParts = [
      tp.staging,
      rep?.sublocation ? `in ${rep.sublocation}` : null,
      ...outfitsAtTp,
      ...statesAtTp,
      ...movementAtTp,
      idx === 0 && audited?.entry_state ? audited.entry_state : null,
      idx === (bi.time_points.length - 1) && audited?.exit_state ? audited.exit_state : null,
    ].map(x => String(x ?? '').trim()).filter(Boolean);
    const dedupedShot = [];
    for (const part of shotParts) {
      if (!dedupedShot.some(existing => existing.toLowerCase().includes(part.toLowerCase()))) dedupedShot.push(part);
    }
    return {
      ...tp,
      ...(rep?.verbatim ? { source: rep.verbatim } : {}),
      ...(rep?.action ? { action: rep.action } : {}),
      ...(dedupedShot.length ? { staging: dedupedShot.join('; ') } : {}),
      ...(tp.staging ? { story_staging: tp.story_staging ?? tp.staging } : {}),
    };
  });
  return { ...bi, time_points: nextTps };
}

// A board with no style reference of its own takes the project's, when Story Atom holds one.
async function fillStyleRef(ctx, { project_id, workspace_id }, compose) {
  if (compose.style_ref || typeof ctx.storyAtom?.graphFields !== 'function') return;
  const gf = await ctx.storyAtom.graphFields(ctx.owner, { project_id, workspace_id, node: null }).catch(() => null);
  if (gf?.style_ref && /^media_[0-9a-f]{32}$/i.test(gf.style_ref)) {
    compose.style_ref = gf.style_ref;
    compose.media_style = gf.media_style ?? 'media_style';
  }
}

// Phase 5 (2026-11-10): prepareStoryboardItem is deleted with the 'storyboard' route — the 2x2 grid generation no
// longer exists. Every frame of a board is prepared on its own by prepareBoardFrameItem below.

// One frame's job: its render, the cast sheet, the style reference, then the location sheet last. The whole board is frozen on it, so the frame that
// completes the board can compose the director board.
// Frames 2 to 4 of a board add its painted frame 1 (set) last, for the look of the set only. A later frame whose
// predecessor was kept also carries that accepted previous frame itself (previous): the sequential loop's continuity.
// castRefs / propRefs: { name, media_id } per visible person (their front crop) and per visible prop (its cell), in the order they are sent.
// Input order: render (when staged), its depth outline (when the render has one), each cast crop, the cast overflow
// sheet (sheets.cast), style, location sheet, each prop cell, the accepted previous frame (when chained), set.
export function boardFrameJob({ time_point, render, outline = null, legend, sheets, castRefs = [], propRefs = [], style = null, set = null, previous = null, dissect, workspace_id, groups = [], board_context = null, redo_note = null, manifest_staging = null }) {
  const cells = dissect.board.time_points;
  const index = cells.findIndex(t => t.time_point === time_point);
  const cell = cells[index];
  const named = refs => refs.map(({ name, media_id }) => ({ name, image: media_id }));
  return {
    inputs: [...(render ? [{ media_id: render }] : []), ...(outline ? [{ media_id: outline }] : []), ...castRefs.map(({ media_id, tag_node }) => ({ media_id, ...(tag_node ? { node: tag_node } : {}) })), sheets.cast && { media_id: sheets.cast }, style, sheets.location && { media_id: sheets.location }, ...propRefs.map(({ media_id }) => ({ media_id })), previous && { media_id: previous }, set && { media_id: set }].filter(Boolean).map(({ media_id, node }) => ({ media_id, role: 'image_references', ...(node ? { node } : {}) })),
    graph: { ...(cell.where ? { where: cell.where } : {}), ...(cell.time_of_day ? { time_of_day: cell.time_of_day } : {}), ...(cell.action ? { action: cell.action } : {}), ...(cell.staging ? { staging: cell.staging } : {}), frame_legend: legend, cast: Boolean(sheets.cast), style: Boolean(style), location: Boolean(sheets.location), ...(outline ? { outline: true } : {}), ...(set ? { set: true } : {}), ...(previous ? { previous_frame: true } : {}), ...(groups.length ? { groups } : {}),
      ...(castRefs.length ? { cast_images: named(castRefs) } : {}), ...(propRefs.length ? { prop_images: named(propRefs) } : {}), ...(manifest_staging ? { manifest_staging } : {}),
      ...(board_context ? { board_context, current_time_point: time_point, ...(redo_note ? { redo_note } : {}) } : {}) },
    dissect: { kind: 'board_frame', time_point, cell: index + 1, board: dissect.board },
    association: { node: dissect.board.node, role: 'board', workspace_id, association_meta: { time_point } },
  };
}

// The legend lines that show: a person line stays when that person is among `people`, an object line when its label is one of `props`.
// Anything else (a character not visible in the frame, an object no visible prop names) is left out before it reaches a prompt.
export function legendShowing(legend, { people = [], props = [] } = {}) {
  if (!legend) return legend;
  const names = new Set(people.map(n => String(n ?? '').trim().toLowerCase()));
  const propNames = new Set(props.map(n => String(n ?? '').trim().toLowerCase()));
  return String(legend).split('\n').filter(line => {
    const t = line.trim();
    const person = /^\S+ = (.+?) \(person\)/.exec(t);
    if (person) return names.has(person[1].trim().toLowerCase());
    const label = /^\S+ = (.+)$/.exec(t)?.[1]?.split(' — ')[0].trim().toLowerCase();
    return Boolean(label) && propNames.has(label);
  }).join('\n');
}
// The grid's board legend (one picture for all four cells): with every time point's manifest, only the board's visible people and props.
export function boardLegendShowing(bi, compose, board_legend) {
  const tps = bi.time_points ?? [];
  if (!tps.length || !tps.every(t => frameManifestOf(bi, t.time_point))) return board_legend;
  return legendShowing(board_legend, { people: compose.cast.map(c => c.name), props: compose.props.map(p => p.name) });
}

// The people a frame paints are the people staged in its snapshot, whoever the time point's words name: the legend is what the snapshot shows.
// The groups among the people a frame's snapshot names: one tagged figure stands for each, and the frame paints all of its people.
export function frameGroups(legend, cast = []) {
  const named = new Set(String(legend).split('\n').map(l => /^\S+ = (.+?) \(person\)/.exec(l.trim())?.[1].trim().toLowerCase()).filter(Boolean));
  return cast.filter(c => c.people > 1 && named.has(String(c.name ?? '').trim().toLowerCase())).map(c => ({ name: c.name, people: c.people }));
}

export function frameCast(legend, cast = [], fallback = []) {
  const named = new Set(String(legend).split('\n').map(l => /^\S+ = (.+?) \(person\)/.exec(l.trim())?.[1].trim().toLowerCase()).filter(Boolean));
  const staged = cast.filter(c => named.has(String(c.name ?? '').trim().toLowerCase())).map(c => c.node);
  return staged.length ? staged : fallback;
}

// Frame 1 of a board is done in a wave when its item's latest job is final, painted or not (an item with no job was refused at prepare).
const FINAL_JOB = new Set(['ingested', 'provider_failed', 'cancelled', 'failed', 'expired', 'superseded']);
export const frameOneDone = (wave, item) => { const last = (wave?.jobs ?? []).filter(j => j.item_key === item).at(-1); return !last || FINAL_JOB.has(last.state); };
// The same-set picture of frames 2 to 4: the board's frame 1. Frame 1 in this wave and still being made: wait for it. Otherwise its kept
// picture, if any. Nothing here reads the story: the first cell of the board is frame 1.
export async function boardSetPicture(ctx, { project_id, workspace_id, wave_id = null, first }) {
  const wave = wave_id ? await ctx.repo.wave(ctx.owner, 'read', { project_id, wave_id }) : null;
  const item = (wave?.items ?? []).find(i => i.route === 'board_frame' && i.time_point === first);
  if (item && !frameOneDone(wave, item.key)) return { set: null, waiting: { step: 'set', node: first, slot: 'storyboard_frame', wave_id, item: item.key } };
  const { slot } = await currentSlots(ctx, project_id, first, workspace_id);
  return { set: slot('storyboard_frame') ?? null, waiting: null };
}

// What the agent does between frames of a board (D1): one sentence, served on the approve result and on the refusal of a frame too early.
export const FRAME_LOOP_NEXT = 'Frames of a board run one at a time: frame 1 runs now; when it is stored, review it (review_results), keep or redo it (submit_review), then prepare the next frame (prepare_wave_item, same wave) - it carries the kept frame. Repeat to the last frame, then approve_storyboard.';
// The provider takes at most 14 input images (Nano Banana): a frame's render, style, location sheet and set count too.
const FRAME_INPUT_CAP = 14;
async function prepareBoardFrameItem(ctx, p, request) {
  const { project_id } = p, { workspace_id, time_point } = request;
  const rawBi = await ctx.storyAtom.boardInputs(ctx.owner, { project_id, workspace_id, time_point });
  const frozenContext = validateBoardFrameContext(request, rawBi?.time_points);
  const bi = await composePreStoryboardInputs(rawBi, null /* the slice auditor runs without a model: no paid auditor is wired */);
  if (bi.node !== request.node || !(bi.time_points ?? []).some(t => t.time_point === time_point)) throw coded('board_changed', 409, { board: request.node, time_point });
  // D1: the frames of a board are made one at a time, each continuing the last KEPT frame. Frame N+1 is not prepared (no job, nothing of
  // the item's allowance used, nothing staged) until frame N is kept; the refusal says what to do between frames.
  const order = (bi.time_points ?? []).map(t => t.time_point);
  const before = order.indexOf(time_point) > 0 ? order[order.indexOf(time_point) - 1] : null;
  if (before) {
    const { decisions } = await ctx.repo.wave(ctx.owner, 'review_read', { project_id, workspace_id });
    if (!(decisions ?? []).some(d => d.item === bi.node + ':' + before && d.decision === 'keep')) {
      throw coded('previous_frame_not_kept', 409, { board: bi.node, time_point, previous: before, item: bi.node + ':' + before, next: FRAME_LOOP_NEXT });
    }
  }
  await ensureBoardScene(ctx, { project_id, workspace_id, bi });
  const { compose, dissect, warnings: planWarnings = [], base_cast = [] } = await storyboardPlan(bi, (node, also) => currentSlots(ctx, project_id, node, workspace_id, also));
  const tp = compose.time_points.find(t => t.time_point === time_point);
  if (!tp) throw coded('board_changed', 409, { board: bi.node, time_point });
  // Phase 5: the staged render is the frame's previs reference when the board has one. Without one the frame is
  // prepared from its sheets, its manifest staging text and the accepted previous frame — a missing render is a
  // missing reference, not a refusal (the frame path no longer depends on a spatial world existing).
  const { links } = await currentSlots(ctx, project_id, time_point, workspace_id);
  const legend = links.find(l => l.media_id === tp.grounding_media)?.association_meta?.legend ?? '';
  await fillStyleRef(ctx, { project_id, workspace_id }, compose);
  // Who and what the frame shows: its manifest's visible people and props when Story Atom sent one, else the legend's people (as before).
  const manifest = frameManifestOf(bi, time_point);
  const shown = manifest ? visibleOf(manifest) : null;
  const castNodes = shown ? shown.cast : frameCast(legend, compose.cast, tp.cast);
  // The style reference (several linked pictures arrive as their one stitched, banded sheet: jobs.js styleReferenceImage).
  const style = compose.style_ref
    ? await styleReferenceImage(ctx, { project_id, workspace_id }, { style_ref: compose.style_ref, media_style: compose.media_style ?? 'media_style' }).then(s => ({ media_id: s.media_id, node: s.node }))
    : null;
  const first = dissect.board.time_points[0]?.time_point;
  const { set, waiting } = first && first !== time_point ? await boardSetPicture(ctx, { project_id, workspace_id, wave_id: request.wave_id ?? null, first }) : { set: null, waiting: null };
  // Phase 5 sequential chaining: the frame before this one in the board's order, when the person KEPT it (a recorded
  // keep decision for board:previous in this workspace), rides in this frame's inputs as its continuity reference.
  // An undecided or redone predecessor chains nothing; when the predecessor is frame 1 its picture already rides as
  // the set, so it is not sent twice.
  const cells = dissect.board.time_points ?? [];
  const cellIndex = cells.findIndex(t => t.time_point === time_point);
  const prevTp = cellIndex > 0 ? cells[cellIndex - 1].time_point : null;
  let previous = null;
  if (prevTp) {
    const { decisions } = await ctx.repo.wave(ctx.owner, 'review_read', { project_id, workspace_id });
    const kept = (decisions ?? []).some(d => d.item === bi.node + ':' + prevTp && d.decision === 'keep');
    if (kept) {
      const prevMedia = (await currentSlots(ctx, project_id, prevTp, workspace_id)).slot('storyboard_frame');
      if (prevMedia && prevMedia !== set) previous = prevMedia;
    }
  }
  // One reference per visible person, billing order: her front at this time point (her state there, else her identity); else her icon;
  // else her cast_turnaround sheet. A person with none of them goes in through the stitched cast sheet.
  const billed = castNodes.map(n => compose.cast.find(c => c.node === n)).filter(Boolean)
    .sort((a, b) => (a.billing ?? 999) - (b.billing ?? 999) || String(a.node).localeCompare(String(b.node)));
  const refs = [];
  for (const c of billed) {
    const img = resolveAt(c, [time_point]).images ?? {};
    let media_id = img.front ?? img.icon ?? null;
    if (!media_id) media_id = (await currentSlots(ctx, project_id, c.node, workspace_id, (bi.cast ?? []).find(x => x.node === c.node)?.same_as_members)).slot('cast_turnaround') ?? null;
    // A person's base picture (no sheet yet) goes in under their node, so it is sent as their name-tagged copy.
    refs.push({ node: c.node, name: c.name || c.node, media_id, ...(base_cast.includes(c.node) ? { tag_node: c.node } : {}) });
  }
  // The frame takes at most FRAME_INPUT_CAP pictures: the render, its outline, the style, the location sheet, the set
  // and the chained previous frame count too; people, then props, take the rest.
  let room = FRAME_INPUT_CAP - (tp.grounding_media ? 1 : 0) - (tp.outline_media ? 1 : 0) - (style ? 1 : 0) - (compose.location ? 1 : 0) - (set ? 1 : 0) - (previous ? 1 : 0);
  const withRef = refs.filter(r => r.media_id);
  const allFit = withRef.length === refs.length && refs.length <= room;
  const castRefs = allFit ? withRef : withRef.slice(0, Math.max(0, room - 1));
  const overflowNodes = refs.map(r => r.node).filter(n => !castRefs.some(c => c.node === n));
  room -= castRefs.length + (overflowNodes.length ? 1 : 0);
  const propRefs = [], droppedProps = [];
  for (const n of shown?.props ?? []) {
    const pr = compose.props.find(x => x.node === n);
    if (!pr) continue;
    if (room > 0) { propRefs.push({ name: pr.name || pr.node, media_id: pr.cell }); room -= 1; }
    else droppedProps.push(pr.name || pr.node);
  }
  const { sheets } = await composeBoardSheetsCached(ctx, { project_id, workspace_id, ...compose, layout: 'single', time_points: [{ ...tp, cast: overflowNodes }] });
  const promptDissect = frozenContext
    ? { ...dissect, board: { ...dissect.board, time_points: frozenContext.board_context } }
    : dissect;
  // With a manifest the frame's legend shows only its visible people and props: a character it does not show is not named to the prompt.
  const frameLegend = shown
    ? legendShowing(legend, { people: billed.map(c => c.name), props: (shown.props).map(n => compose.props.find(x => x.node === n)?.name).filter(Boolean) })
    : legend;
  const job = boardFrameJob({
    time_point, render: tp.grounding_media, outline: tp.outline_media ?? null, legend: frameLegend, sheets, castRefs, propRefs, style, set, previous, dissect: promptDissect, workspace_id,
    groups: frameGroups(frameLegend, compose.cast), board_context: frozenContext?.board_context ?? null, redo_note: frozenContext?.redo_note ?? null,
    manifest_staging: manifest ? manifestStaging(manifest, Object.fromEntries((compose.cast ?? []).map(c => [c.node, c.name || c.node]))) : null,
  });
  const frameWarnings = [
    ...planWarnings.filter(w => ['CAST_SHEET_MISSING', 'cast_base_picture_used'].includes(w.code)),
    ...(manifest ? [] : [noManifestWarning([time_point])]),
    ...(droppedProps.length ? [{ code: 'references_over_limit', message: 'A frame takes at most ' + FRAME_INPUT_CAP + ' pictures; these props have no picture in this frame: ' + droppedProps.join(', ') + '.', dropped: droppedProps }] : []),
  ];
  const prepared = await prepareProviderJob(ctx, { ...request, node: bi.node, graph: job.graph, inputs: job.inputs, ...(waiting ? { waiting_for: [waiting] } : {}), dissect: job.dissect, association: job.association, ...(manifest ? { frame_manifest: manifest } : {}), provider: p.provider, idempotency_key: p.idempotency_key, prompt_field: 'params.prompt', ...steerOf(p, request) });
  return withWarnings(prepared, frameWarnings);
}

// beatWindow lives in routes.js (video-prompt.js needs it without a cycle); kept exported here.
export { beatWindow };

// The ordered inputs of a clip (Nik 2026-10-31, six slots): 1 director board, 2 location sheet, 3 cast sheet, 4 prop sheet, 5 style reference
// sheet, 6 grounding video (optional, node slot grounding_media; omitted cleanly when absent). Missing slots are skipped, never padded.
// orderedInputs carry the labels (the prompt's [ImageN] / [Video1] header); inputs are the provider's { media_id, role } list.
export function clipInputOrder({ dirBoard, sheets = {}, bi = {}, styleRef = null, styleNode = null, grounding = null }) {
  const orderedInputs = [
    ...(dirBoard ? [{ media_id: dirBoard, role: 'image_references', label: 'Director Board' }] : []),
    ...(sheets.location ? [{ media_id: sheets.location, role: 'image_references', label: `Location Reference Sheet (${bi.location?.name ?? 'location'})` }] : []),
    ...(sheets.cast ? [{ media_id: sheets.cast, role: 'image_references', label: `Cast Reference Sheet (${(bi.cast ?? []).map(c => c.name).join(', ')})` }] : []),
    ...(sheets.prop ? [{ media_id: sheets.prop, role: 'image_references', label: `Prop Reference Sheet (${(bi.props ?? []).map(pr => pr.name).join(', ')})` }] : []),
    ...(styleRef ? [{ media_id: styleRef, role: 'image_references', ...(styleNode ? { node: styleNode } : {}), label: 'Style Reference Sheet' }] : []),
    ...(grounding ? [{ media_id: grounding, role: 'video_references', label: 'Grounding Video' }] : []),
  ];
  const inputs = orderedInputs.map(({ media_id, role, node }) => ({ media_id, role, ...(node ? { node } : {}) }));
  return { orderedInputs, inputs };
}

async function prepareClipItem(ctx, p, request) {
  const bi = await ctx.storyAtom.boardInputs(ctx.owner, { project_id: p.project_id, workspace_id: request.workspace_id, time_point: request.time_point ?? request.node });
  if (request.workspace_aspect_version !== undefined) {
    if (request.workspace_aspect_version !== CLIP_ASPECT_VERSION) {
      throw coded('workspace_aspect_version_unsupported', 409, { version: request.workspace_aspect_version });
    }
    const currentAspect = clipAspectOf(bi);
    if (currentAspect !== request.workspace_aspect_ratio || request.arguments?.params?.aspect_ratio !== currentAspect) {
      throw coded('workspace_aspect_changed', 409, {
        approved: request.workspace_aspect_ratio ?? null, current: currentAspect,
      });
    }
  }
  const now = (bi.time_points ?? []).map(t => t.time_point);
  if (request.time_points?.length && JSON.stringify(request.time_points) !== JSON.stringify(now)) throw coded('board_changed', 409, { approved: request.time_points, now });
  await linkGrounding(ctx, { project_id: p.project_id, workspace_id: request.workspace_id, route: 'clip', node: bi.node, grounding: p.grounding_media });
  const { slot } = await currentSlots(ctx, p.project_id, bi.node, request.workspace_id);
  const dirBoard = slot('director_board');
  // Nik 2026-10-31: the video prompt frozen on the approved item was written from one director board; a changed board refuses it.
  const frozen = request.video_prompt?.text ? request.video_prompt : null;
  if (frozen && frozen.director_board !== dirBoard) throw coded('board_changed', 409, { reason: 'director_board_changed', approved: frozen.director_board ?? null, now: dirBoard ?? null });
  const { compose } = await storyboardPlan(bi, (node, also) => currentSlots(ctx, p.project_id, node, request.workspace_id, also));
  const sheets = await composeBoardSheetsCached(ctx, { project_id: p.project_id, workspace_id: request.workspace_id, ...compose });
  for (const [idx, media_id] of (sheets.video_inputs_after_board ?? []).entries()) {
    await linkMedia(ctx, p.project_id, { node: bi.node, media_id, role: 'board', slot: 'director_board_ref_' + (idx + 1), workspace_id: request.workspace_id ?? null }, { idempotency_key: 'clip-ref-' + bi.node + '-' + media_id });
  }
  let styleRef = bi.style_ref ?? null;
  let styleNode = bi.media_style ?? null;
  if (!styleRef && typeof ctx.storyAtom?.graphFields === 'function') {
    const gf = await ctx.storyAtom.graphFields(ctx.owner, { project_id: p.project_id, workspace_id: request.workspace_id, node: null }).catch(() => null);
    styleRef = gf?.style_ref ?? null;
    styleNode = gf?.media_style ?? 'media_style';
  }
  const { orderedInputs, inputs } = clipInputOrder({ dirBoard, sheets: sheets.sheets, bi, styleRef, styleNode, grounding: slot('grounding_media') });
  const images = orderedInputs.filter(i => i.role === 'image_references'), hasGrounding = orderedInputs.some(i => i.role === 'video_references');
  const seconds = clipSeconds(bi.time_points?.length, bi.duration_seconds ?? bi.pick?.duration_seconds);
  // Music video (ChatWrite parity, Nik D-20261028-023): the board's slice of the workspace song goes in as the audio reference, after the
  // five images and the grounding video, with the "maintain original audio from sample audio" preset. No song, no offset or no FFmpeg: the clip is made as before.
  let song = null;
  const a1 = (await ctx.repo.media(ctx.owner, 'audio_get', { project_id: p.project_id, workspace_id: request.workspace_id }).catch(() => null))?.a1;
  const window = a1?.media_id && typeof ctx.runFfmpeg === 'function' ? audioWindow({ offset: bi.workspace_offset, seconds, song_seconds: a1.duration_sec ?? null }) : null;
  if (window) {
    const slice = await cutAudio(ctx.runFfmpeg, await bytesOf(ctx, p.project_id, a1.media_id, { tagged: false }), window).catch(() => null);
    if (slice?.length) {
      const media_id = await storeDerived(ctx, p.project_id, { bytes: slice, mime_type: 'audio/mpeg', filename: 'song_slice.mp3', kind: 'morpheus.audio_segment/v1', internal: true,
        of_media_id: a1.media_id, details: { workspace_id: request.workspace_id ?? null, node: bi.node, ...window } });
      song = { media_id, ...window };
      inputs.push({ media_id, role: 'audio_references' });
    }
  }
  const refHeader = [...images.map((inp, idx) => `[Image${idx + 1}] is the ${inp.label}.`),
    ...(hasGrounding ? [`[Video1] is the Grounding Video. ${GROUNDING_VIDEO_DECOUPLE_PREPROMPT}`] : []),
    ...(song ? [`[Audio1] is the song from ${song.start_sec} s to ${+(song.start_sec + song.duration_sec).toFixed(3)} s.`] : [])].join(' ');
  // The frozen video prompt (one model call per board, execution/video-prompt.js) replaces the hand-composed beats; the [ImageN] header and the inputs stay.
  const beats = frozen ? frozen.text : (bi.time_points ?? []).map((tp, idx) => {
    const [t0, t1] = beatWindow(idx, seconds, bi.time_points?.length);
    const act = subtractDialogue(tp.action, tp.dialogue) || subtractDialogue(tp.source, tp.dialogue) || tp.action || tp.source || '';
    const lines = (tp.dialogue ?? []).map(d => {
      const spk = d.speaker ? String(d.speaker).trim() : 'Character';
      const del = deliveryOf(d);
      if (del === 'voiceover') return `${spk} voiceover narration: "${String(d.line ?? '').trim()}"`;
      if (del === 'off_screen') return `${spk} off-screen dialogue: "${String(d.line ?? '').trim()}"`;
      return `${spk} speaks aloud on camera: "${String(d.line ?? '').trim()}"`;
    }).join(' ');
    return `${t0}–${t1}s: ${act}${lines ? ' ' + lines : ''}`.trim();
  }).join(' ');
  const lipsync = lipsyncFor(bi.time_points ?? [], Boolean(song));
  // The style line is first; the fixed [ImageN] header is the part cut first when the prompt is over Seedance's limit, then the beats.
  const pieces = clipPromptPieces({
    header: refHeader,
    action: [outputFraming(bi.workspace_output ?? (request.route === 'music_video_clip' ? 'music_video' : null)), beats, song && lipsync === null ? NO_MOUTHING : ''].filter(Boolean).join(' '),
    lipsync,
    maintain_sample_audio: Boolean(song),
    grounding_video: hasGrounding,
    style_line: bi.style_line ?? '',
  });
  const { text: prompt, cut } = budgetClipPrompt({ ...pieces, max: SEEDANCE_PROMPT_MAX });
  const dialogue = (bi.time_points ?? []).map(tp => ({
    time_point: tp.time_point,
    lines: (tp.dialogue ?? []).map(d => String(d.line ?? '').trim()).filter(Boolean),
  }));
  const params = { ...(request.arguments?.params ?? {}), duration: seconds };
  const prepared = await prepareProviderJob(ctx, {
    ...request,
    node: bi.node,
    prompt,
    inputs,
    dialogue,
    ...(frozen ? { video_prompt: { preset: frozen.preset ?? null, basis: frozen.basis ?? null } } : {}),
    arguments: { params },
    association: { node: bi.node, role: 'clip', slot: 'clip', time_point: bi.node, workspace_id: request.workspace_id },
    provider: p.provider,
    idempotency_key: p.idempotency_key,
    prompt_field: 'params.prompt',
    ...steerOf(p, request),
  });
  // Every cut is reported on the job (the final prompt is also returned before any spend): clip_prompt_trimmed with the parts cut.
  if (!cut.length) return prepared;
  const warnings = [...(prepared.data.warnings ?? []), { code: 'clip_prompt_trimmed', cut, max: SEEDANCE_PROMPT_MAX }];
  return { ...prepared, data: { ...prepared.data, warnings, readiness: { ready: warnings.length === 0, codes: warnings.map(w => w.code) } } };
}

// A stored result that was never linked (its job carried no association, or its cut failed) is linked where its route says and
// cut at its known lines: code only, no provider call, no spend (loop 8: the first live cast sheet was stored but never cut).
// The node is the job's association, else its wave item's. A repeat is a no-op (keyed links).
export async function linkStoredResult(ctx, p) {
  const job = await ctx.repo.execution(ctx.owner, 'read', { project_id: p.project_id, job_id: p.job_id });
  const out = (job?.outputs || []).find(o => o.status === 'ready');
  if (job?.state !== 'ingested' || !out) throw coded('job_not_ingested', 409, { job_id: p.job_id, state: job?.state ?? null });
  let association = job.spec.association?.node ? job.spec.association : null;
  if (!association && job.wave_id && job.item_key) {
    const item = await waveItemRequest(ctx, { project_id: p.project_id, wave_id: job.wave_id, item_key: job.item_key });
    association = presetAssociation(job.spec.route, { node: item.node, parent_node: item.parent_node });
  }
  if (!association) throw coded('association_unknown', 409, { job_id: p.job_id, route: job.spec.route });
  association = { ...association, workspace_id: association.workspace_id ?? job.workspace_id ?? null };
  const m = await ctx.repo.media(ctx.owner, 'media_capability', { project_id: p.project_id, media_id: out.media_id });
  await linkMedia(ctx, p.project_id, { ...association, media_id: out.media_id }, { idempotency_key: 'stored-' + job.job_id });
  const dissected = job.spec.dissect ? await dissectAfterIngest(ctx, { ...job, spec: { ...job.spec, association } },
    { media_id: out.media_id, bytes: await ctx.repo.download(m.object_path), mime: m.mime_type }) : null;
  const pieces = dissected?.media?.length ?? 0;
  return { data: { job_id: job.job_id, media_id: out.media_id, association, dissected }, summary: `Linked the stored result to ${association.node}${pieces ? ' and cut it into ' + pieces + ' pieces' : ''}. No paid job ran.` };
}

// A cast sheet item of an approved wave (cast_cells): the seven pictures are made by code in the background (compose/cast-cells.js); this
// returns at once. One run per item: a run in progress or a sheet already linked under its key is never started again, and an approved item
// runs at most its route's max_jobs times (a failed run may be retried once, never more, without a new approval; security review). The
// run is claimed before any await, so two calls at once cannot both start it. A failure raises a flag. Known: the attempt count is kept
// in memory, so a restart of the service allows the item's attempts again (as the provider timeout count, RUN-LOG).
const CELL_RUNS = new Map(), CELL_ATTEMPTS = new Map();
async function startCastCellsItem(ctx, p, request) {
  const run_key = castCellsRunKey(p.wave_id, p.item);
  const base = { wave_id: p.wave_id, item_key: p.item, run_key, node: request.node, route: 'cast_cells' };
  if (CELL_RUNS.has(run_key)) return { data: { ...base, state: 'running' }, summary: 'The cast sheet is being made (seven pictures).' };
  if (!ctx.images) throw coded('openai_images_not_configured', 503);
  if ((CELL_ATTEMPTS.get(run_key) ?? 0) >= (routeOf('cast_cells').max_jobs ?? 1)) throw coded('WAVE_ITEM_USED', 409, { wave_id: p.wave_id, item_key: p.item });
  let release;
  CELL_RUNS.set(run_key, new Promise(r => { release = r; }));
  try {
    const links = (await ctx.repo.media(ctx.owner, 'node_links', { project_id: p.project_id, node: request.node })).links ?? [];
    const done = links.find(l => l.slot === 'cast_turnaround' && l.association_meta?.run_key === run_key);
    if (done) { CELL_RUNS.delete(run_key); release(); return { data: { ...base, state: 'done', sheet: done.media_id }, summary: 'This cast sheet is already made.' }; }
  } catch (error) { CELL_RUNS.delete(run_key); release(); throw error; }
  CELL_ATTEMPTS.set(run_key, (CELL_ATTEMPTS.get(run_key) ?? 0) + 1);
  const run = makeCastCells(ctx, { project_id: p.project_id, workspace_id: request.workspace_id ?? null, node: request.node, run_key })
    .then(r => ctx.log?.({ event: 'cast_cells_done', run_key, node: request.node, sheet: r.sheet, pieces: r.pieces.length }))
    .catch(async error => {
      ctx.log?.({ event: 'cast_cells_failed', run_key, node: request.node, code: error.message });
      await ctx.storyAtom.raiseFlag(ctx.owner, { project_id: p.project_id, kind: 'provider_failure', node: request.node,
        message: 'The cast sheet of ' + request.node + ' could not be made (' + error.message + ').' }).catch(() => {});
    })
    .finally(() => { CELL_RUNS.delete(run_key); release(); });
  return { data: { ...base, state: 'running', cells: 7 }, summary: 'Started the cast sheet: seven pictures, then the sheet and its pieces.' };
}

// The fields a preset route builds its prompt from, read from Story Atom for the item's own node. An answer Story Atom does not give
// stays unset and the route is refused (preset_field_missing), never guessed. An unreachable Story Atom stops the prepare.
const GRAPH_FIELDS = ['name', 'look', 'mark', 'appearance', 'age', 'wardrobe', 'people', 'contents', 'lighting', 'states', 'state_nodes', 'style_line', 'location_slice'];
export async function itemGraph(ctx, p, request) {
  const raw = (await ctx.storyAtom.graphFields(ctx.owner, { project_id: p.project_id, workspace_id: request.workspace_id, node: request.node })) ?? {};
  // Story Atom answers a place with `location` (its slice, which carries the name), a person with `identity`, a prop with `prop_slice`:
  // the name and the location slice are read from there when the answer has no top-level field (a location draft was refused for a
  // missing name while the slice held it).
  // A person's appearance, age, wardrobe and mark come from `identity` too (a cast sheet prepared from a wave was refused,
  // preset_field_missing, while Story Atom held all four; a numeric age is sent as text, as the route takes it).
  const answer = graphAnswerFields(raw);
  return Object.fromEntries(GRAPH_FIELDS.filter(k => answer[k] !== undefined && answer[k] !== null).map(k => [k, answer[k]]));
}
// The same required-field check prepare_wave_item makes, run before the wave is frozen: null when the item can be prepared, else
// { code, reason, details: { route, missing } }. Routes that build their own inputs (storyboard, clip, cast_cells) are not preset item routes.
export async function preflightItem(ctx, p, item) {
  if (!PRESET_ROUTES.has(item.route) || item.route === 'storyboard' || item.route === 'board_frame') return null;
  const request = { workspace_id: p.workspace_id, node: item.node };
  const graph = await itemGraph(ctx, p, request);
  try { await presetFields(ctx, { project_id: p.project_id, workspace_id: p.workspace_id, route: item.route, node: item.node, graph }, false); return null; }
  catch (error) {
    if (error.message !== 'preset_field_missing') throw error;
    return { code: 'preset_field_missing', reason: 'The graph does not give ' + error.details.missing.join(', ') + ' for ' + item.route + ' of ' + item.node + '.', details: error.details };
  }
}
export const executionTools = [
  { ...read, name: 'list_provider_tools', title: 'Read connected provider tools', openWorld: true,
    description: 'Read the connected Higgsfield MCP tool catalog (only when the person connected one; the Morpheus Wallet needs none) without executing provider tools. Tool schemas are available by exact name.',
    input: z.object({ provider, offset: z.number().int().min(0).default(0), limit: z.number().int().min(1).max(50).default(20) }).strict(),
    run: async (ctx, p) => { const all = await providerTools(ctx, p.provider); const tools = all.slice(p.offset, p.offset + p.limit).map(t => ({ name: t.name, description: t.description, schema_hash: toolContractHash(t) })); return { data: { provider: p.provider, tools, total: all.length, next_offset: p.offset + tools.length < all.length ? p.offset + tools.length : null }, summary: `Read ${tools.length} tools from ${p.provider}; none executed.` }; } },
  { ...read, name: 'get_provider_tool_schema', title: 'Read exact provider input schema', openWorld: true,
    description: 'Read the live input schema for one connected provider tool, in paged text. Use the actual schema, not guessed arguments.',
    input: z.object({ provider, tool: z.string().min(1).max(128), offset: z.number().int().min(0).default(0), length: z.number().int().min(1).max(12000).default(12000) }).strict(),
    run: async (ctx, p) => { const t = (await providerTools(ctx, p.provider)).find(t => t.name === p.tool); if (!t) throw Object.assign(Error('provider_tool_not_found'), { status: 404 });
      const json = JSON.stringify(t.inputSchema); return { data: { path: p.provider + '/' + t.name + '.schema.json', mime_type: 'application/json', provider: p.provider, tool: t.name,
        schema_hash: toolContractHash(t), offset: p.offset, content: json.slice(p.offset, p.offset + p.length), total_characters: json.length,
        next_offset: p.offset + p.length < json.length ? p.offset + p.length : null }, render: 'document', summary: 'Read the live provider schema; no generation submitted.' }; } },
  { ...write, name: 'prepare_provider_job', title: 'Prepare a provider execution request', openWorld: true,
    description: 'Freeze one schema-validated media request on a route of the route table (' + Object.keys(ROUTES).length + ' routes) for a free-form edit. ' + PROVIDER_OPTIONAL +
      'tool is optional too (the tool of the route: generate_image or generate_video). ' +
      'Wave items use prepare_wave_item, which takes the route, inputs and fields from the started wave and the graph; a wave item given here is still checked against the wave. ' +
      'cast_turnaround, prop_base, prop_grid, location_draft, location_icon, location_final, sublocation and storyboard build their prompt in code from graph (name, appearance, age, wardrobe, mark, look, states, contents, lighting, style_line; ' +
      'a cast turnaround takes inputs step style (image 2, required) and step photo (image 3, optional); location_draft takes an optional step exploration (image 1, the person\'s picked picture of the place); the service adds the template as image 1 of a cast turnaround; ' +
      'STYLE LINE and CONTENTS are read from Story Atom when unset; a location_slice given becomes CONTENTS with people stripped). A prompt or prompt_override sent with them replaces the route template (warning preset_prompt_replaced); prompt_append adds text to the final prompt; redo_note adds a "Redo note:" line. Other routes take the prompt (or prompt_override), written at prompt_field ' +
      '(params.prompt on Higgsfield); video takes the configured resolution (720p by default) when none is given; a given resolution is used as is (no price blocking). inputs carry Morpheus media; a tag-role input (reference, icon, state, sheet, style_ref) must name its node, and the name-tagged copy is what is sent. ' +
      'association is where the result is linked. With wave_id and item_key a job of a started wave is admitted at once; otherwise it is prepared only and runs once started under a wave (story_atom_approval approve). ' +
      'output_key names the output: a newer request for the same output cancels an older one still queued. dissect says how the stored result is cut at known lines ' +
      '(turnaround by default for cast sheets; required for prop_grid and storyboard, whose director board is composed from it). ' +
      'grounding_media (optional) links grounding pictures or a video to the node first (location_draft: top_down, left, right; storyboard: cells; clip: video), then the route reads them; keys that do not fit the route are refused. ' + GROUNDING_SENTENCE + ' Submits nothing itself.',
    input: z.object({ ...project, workspace_id: workspaceId.optional(), route: z.enum(Object.keys(ROUTES)), provider: jobProvider, tool: z.string().min(1).max(128).optional(),
      prompt: z.string().min(1).max(32000).optional(), prompt_override: z.string().min(1).max(32000).optional(), prompt_append: z.string().min(1).max(4000).optional(), redo_note: z.string().max(500).optional(),
      graph: graphFields.optional(), node: nodeId.optional(), parent_node: nodeId.optional(), prompt_field: z.string().regex(/^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*){0,3}$/).default('params.prompt'),
      arguments: z.record(z.string(), z.unknown()).default({}), allow_above_480p: z.boolean().default(false), inputs: z.array(input).max(16).default([]),
      association: association.optional(), output_key: z.string().regex(/^[a-z0-9_]+(:[a-z0-9_]+){0,5}$/).max(400).optional(),
      dialogue: dialogue.optional(), tag_details: z.string().max(4000).optional(), dissect: dissect.optional(), grounding_media: groundingMedia,
      wave_id: waveId.optional(), item_key: z.string().regex(/^[a-z0-9_]+(:[a-z0-9_]+){0,4}$/).optional(),
      idempotency_key: z.string().min(8).max(100) }).strict().refine(v => Boolean(v.wave_id) === Boolean(v.item_key), 'wave_id and item_key go together'),
    // A route not ready yet is refused at this door, after the storyboard gate (prepareProviderJob checks the gate first too).
    run: async (ctx, p) => {
      refuseSafetyMark(ctx, p.association?.association_meta);
      const { grounding_media: grounding, ...job } = p;
      assertGroundingFits(p.route, grounding);
      await assertStoryboardApproved(ctx, p); assertRouteReady(ctx, p.route);
      const boardTimePoints = grounding?.cells ? await boardTimePointsOf(ctx, { project_id: p.project_id, workspace_id: p.workspace_id, node: p.node, dissect: p.dissect }) : [];
      await linkGrounding(ctx, { project_id: p.project_id, workspace_id: p.workspace_id, route: p.route, node: p.node, grounding, boardTimePoints });
      return prepareProviderJob(ctx, job);
    } },
  { ...write, name: 'prepare_wave_item', title: 'Prepare one item of a started wave', openWorld: true,
    description: 'Freeze the provider request of one item of a started wave (use this for every wave item). Name only the wave, the item key and an idempotency key: ' + PROVIDER_OPTIONAL +
      'the route, node, parent, tool and params come from the item the wave stored; inputs (the cast template, the STYLE REFERENCE, a parent sheet, chained images) and prompt fields come from the graph. ' +
      'Refused when the wave is unknown (WAVE_UNKNOWN), not started (WAVE_NOT_APPROVED) or has no such item (WAVE_ITEM_UNKNOWN). A started wave admits the job at once. ' +
      'grounding_media (optional) links grounding pictures or a video to the item\'s node first (location_draft: top_down, left, right; storyboard: cells; clip: video); keys that do not fit the item\'s route are refused. ' + GROUNDING_SENTENCE + ' Submits nothing itself.',
    input: z.object({ ...project, wave_id: waveId, item: itemKey, provider: jobProvider, grounding_media: groundingMedia, idempotency_key: z.string().min(8).max(100),
      model: z.string().regex(/^[a-z0-9_]{1,64}$/).optional().describe('Optional: the item\'s fallback model (the wave lists it as fallback) after the route model failed at the provider. Runs on a connected Higgsfield account.'),
      prompt_override: z.string().min(1).max(32000).optional(), prompt_append: z.string().min(1).max(4000).optional() }).strict(), run: prepareWaveItem },
  { ...read, name: 'read_provider_job', title: 'Read an execution receipt', widget: true,
    description: 'Read the durable job state. response_received does not mean media is ready. A job made on a native route (no connected provider) also shows native and usage: its owner, route, model and the amount the provider reported when it sent one.',
    input: z.object(job).strict(), run: readProviderJob },
  { ...write, name: 'execute_provider_job', title: 'Submit an admitted provider job once', openWorld: true,
    description: 'Submit one unexpired frozen request of a started wave (the queue runner does this on its own). Refused while Story Atom is unreachable: nothing new starts then. ' +
      'Never resubmits a claimed job; timeout/crash outcomes require reconciliation.',
    input: z.object({ ...job, ...version }).strict(), run: executeProviderJob },
  { ...write, name: 'collect_provider_job', title: 'Collect and store a provider result', openWorld: true,
    description: 'For a job in response_received: read the provider\'s job status (no spend), download and verify each result, store it and link it with the job\'s association; ' +
      'links are handed to Story Atom or held while it is unreachable. A clip\'s dialogue is checked with Whisper and gets at most one automatic extension. ' +
      'Returns running with poll_after_seconds while the provider works.',
    input: z.object({ ...job, wait_seconds: z.number().int().min(0).max(10).default(5), link: z.boolean().default(true) }).strict(), run: collectProviderJob },
  { ...write, name: 'retry_failed_image_job', title: 'Prepare a manual retry for a failed image',
    description: 'Prepare one new job from the exact frozen specification of a confirmed provider_failed image job. This does not submit it; it runs once started under a wave (story_atom_approval approve). Ambiguous, running, or already successful jobs cannot be retried.',
    input: z.object(job).strict(), run: manualRetryImageJob },
  { ...write, name: 'link_stored_result', title: 'Link and cut a stored result',
    description: 'For an ingested job whose result was stored but never linked or cut: link it where its route says (its wave item\'s node) and cut a sheet or grid at its known lines. Code only; no provider call, no spend.',
    input: z.object({ ...job, idempotency_key: z.string().min(8).max(100) }).strict(), run: linkStoredResult },
  { ...write, name: 'cancel_provider_job', destructive: true, title: 'Cancel an unsubmitted request',
    description: 'Cancel only a prepared or admitted request. Cannot cancel a provider job already submitted.',
    input: z.object({ ...job, ...version }).strict(), run: cancelProviderJob },
  { ...write, name: 'recover_provider_job', title: 'Recover an expired execution lease',
    description: 'Mark an abandoned dispatch as needing reconciliation after its lease expires. Never reruns it or assumes the provider failed.',
    input: z.object(job).strict(), run: recoverProviderJob },
  { ...read, name: 'get_execution_updates', title: 'Read committed execution updates', widget: true,
    description: 'Owner-scoped replayable job events for widget hydration. Poll with the last applied next_seq; follow has_more.',
    input: z.object({ ...project, after_seq: z.number().int().min(0).max(Number.MAX_SAFE_INTEGER).default(0), limit: z.number().int().min(1).max(100).default(50) }).strict(), run: executionUpdates },
];
