import { createHash } from 'node:crypto';
import { PROCESS_VERSIONS } from './process-versions.js';
export { PROCESS_VERSIONS };
import { EXTEND_TAIL_SECONDS, notReadyOf, notReadyEntry, clipSeconds, routeOf, tablePrice, PRICE_TABLE } from './routes.js';
import { reuseFor } from '../compose/reference-sheets.js';
import { currentSlots } from './links.js';
import { worldsOn } from './spatial-client.js';
import { boardVideoPrompt } from './video-prompt.js';

// Generation waves of ONE workspace (docs/samo 01 §3: required_media = request_wave_approval / read_wave
// scoped by workspace). Story Atom says what the workspace needs and lacks (required_media) or what went stale (stale_set);
// Morpheus prices each slot from its route table and freezes the list for the APPROVE widget. No ceiling, no ledger:
// the estimate is the only cost shown (01 rules 5, 12).
//   references   identities, states, locations, props, style transfer
//   storyboards  one 16:9 generation per board (2×2 cells)
//   output       clips (with their one dialogue extension), comic pages, voiceover
//   rebuild      every stale media item of the workspace, by the route that made it
export const WAVES = Object.freeze({
  references: { title: 'References' }, storyboards: { title: 'Storyboards' },
  output: { title: 'Output media' }, rebuild: { title: 'Rebuild stale media' },
});
export const UNIT = 'Higgsfield credits';
// The unit names the engine that makes the media. Images run on the native Replicate route unless the person names a connected provider
// (native.js selectRoute, known only at prepare), so an image is priced in plain credits, the wording the web Studio uses; only a wave whose
// every item is non-image (clips, voiceover) runs on Higgsfield and says so.
export const NATIVE_UNIT = 'credits';
export const unitOf = items => ((items ?? []).some(i => i.tool === 'generate_image') ? NATIVE_UNIT : UNIT);
export const refused = (reason, missing = []) => Object.assign(Error('PLAN_REFUSED'), { status: 409, category: 'invalid_input', details: { reason, missing } });
// A refusal whose message is its own code (style_not_confirmed, storyboard_not_approved, ...), with the reason in details.
export const coded = (code, status = 409, details = {}) => Object.assign(Error(code), { status, category: 'invalid_input', details: { reason: code, ...details } });
// Build order of a rebuild (03 §10 / 12 EDITOR PATH B): references → storyboards → video / comic → audio. The project cover
// belongs to Story Atom (Rule-Clear-Authority detail 10); stage 2 stays unused so stored stage numbers keep their meaning.
// A later stage of a rebuild wave starts only when every earlier item has run (mwcp_execution claim, REBUILD_WAITING).
export const STAGE = Object.freeze({ references: 1, storyboards: 3, output: 4, audio: 5 });
export const stageOf = name => {
  const route = routeOf(name);
  if (!route) return null;
  if (name === 'voiceover') return STAGE.audio;
  // A frame redo rebuilds with its storyboard; a clip's extension with its clip.
  return STAGE[route.wave] ?? (name.startsWith('frame_') ? STAGE.storyboards : name === 'clip_extend' ? STAGE.output : null);
};
// The order a wave's items are made in: by stage, and inside a stage an edit of another node's picture (a wardrobe state reference,
// an age variant, a confirmed state: items naming a parent or of_node) after the identity pictures it edits, so the wearer's sheet is
// prepared first and its outfits follow it (Nik 2026-11-06). Stable: equal items keep Story Atom's order.
export const buildOrder = items => {
  const depRank = a => (a.route === 'cast_state' && (a.wardrobe_node || items.some(x => x.route === 'wardrobe' && (x.node === a.parent || x.parent === a.of_node))) ? 2 : Number(Boolean(a.parent || a.of_node)));
  return [...items].sort((a, b) => (a.stage ?? 9) - (b.stage ?? 9) || depRank(a) - depRank(b));
};
const round2 = n => Math.round(n * 100) / 100;
const KEY_PART = /^[a-z0-9_]+$/;

// One priced item for one slot of one node. A clip is priced at 8 s per time point (at most 30 s); its one automatic
// dialogue extension is added only when clip_extend is ready/enabled.
// An item names its route when Story Atom gives one (identity_variant on a cast_turnaround slot: an edit of its parent).
export const routeName = entry => entry.route || entry.slot;
export function priceSlot(workspace_id, entry, { extendEnabled = false } = {}) {
  const name = routeName(entry);
  const route = routeOf(name);
  if (!route) return null;
  const time_point = entry.time_point ?? null;
  const params = { model: route.model, ...route.args };
  const fallback_params = route.fallback ? { model: route.fallback, ...route.fallback_args } : null;
  const seconds = route.per_second ? clipSeconds(entry.time_points?.length, entry.duration_seconds ?? entry.pick?.duration_seconds) : null;
  // A code route made of several pictures (cast_cells) is priced per picture.
  const main = tablePrice(params, seconds) == null ? null : round2(tablePrice(params, seconds) * (route.cells ?? 1));
  if (main == null) throw refused('No route-table price for ' + route.model, [entry.slot]);
  // A storyboard is one generation per board, shown to the person as its frames: count × price per frame (round 2). Its time
  // points are frozen on the item, so the prepare builds exactly the board that was approved.
  const frames = route.wave === 'storyboards' ? (entry.time_points?.length ?? null) : null;
  const extend = name === 'clip' && extendEnabled ? tablePrice({ model: routeOf('clip_extend').model, ...routeOf('clip_extend').args }, EXTEND_TAIL_SECONDS) : 0;
  const key = [entry.node, entry.slot, time_point].filter(Boolean).join(':');
  return {
    key, node: entry.node, slot: entry.slot, kind: entry.kind ?? null, ...(time_point ? { time_point } : {}), route: name, stage: stageOf(name),
    ...(entry.parent ? { parent: entry.parent } : {}), ...(entry.wardrobe_node ? { wardrobe_node: entry.wardrobe_node } : {}),
    label: entry.node + ' · ' + name.replace(/_/g, ' ') + (time_point ? ' · ' + time_point : '') + (seconds ? ' (' + seconds + ' s)' : ''),
    tool: route.tool, model: route.model, fallback: route.fallback || null, params, fallback_params,
    credits: round2(main + extend), fallback_credits: fallback_params ? tablePrice(fallback_params, seconds) : null,
    ...(seconds ? { seconds } : {}), ...(extend ? { extension_credits: extend } : {}),
    ...(frames ? { frames, credits_per_frame: round2(main / frames), time_points: [...entry.time_points] } : {}),
    max_jobs: route.max_jobs, output_key: [workspace_id, key.replace(/:/g, '_')].join(':'),
    ...(entry.media_id ? { stale_media_id: entry.media_id, reason: entry.reason ?? null } : {}),
  };
}

// A board staged in a world has no grid: one item per time point, each priced and kept or redone on its own.
export const boardFrameEntries = entry => (Array.isArray(entry.time_points) && entry.time_points.length
  ? entry.time_points.map(time_point => ({ ...entry, route: 'board_frame', slot: 'board_frame', time_point, time_points: [time_point] }))
  : [entry]);

// The kinds a make-references scope can name (Story Atom's required_media kind): all · by kind · chosen (see selected).
export const KINDS = Object.freeze(['cast', 'location', 'prop', 'identity', 'state']);

// kinds (optional): only items of these kinds, e.g. ['cast', 'prop']. Empty or absent = every kind.
// THE ONE STORYBOARD GATE (EJ 2026-10-26): a cast member in a board either has its full sheet or an explicit skip (Story Atom's sheet
// field, board_inputs cast[].sheet). Any other is refused, CAST_SHEET_MISSING, naming who and how to fix it. Nothing else holds a board.
export function assertCastSheets(bi) {
  const filled = v => v === 'skip' || /^media_[0-9a-f]{32}$/.test(String(v ?? ''));
  const missing = (bi?.cast ?? []).filter(c => !filled(c.sheet)).map(c => ({ node: c.node, name: c.name ?? null }));
  if (missing.length) throw coded('CAST_SHEET_MISSING', 409, { cast: missing, board: bi.node ?? null });
}

export function inspectBoardManifest(bi) {
  if (!bi || typeof bi !== 'object') return {};
  const tps = Array.isArray(bi.time_points) ? bi.time_points : [];
  const isTrailerOrPicked = bi.workspace_output === 'trailer' && !bi.pick;
  if (
    isTrailerOrPicked &&
    tps.length > 0 &&
    tps.length < 4 &&
    (bi.scene_time_points_count ?? 0) >= 4 &&
    bi.pick?.allow_underfilled !== true &&
    bi.allow_underfilled !== true
  ) {
    throw coded('BOARD_UNDERFILLED', 409, {
      board: bi.node ?? null,
      cells_filled: tps.length,
      expected_cells: 4,
      time_points: tps.map(t => t.time_point),
    });
  }
  const broken_beat = [];
  if (Array.isArray(bi.skipped) && bi.skipped.length > 0) {
    broken_beat.push(`Skipped in-scene time points inside board ${bi.node ?? ''}: ${bi.skipped.map(s => s.time_point).join(', ')}`);
  }
  for (const t of tps) {
    for (const d of t.dialogue ?? []) {
      if (d?.merged_into) {
        broken_beat.push(`Split quote at ${t.time_point} continues across board boundary into ${d.merged_into}`);
      }
    }
  }
  const unexplained_jump = [];
  if (Array.isArray(bi.non_adjacent_cells) && bi.non_adjacent_cells.length > 0) {
    for (const gap of bi.non_adjacent_cells) {
      unexplained_jump.push(`Non-adjacent cells inside board ${bi.node ?? ''}: ${gap.from} -> ${gap.to} (${gap.gap} time points skipped)`);
    }
  }
  if (bi.cut_from && !bi.pick?.reason) {
    unexplained_jump.push(`Jump from ${bi.cut_from.time_point} into board ${bi.node ?? ''} has no arrangement reason`);
  }
  const out = {};
  if (tps.length > 0 && (bi.workspace_output || bi.pick)) {
    out.arrangement_preview = {
      board: bi.node ?? null,
      role: bi.pick?.role ?? null,
      reason: bi.pick?.reason ?? null,
      cells_filled: `${tps.length}/4`,
      cells: tps.map((t, i) => ({
        cell: i + 1,
        time_point: t.time_point,
        preview: String(t.action || t.source || '').slice(0, 120),
      })),
    };
  }
  if (broken_beat.length > 0 || unexplained_jump.length > 0) {
    out.board_warnings = {
      ...(broken_beat.length > 0 ? { broken_beat_warning: broken_beat } : {}),
      ...(unexplained_jump.length > 0 ? { unexplained_jump_warning: unexplained_jump } : {}),
    };
  }
  return out;
}

// A world's perspective is 16:9.
const worldIcon = item => ({ ...item, params: { ...item.params, aspect_ratio: '16:9' }, ...(item.fallback_params ? { fallback_params: { ...item.fallback_params, aspect_ratio: '16:9' } } : {}) });

const ROUTE_OF_SLOT = Object.freeze({ cast_turnaround: 'cast_turnaround', location_icon: 'location_icon', location_topdown: 'location_final', storyboard_frame: 'board_frame' });

// What older processes made on this workspace's nodes, as stale_set rows. A slot with one current version on any workspace is done.
async function olderWork(ctx, project_id, workspace_id, stale) {
  if (!ctx.storyAtom.workspaceNodes) return [];
  const { nodes = [], time_points = [] } = await ctx.storyAtom.workspaceNodes(ctx.owner, project_id, workspace_id);
  const seen = new Set(stale.map(s => s.node + '|' + s.media_id)), out = [], boardLinks = new Map();
  // Frames made since carry the stamp. An earlier frame's is on the picture it came from, linked on its board.
  const stampOf = async l => {
    const { made_with, board_node, grid_media_id } = l.association_meta ?? {};
    if (made_with !== undefined || l.slot !== 'storyboard_frame' || !board_node || !grid_media_id) return made_with ?? 0;
    if (!boardLinks.has(board_node)) boardLinks.set(board_node, (await ctx.repo.media(ctx.owner, 'node_links', { project_id, node: board_node })).links ?? []);
    return boardLinks.get(board_node).find(b => b.media_id === grid_media_id)?.association_meta?.made_with ?? 0;
  };
  for (const node of [...new Set([...nodes, ...time_points])]) {
    const links = ((await ctx.repo.media(ctx.owner, 'node_links', { project_id, node })).links ?? []).filter(l => ROUTE_OF_SLOT[l.slot] && !l.is_stale && l.is_current !== false);
    for (const slot of new Set(links.map(l => l.slot))) {
      const version = PROCESS_VERSIONS[ROUTE_OF_SLOT[slot]], ofSlot = links.filter(l => l.slot === slot);
      if ((await Promise.all(ofSlot.map(stampOf))).some(made => made >= version)) continue;
      const here = ofSlot.find(l => l.workspace_id === workspace_id) ?? ofSlot[0];
      if (!seen.has(node + '|' + here.media_id)) out.push({ node, media_id: here.media_id, reason: 'Made by an older process: this rebuilds it with the current one.' });
    }
  }
  return out;
}

export async function waveItems(ctx, project_id, workspace_id, wave, { kinds = [], include = [], exclude = [] } = {}) {
  if (!WAVES[wave]) throw refused('Waves are references, storyboards, output and rebuild');
  const bad = kinds.filter(k => !KINDS.includes(k));
  if (bad.length) throw refused('Kinds are ' + KINDS.join(', '), bad);
  const notReady = notReadyOf(ctx);
  const extendEnabled = !notReady.has('clip_extend');
  const items = [], unrouted = [];
  let stale = [];
  if (wave === 'rebuild') {
    stale = await ctx.storyAtom.staleSet(ctx.owner, project_id, workspace_id);
    if (stale.length) await ctx.repo.media(ctx.owner, 'mark_stale', { project_id, idempotency_key: 'stale-' + createHash('sha256').update(JSON.stringify([workspace_id, stale])).digest('hex').slice(0, 40), items: stale });
    for (const s of [...stale, ...await olderWork(ctx, project_id, workspace_id, stale)]) {
      const link = await ctx.repo.media(ctx.owner, 'link_of', { project_id, node: s.node, media_id: s.media_id });
      // A stale storyboard frame has no route of its own: it is rebuilt by its board's storyboard (one item per board).
      if (link?.role === 'frame' && link.slot === 'storyboard_frame') {
        const bi = await ctx.storyAtom.boardInputs(ctx.owner, { project_id, workspace_id, time_point: link.association_meta?.board_node ?? link.time_point ?? s.node });
        const board = bi?.node, time_points = (bi?.time_points ?? []).map(t => t.time_point).filter(Boolean);
        const whole = { node: board, slot: 'storyboard', kind: 'board', time_point: board, time_points, media_id: s.media_id, reason: s.reason };
        const own = link.time_point ?? link.association_meta?.time_point;
        const entry = worldsOn(ctx, project_id) && time_points.includes(own) ? { ...whole, route: 'board_frame', slot: 'board_frame', time_point: own, time_points: [own] } : whole;
        const item = board && time_points.length ? priceSlot(workspace_id, entry, { extendEnabled }) : null;
        if (item && notReady.has(item.route)) unrouted.push({ node: s.node, media_id: s.media_id, ...notReadyEntry(item.route) });
        else item ? items.push(item) : unrouted.push({ node: s.node, media_id: s.media_id, reason: 'no_route' });
        continue;
      }
      // A location's top-down is stored under location_topdown and made by location_final.
      if (link?.slot === 'location_draft' && worldsOn(ctx, project_id)) continue;
      // A stale crop of a cast, wardrobe, or cast_state sheet (an edit stales every crop) is remade by its whole sheet, one item per node (Nik 2026-11-05).
      const rawSlot = String(link?.slot ?? '');
      const sheetRoute = /^cast_turnaround_/.test(rawSlot)
        ? 'cast_turnaround'
        : /^wardrobe_/.test(rawSlot) || (rawSlot === 'state_icon' && /^wardrobe_/.test(String(s.node ?? '')))
          ? 'wardrobe'
          : /^cast_state_/.test(rawSlot) || rawSlot === 'state_icon'
            ? 'cast_state'
            : null;
      if (sheetRoute && items.some(i => i.node === s.node && i.route === sheetRoute)) continue;
      const slot = link?.slot === 'location_topdown' ? 'location_final' : sheetRoute ?? link?.slot;
      const priced = slot ? priceSlot(workspace_id, { node: s.node, slot, time_point: link.time_point, kind: s.kind ?? null, media_id: s.media_id, reason: s.reason }, { extendEnabled }) : null;
      const item = priced?.route === 'location_icon' && worldsOn(ctx, project_id) ? worldIcon(priced) : priced;
      if (item && notReady.has(item.route)) unrouted.push({ node: s.node, media_id: s.media_id, ...notReadyEntry(item.route) });
      else item ? items.push(item) : unrouted.push({ node: s.node, media_id: s.media_id, reason: 'no_route' });
    }
  } else {
    for (const r of await ctx.storyAtom.requiredMedia(ctx.owner, project_id, workspace_id)) {
      // A person's base sheet was made cell by cell on OpenAI (cast_cells, EJ 2026-10-26). Nik 2026-10-29: every image but exploration
      // is Nano Banana 2.1, so the base sheet is the cast_turnaround route again (one edit of the cast guide); an age variant keeps its own route.
      const route = routeOf(routeName(r));
      if (!route || !KEY_PART.test(String(r.node || ''))) { unrouted.push({ node: r.node, slot: r.slot, reason: 'no_route' }); continue; }
      // A route not ready yet (routes.js ROUTES_NOT_READY) is reported, never priced into a wave.
      if (route.wave === wave && notReady.has(routeName(r))) { unrouted.push({ node: r.node, slot: r.slot, ...notReadyEntry(routeName(r)) }); continue; }
      // A place with a world has no draft: its 3D render stands in for it. Its perspective is 16:9.
      if (route.wave === wave && routeName(r) === 'location_draft' && worldsOn(ctx, project_id)) continue;
      if (route.wave === wave && routeName(r) === 'location_icon' && worldsOn(ctx, project_id)) {
        items.push(worldIcon(priceSlot(workspace_id, r, { extendEnabled })));
        continue;
      }
      if (route.wave === wave && routeName(r) === 'storyboard' && worldsOn(ctx, project_id)) { for (const e of boardFrameEntries(r)) items.push(priceSlot(workspace_id, e, { extendEnabled })); continue; }
      if (route.wave === wave) items.push({ ...priceSlot(workspace_id, r, { extendEnabled }), ...(r.of_node ? { of_node: r.of_node, differences: r.differences ?? null, has_media: r.has_media === true } : {}) });
    }
  }
  // fC: a state served by a twin's media is not an item (no job, no price).
  const reuse = reuseStates(items);
  // Kind scope: an item with no kind (a stale item Story Atom did not kind) is outside any kind scope.
  // Story Atom's requiredMedia tags reference items with kind: 'reference'; resolve the canonical kind from route/slot when needed.
  const kindOfItem = i => {
    if (!i.kind) return null;
    if (KINDS.includes(i.kind)) return i.kind;
    if (i.kind === 'reference') {
      const r = String(i.route || i.slot || '');
      if (r === 'cast_turnaround' || r === 'identity_variant') return 'cast';
      if (r.startsWith('location_') && r !== 'location_state') return 'location';
      if (r.startsWith('prop_')) return 'prop';
      if (r === 'cast_state' || r === 'location_state' || r === 'wardrobe') return 'state';
    }
    return i.kind;
  };
  const scoped = kinds.length ? reuse.items.filter(i => kinds.includes(kindOfItem(i))) : reuse.items;
  // One item per output: the same node and slot asked twice is priced once.
  // The caller's include / exclude is applied here, before the video prompts: a clip the person did not select costs no model call.
  const unique = selected([...new Map(scoped.map(i => [i.key, i])).values()], { include, exclude });
  // A rebuild also returns the stale_set it was made from (the REBASE press's decision key is bound to it).
  // A storyboards wave is held at the gate before any card: every board's cast has its sheet or a skip, and trailer boards are 4/4 cells.
  if (wave === 'storyboards') {
    for (let i = 0; i < unique.length; i++) {
      const bi = await ctx.storyAtom.boardInputs(ctx.owner, { project_id, workspace_id, time_point: unique[i].time_point ?? unique[i].node });
      assertCastSheets(bi);
      unique[i] = { ...unique[i], ...inspectBoardManifest(bi) };
    }
  }
  return { items: await withVideoPrompts(ctx, project_id, workspace_id, buildOrder(unique)), unrouted, reused: reuse.reused, ...(wave === 'rebuild' ? { stale } : {}) };
}

// The clip's video prompt (Nik 2026-10-31), written once per director board when the wave is frozen and carried on the clip item
// (item.video_prompt), so the person sees it before approving and prepare uses exactly it. The same basis (preset version, board picture,
// time points) in an earlier wave of the workspace is reused, newest first: a retry freezes identical items and makes no second call.
// A failed call never blocks the wave: it is logged with its error and the item keeps the old composition (no video_prompt).
async function withVideoPrompts(ctx, project_id, workspace_id, items) {
  if (!items.some(i => i.route === 'clip')) return items;
  if (!ctx.videoPrompter) { ctx.log?.({ event: 'video_prompt_skipped', reason: 'no_prompter' }); return items; }
  let earlier = [];
  try { earlier = (await ctx.repo.wave(ctx.owner, 'list', { project_id, workspace_id }))?.waves ?? []; }
  catch (error) { ctx.log?.({ event: 'video_prompt_failed', stage: 'list_waves', error: error.message }); }
  const reuse = basis => earlier.flatMap(w => w.items ?? []).find(i => i.video_prompt?.basis === basis)?.video_prompt ?? null;
  const out = [];
  for (const item of items) {
    if (item.route !== 'clip') { out.push(item); continue; }
    let bi = null;
    try {
      bi = await ctx.storyAtom.boardInputs(ctx.owner, { project_id, workspace_id, time_point: item.time_point ?? item.node });
    } catch (error) {
      ctx.log?.({ event: 'video_prompt_failed', node: item.node, error: error.message, ...(error.details ? { details: error.details } : {}) });
      out.push(item);
      continue;
    }
    const manifestInfo = inspectBoardManifest(bi);
    try {
      const { slot } = await currentSlots(ctx, project_id, bi.node, workspace_id);
      const video_prompt = await boardVideoPrompt(ctx, { project_id, workspace_id, bi, seconds: item.seconds ?? clipSeconds(bi.time_points?.length, bi.duration_seconds ?? bi.pick?.duration_seconds), director_board: slot('director_board'), reuse });
      out.push({ ...item, ...manifestInfo, ...(video_prompt ? { video_prompt } : {}) });
    } catch (error) {
      ctx.log?.({ event: 'video_prompt_failed', node: item.node, error: error.message, ...(error.details ? { details: error.details } : {}) });
      out.push({ ...item, ...manifestInfo });
    }
  }
  return out;
}

// MEDIA_LOCKED §2 (row 2.0): make-references only after the story and the style are confirmed. The style reference is the
// one Story Atom holds for the project (graph_fields.style_ref), and the story is confirmed when graph_fields.story_confirmed
// is true. Without either no references wave is estimated, requested or redone.
// A Story Atom that is down stops the call as it does everywhere; one that cannot answer the question refuses the wave.
export async function assertStyleConfirmed(ctx, project_id, workspace_id) {
  let answer;
  try { answer = await ctx.storyAtom.graphFields(ctx.owner, { project_id, workspace_id, node: null }); }
  catch (error) {
    if (error.message === 'story_atom_unavailable' || error.message === 'story_atom_not_configured') throw error;
    throw coded('style_not_confirmed', 409, { workspace_id, reason: 'style_unreadable' });
  }
  if (!answer?.style_ref) throw coded('style_not_confirmed', 409, { workspace_id, reason: 'style_not_confirmed' });
  if (answer.story_confirmed !== true) throw coded('story_not_confirmed', 409, { workspace_id, reason: 'story_not_confirmed' });
}

// fC (state reuse): the states of one identity (items carrying of_node) are grouped and each group goes through reuseFor. A state
// whose differences match a twin that has media is served by that media: it needs no new image, so it leaves the wave and is not
// priced. Returns { items: the rest, reused: [{ node, source }] }. Items without of_node pass through unchanged.
export function reuseStates(items) {
  const groups = new Map();
  for (const it of items) if (it.of_node) groups.set(it.of_node, [...(groups.get(it.of_node) || []), it]);
  const served = new Map();
  for (const group of groups.values()) {
    const states = group.map(it => ({ node: it.node, differences: it.differences ?? null, images: it.has_media ? { image: true } : {} }));
    for (const { node, source } of reuseFor(states)) if (source !== null) served.set(node, source);
  }
  return { items: items.filter(it => !(it.of_node && served.has(it.node))), reused: [...served].map(([node, source]) => ({ node, source })) };
}

export const estimate = items => ({ estimate_credits: round2(items.reduce((sum, it) => sum + it.credits, 0)), unit: unitOf(items), price_source: 'route_table', price_table_checked: PRICE_TABLE.checked });

// The prepare request of one wave item, read from the item the wave stored (its priced record, from Story Atom's required_media).
// Route, node, parent, time point, tool and the priced params are the item's own, so the route is the item's route, never the
// slot the caller might name. The caller names only the wave and the item key. A prompt-written route still takes its prompt
// from the caller, and the provider is named by the caller; nothing here submits a job.
/**
 * One image regenerated (route image_edit): the named image's current link is found, priced from the route table and frozen as a one-item
 * rebuild wave. Nothing is spent until the person approves it.
 */
export async function requestImageEdit(ctx, { project_id, workspace_id, node, time_point, media_id, change, aspect_ratio, idempotency_key }) {
  const on = time_point ?? node;
  const { links } = on ? await ctx.repo.media(ctx.owner, 'node_links', { project_id, node: on, ...(time_point ? { role: 'frame' } : {}) }) : { links: [] };
  const link = (links ?? []).find(l => (media_id ? l.media_id === media_id : !l.is_stale));
  if (!link) throw Object.assign(coded('image_not_found', 404, { node: on ?? null, media_id: media_id ?? null }), { public: true });
  const at = link.time_point ?? time_point ?? null;
  const item = priceSlot(workspace_id, { node: on, slot: 'image_edit', route: 'image_edit', ...(at ? { time_point: at } : {}) });
  const tag = createHash('sha256').update(link.media_id + change).digest('hex').slice(0, 12);
  return ctx.repo.wave(ctx.owner, 'request', { project_id, workspace_id, wave: 'rebuild', idempotency_key, items: [{
    ...item, key: item.key + ':' + tag, output_key: item.output_key + '_' + tag, label: 'Edit: ' + change.slice(0, 100),
    params: { ...item.params, ...(aspect_ratio ? { aspect_ratio } : {}) },
    edit: { change, media_id: link.media_id, association: { node: on, role: link.role, slot: link.slot, ...(at ? { time_point: at } : {}), ...(link.association_meta ? { association_meta: link.association_meta } : {}) } },
  }] });
}

export async function waveItemRequest(ctx, { project_id, wave_id, item_key }) {
  const wave = await ctx.repo.wave(ctx.owner, 'read', { project_id, wave_id });
  const item = wave.items.find(i => i.key === item_key);
  if (!item) throw coded('WAVE_ITEM_UNKNOWN', 404, { item_key, wave_id });
  return {
    project_id, workspace_id: wave.workspace_id, wave_id, item_key,
    route: routeName(item), tool: item.tool, node: item.node,
    ...(item.parent ? { parent_node: item.parent } : {}),
    ...(item.time_point ? { time_point: item.time_point } : {}),
    ...(Array.isArray(item.time_points) ? { time_points: item.time_points } : {}),
    ...(item.output_key ? { output_key: item.output_key } : {}),
    ...(item.video_prompt ? { video_prompt: item.video_prompt } : {}),
    ...(item.edit ? { edit: item.edit } : {}),
    arguments: { params: { ...(item.params ?? {}) } },
  };
}

export const selected = (items, { include = [], exclude = [] } = {}) => {
  const hit = (it, pats) => {
    const key = it?.key ?? '';
    const node = it?.node ?? '';
    return pats.some(p => key === p || (node && node === p) || key.startsWith(`${p}:`) || (p.endsWith(':') || p.endsWith('*') ? key.startsWith(p.replace(/\*$/, '')) : false));
  };
  return items.filter(it => (!include.length || hit(it, include)) && !hit(it, exclude));
};
