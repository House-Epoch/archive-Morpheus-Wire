import { createHash } from 'node:crypto';
import { PROCESS_VERSIONS } from './process-versions.js';
export { PROCESS_VERSIONS };
import { BOARD_MAX_FRAMES, BOARD_MIN_FRAMES, CLIP_ASPECT_VERSION, EXTEND_TAIL_SECONDS, notReadyOf, notReadyEntry, clipSeconds, routeOf, tablePrice, PRICE_TABLE, SEEDANCE_ASPECTS, workspaceAspectOf } from './routes.js';
import { reuseFor } from '../compose/reference-sheets.js';
import { currentSlots } from './links.js';
import { worldsOn } from './spatial-client.js';
import { boardVideoPrompt } from './video-prompt.js';

export function clipAspectOf(boardInputs) {
  const ratio = workspaceAspectOf(boardInputs);
  if (!SEEDANCE_ASPECTS.includes(ratio)) {
    throw coded('workspace_aspect_unsupported_for_video', 409, { ratio, supported: [...SEEDANCE_ASPECTS] });
  }
  return ratio;
}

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

const BOARD_CONTEXT_MAX_BYTES = 32 * 1024;
const BOARD_CONTEXT_VERSION = 1;
const jsonSafe = (value, seen = new Set()) => {
  if (value === null || typeof value === 'string' || typeof value === 'boolean') return true;
  if (typeof value === 'number') return Number.isFinite(value);
  if (typeof value !== 'object' || seen.has(value)) return false;
  if (!Array.isArray(value) && ![Object.prototype, null].includes(Object.getPrototypeOf(value))) return false;
  seen.add(value);
  const valid = Array.isArray(value)
    ? value.every(v => jsonSafe(v, seen))
    : Object.keys(value).every(k => value[k] !== undefined && jsonSafe(value[k], seen));
  seen.delete(value);
  return valid;
};

// Freeze the full prompt context, while hashing source fields that the persisted board contract can compare across old jobs.
// Nothing is truncated: incomplete or oversized context is refused.
export function freezeBoardContext(time_points, current_time_point, { origin = 'quoted_board', redo_note } = {}) {
  const unavailable = reason => { throw coded('board_context_unavailable', 409, { reason }); };
  // A board holds 1 to 6 frames (owner decision D1, 2026-11-11); the old fixed four left every 3- and 6-frame board without its context.
  if (!Array.isArray(time_points) || time_points.length < BOARD_MIN_FRAMES || time_points.length > BOARD_MAX_FRAMES) unavailable('board_frames_out_of_range');
  const seen = new Set();
  const board_context = time_points.map(t => {
    if (!t || typeof t !== 'object' || typeof t.time_point !== 'string' || !t.time_point) unavailable('time_point_missing');
    if (seen.has(t.time_point)) unavailable('duplicate_time_point');
    seen.add(t.time_point);
    const verbatim = typeof t.verbatim === 'string' ? t.verbatim : t.source;
    if (typeof verbatim !== 'string') unavailable('source_missing');
    const canonical = typeof t.verbatim === 'string';
    const cell = { time_point: t.time_point, verbatim };
    const fields = [
      ['action', t.action],
      ['shot', canonical ? t.shot : t.staging],
      ['staging', canonical ? t.staging : t.story_staging],
      ['time_of_day', t.time_of_day],
      ['where', t.where ?? t.sublocation_name],
    ];
    for (const [key, value] of fields) {
      if (value === undefined || value === null || value === '') continue;
      if (typeof value !== 'string') unavailable('invalid_' + key);
      cell[key] = value;
    }
    const dialogue = t.dialogue ?? [];
    if (!Array.isArray(dialogue)) unavailable('dialogue_missing');
    if (!dialogue.every(line => line && typeof line === 'object' && !Array.isArray(line) &&
        typeof line.line === 'string' && (line.speaker === undefined || typeof line.speaker === 'string') && jsonSafe(line))) {
      unavailable('dialogue_record_invalid');
    }
    // Prompt context keeps all JSON dialogue metadata; source comparison follows the persisted speaker/line contract.
    cell.dialogue = JSON.parse(JSON.stringify(dialogue));
    return cell;
  });
  if (!seen.has(current_time_point)) unavailable('current_time_point_missing');
  if (redo_note !== undefined && (typeof redo_note !== 'string' || redo_note.length > 500)) unavailable('redo_note_invalid');
  const note = typeof redo_note === 'string' && redo_note.length ? redo_note : undefined;
  // Canonical source identity excludes shot: composePreStoryboardInputs derives that annotation from audit/staging,
  // and the raw boardInputs source cannot prove it has stayed the same. Keep it in the frozen prompt snapshot.
  const source_context = board_context.map(cell => {
    const { shot, ...sourceCell } = cell;
    return {
      ...sourceCell,
      dialogue: cell.dialogue.map(line => ({ ...(line.speaker !== undefined ? { speaker: line.speaker } : {}), line: line.line })),
    };
  });
  const sourceBasis = { version: BOARD_CONTEXT_VERSION, board_context: source_context, current_time_point };
  const basis = { version: BOARD_CONTEXT_VERSION, board_context, current_time_point };
  let sourceSerialized, basisSerialized, serialized;
  try {
    sourceSerialized = JSON.stringify(sourceBasis);
    basisSerialized = JSON.stringify(basis);
    serialized = JSON.stringify({ version: BOARD_CONTEXT_VERSION, board_context, current_time_point, ...(note ? { redo_note: note } : {}) });
  } catch { unavailable('context_not_serializable'); }
  if (Buffer.byteLength(serialized, 'utf8') > BOARD_CONTEXT_MAX_BYTES || Buffer.byteLength(basisSerialized, 'utf8') > BOARD_CONTEXT_MAX_BYTES) unavailable('context_too_large');
  return {
    board_context, current_time_point,
    board_context_version: BOARD_CONTEXT_VERSION,
    board_source_sha256: createHash('sha256').update(sourceSerialized).digest('hex'),
    board_basis_sha256: createHash('sha256').update(basisSerialized).digest('hex'),
    board_context_sha256: createHash('sha256').update(serialized).digest('hex'),
    board_context_origin: origin,
    ...(note ? { redo_note: note } : {}),
  };
}

// Compare the original persisted story fields against current canonical inputs at redo quote time.
// Legacy shot is a precomposition annotation, so it stays in the frozen prompt but cannot be compared with raw boardInputs.
export function boardContextMatchesProvided(original, current) {
  if (!Array.isArray(original) || !Array.isArray(current) || original.length !== current.length) return false;
  return original.every((cell, index) => {
    const now = current[index];
    if (!cell || !now || cell.time_point !== now.time_point) return false;
    for (const key of Object.keys(cell)) {
      if (key === 'time_point' || key === 'dialogue' || key === 'shot') continue;
      if (!Object.hasOwn(now, key) || JSON.stringify(cell[key]) !== JSON.stringify(now[key])) return false;
    }
    const beforeDialogue = cell.dialogue ?? [];
    const nowDialogue = now.dialogue ?? [];
    if (!Array.isArray(beforeDialogue) || !Array.isArray(nowDialogue) || beforeDialogue.length !== nowDialogue.length) return false;
    return beforeDialogue.every((line, lineIndex) => {
      const nowLine = nowDialogue[lineIndex];
      if (!line || !nowLine || typeof line !== 'object' || typeof nowLine !== 'object') return false;
      return Object.keys(line).every(key => Object.hasOwn(nowLine, key) && JSON.stringify(line[key]) === JSON.stringify(nowLine[key]));
    });
  });
}

export function validateBoardFrameContext(request, current_time_points) {
  if (!request?.board_context) return null; // A previously approved legacy item keeps its original prompt path.
  if (request.current_time_point !== request.time_point || request.board_context_version !== BOARD_CONTEXT_VERSION ||
      !['quoted_board', 'redo_original'].includes(request.board_context_origin)) {
    throw coded('board_context_unavailable', 409, { reason: 'frozen_context_invalid' });
  }
  const frozen = freezeBoardContext(request.board_context, request.time_point, {
    origin: request.board_context_origin, redo_note: request.redo_note,
  });
  if (frozen.board_context_sha256 !== request.board_context_sha256) {
    throw coded('board_context_unavailable', 409, { reason: 'frozen_context_hash_mismatch' });
  }
  const current = freezeBoardContext(current_time_points, request.time_point);
  if (current.board_basis_sha256 !== request.board_basis_sha256) {
    throw coded('board_context_changed', 409, { board: request.node, time_point: request.time_point });
  }
  return frozen;
}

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
  // No price blocking (owner decision 2026-11-09): an unpriced item is never refused. Its credits stay 0 (the store needs a number) and
  // cost_info says the cost is not known; a known table price is information only, never a condition.
  const cost_info = main == null
    ? { known: false, reason: 'no_route_table_price', model: route.model }
    : { known: true, credits: main, source: 'route_table' };
  // A storyboard is one generation per board, shown to the person as its frames: count × price per frame (round 2). Its time
  // points are frozen on the item, so the prepare builds exactly the board that was approved.
  const frames = route.wave === 'storyboards' ? (entry.time_points?.length ?? null) : null;
  const extend = name === 'clip' && extendEnabled ? tablePrice({ model: routeOf('clip_extend').model, ...routeOf('clip_extend').args }, EXTEND_TAIL_SECONDS) : 0;
  const key = [entry.node, entry.slot, time_point].filter(Boolean).join(':');
  return {
    key, node: entry.node, slot: entry.slot, kind: entry.kind ?? null, ...(time_point ? { time_point } : {}), route: name, stage: stageOf(name),
    ...(entry.parent ? { parent: entry.parent } : {}), ...(entry.wardrobe_node ? { wardrobe_node: entry.wardrobe_node } : {}),
    ...(entry.redo_note ? { redo_note: entry.redo_note } : {}),
    label: entry.node + ' · ' + name.replace(/_/g, ' ') + (time_point ? ' · ' + time_point : '') + (seconds ? ' (' + seconds + ' s)' : ''),
    tool: route.tool, model: route.model, fallback: route.fallback || null, params, fallback_params,
    credits: round2((main ?? 0) + (extend ?? 0)), cost_info, fallback_credits: fallback_params ? tablePrice(fallback_params, seconds) : null,
    ...(seconds ? { seconds } : {}), ...(extend ? { extension_credits: extend } : {}),
    ...(frames ? { frames, credits_per_frame: round2((main ?? 0) / frames), time_points: [...entry.time_points] } : {}),
    max_jobs: route.max_jobs, output_key: [workspace_id, key.replace(/:/g, '_')].join(':'),
    ...(entry.media_id ? { stale_media_id: entry.media_id, reason: entry.reason ?? null } : {}),
    ...(name === 'board_frame' && entry.board_context ? {
      board_context: entry.board_context, current_time_point: entry.current_time_point,
      board_context_version: entry.board_context_version, board_context_sha256: entry.board_context_sha256,
      board_source_sha256: entry.board_source_sha256, board_basis_sha256: entry.board_basis_sha256,
      board_context_origin: entry.board_context_origin,
    } : {}),
  };
}

// Phase 5: a board is never one grid generation — one item per time point, each priced, generated, kept or redone on its own.
export const boardFrameEntries = entry => (Array.isArray(entry.time_points) && entry.time_points.length
  ? entry.time_points.map(time_point => ({ ...entry, route: 'board_frame', slot: 'board_frame', time_point, time_points: [time_point] }))
  : [entry]);

// The kinds a make-references scope can name (Story Atom's required_media kind): all · by kind · chosen (see selected).
export const KINDS = Object.freeze(['cast', 'location', 'prop', 'identity', 'state']);

// kinds (optional): only items of these kinds, e.g. ['cast', 'prop']. Empty or absent = every kind.
// THE ONE STORYBOARD GATE (EJ 2026-10-26): a cast member in a board either has its full sheet or an explicit skip (Story Atom's sheet
// field, board_inputs cast[].sheet). Any other is refused, CAST_SHEET_MISSING, naming who and how to fix it. Nothing else holds a board.
// Returns the advisory warnings ([] when every cast member is filled); the wave is still frozen, and generate_all names it as later.
export function assertCastSheets(bi) {
  const filled = v => v === 'skip' || /^media_[0-9a-f]{32}$/.test(String(v ?? ''));
  const missing = (bi?.cast ?? []).filter(c => !filled(c.sheet)).map(c => ({ node: c.node, name: c.name ?? null }));
  if (!missing.length) return [];
  return [{ code: 'CAST_SHEET_MISSING', message: 'Cast without a sheet: ' + missing.map(c => c.name || c.node).join(', ') + '. Frames use their linked picture (role reference on their node) until the sheet exists. To fix: make their cast sheet (references wave, cast_turnaround), or link a picture of them with link_node_media {node, media_id, role: "reference"}.',
    cast: missing, board: bi.node ?? null }];
}

export function inspectBoardManifest(bi) {
  if (!bi || typeof bi !== 'object') return {};
  const tps = Array.isArray(bi.time_points) ? bi.time_points : [];
  // A board holds 1 to 6 frames (owner decision 2026-11-11): no fixed size, and no rule that a trailer pick fills a board.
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
      frames: tps.length,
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
  const items = [], unrouted = [], warnings = [];
  let stale = [];
  if (wave === 'rebuild') {
    stale = await ctx.storyAtom.staleSet(ctx.owner, project_id, workspace_id);
    if (stale.length) await ctx.repo.media(ctx.owner, 'mark_stale', { project_id, idempotency_key: 'stale-' + createHash('sha256').update(JSON.stringify([workspace_id, stale])).digest('hex').slice(0, 40), items: stale });
    for (const s of [...stale, ...await olderWork(ctx, project_id, workspace_id, stale)]) {
      const link = await ctx.repo.media(ctx.owner, 'link_of', { project_id, node: s.node, media_id: s.media_id });
      // A stale storyboard frame is rebuilt as its own frame (Phase 5: one board_frame item for its own time point).
      if (link?.role === 'frame' && link.slot === 'storyboard_frame') {
        const bi = await ctx.storyAtom.boardInputs(ctx.owner, { project_id, workspace_id, time_point: link.association_meta?.board_node ?? link.time_point ?? s.node });
        const board = bi?.node, time_points = (bi?.time_points ?? []).map(t => t.time_point).filter(Boolean);
        const whole = { node: board, slot: 'storyboard', kind: 'board', time_point: board, time_points, media_id: s.media_id, reason: s.reason };
        const own = link.time_point ?? link.association_meta?.time_point;
        // The frame's own time point rebuilds alone; if it is no longer on the board, the board's frames rebuild instead.
        const entries = time_points.includes(own) ? [{ ...whole, route: 'board_frame', slot: 'board_frame', time_point: own, time_points: [own] }] : boardFrameEntries(whole);
        let placed = false;
        for (const entry of entries) {
          const item = board ? priceSlot(workspace_id, entry, { extendEnabled }) : null;
          if (item && notReady.has(item.route)) { unrouted.push({ node: s.node, media_id: s.media_id, ...notReadyEntry(item.route) }); placed = true; }
          else if (item && !items.some(i => i.key === item.key)) { items.push(item); placed = true; }
        }
        if (!placed) unrouted.push({ node: s.node, media_id: s.media_id, reason: 'no_route' });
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
      // Phase 5: a frame made by the deleted grid route (slot storyboard) rebuilds as a board_frame of its time point.
      const slot = link?.slot === 'location_topdown' ? 'location_final' : link?.slot === 'storyboard' ? 'board_frame' : sheetRoute ?? link?.slot;
      const priced = slot ? priceSlot(workspace_id, { node: s.node, slot, time_point: link.time_point, kind: s.kind ?? null, media_id: s.media_id, reason: s.reason }, { extendEnabled }) : null;
      const item = priced?.route === 'location_icon' && worldsOn(ctx, project_id) ? worldIcon(priced) : priced;
      if (item && notReady.has(item.route)) unrouted.push({ node: s.node, media_id: s.media_id, ...notReadyEntry(item.route) });
      else item ? items.push(item) : unrouted.push({ node: s.node, media_id: s.media_id, reason: 'no_route' });
    }
  } else {
    for (const r of await ctx.storyAtom.requiredMedia(ctx.owner, project_id, workspace_id)) {
      // A person's base sheet was made cell by cell on OpenAI (cast_cells, EJ 2026-10-26). Nik 2026-10-29: every image but exploration
      // is Nano Banana 2.1, so the base sheet is the cast_turnaround route again (one edit of the cast guide); an age variant keeps its own route.
      // Phase 5: a storyboard requirement expands to one board_frame item per time point BEFORE route resolution — there
      // is no 'storyboard' route anymore (the 2x2 grid generation is deleted), in every project, with or without a world.
      if (routeName(r) === 'storyboard') {
        if (wave !== 'storyboards') continue;
        if (notReady.has('board_frame')) { unrouted.push({ node: r.node, slot: r.slot, ...notReadyEntry('board_frame') }); continue; }
        // A board requirement with no time points has no frames to price: it is reported unrouted, never a null item.
        for (const e of boardFrameEntries(r)) { const item = priceSlot(workspace_id, e, { extendEnabled }); item ? items.push(item) : unrouted.push({ node: r.node, slot: r.slot, reason: 'no_route' }); }
        continue;
      }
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
  // A storyboards wave carries advisory warnings per board: a cast member without a sheet or a skip, and arrangement notes. A board of 1 to 6 frames is never held for its size.
  if (wave === 'storyboards') {
    for (let i = 0; i < unique.length; i++) {
      const bi = await ctx.storyAtom.boardInputs(ctx.owner, { project_id, workspace_id, time_point: unique[i].time_point ?? unique[i].node });
      const itemWarnings = [...assertCastSheets(bi)];
      const { warnings: manifestWarnings = [], ...manifest } = inspectBoardManifest(bi);
      itemWarnings.push(...manifestWarnings);
      unique[i] = { ...unique[i], ...manifest };
      if (unique[i].route === 'board_frame') {
        // A board the context cannot be frozen for is kept without its board_context fields (the legacy prompt path), and says why.
        try {
          unique[i] = { ...unique[i], ...freezeBoardContext(bi.time_points, unique[i].time_point) };
        } catch (error) {
          if (error.message !== 'board_context_unavailable') throw error;
          itemWarnings.push({ code: 'board_context_unavailable', reason: error.details?.reason ?? null });
        }
      }
      if (itemWarnings.length) {
        unique[i] = { ...unique[i], warnings: itemWarnings };
        warnings.push(...itemWarnings);
      }
    }
  }
  // An output wave is ready only when what its clips wait for is there: each clip's board approved (its frames kept). Live run 2026-11-11:
  // readiness said ready with no frame kept and no storyboard approved. Advisory, as every readiness code: the wave is still frozen.
  if (wave === 'output') {
    for (const it of unique.filter(i => ['clip', 'music_video_clip'].includes(i.route))) {
      const board = it.node;
      const st = await ctx.repo.wave(ctx.owner, 'storyboard_read', { project_id, workspace_id, board }).catch(() => null);
      if (st?.approved === true) continue;
      warnings.push({ code: 'storyboard_not_approved', board, item: it.key,
        message: 'The clip of ' + board + ' waits for its storyboard: keep every frame (review_results, submit_review), then approve_storyboard.' });
    }
  }
  return { items: await withVideoPrompts(ctx, project_id, workspace_id, buildOrder(unique)), unrouted, reused: reuse.reused, warnings, ...(wave === 'rebuild' ? { stale } : {}) };
}

// The clip's video prompt (Nik 2026-10-31), written once per director board when the wave is frozen and carried on the clip item
// (item.video_prompt), so the person sees it before approving and prepare uses exactly it. The same basis (preset version, board picture,
// time points) in an earlier wave of the workspace is reused, newest first: a retry freezes identical items and makes no second call.
// A failed call never blocks the wave: it is logged with its error and the item keeps the old composition (no video_prompt).
async function withVideoPrompts(ctx, project_id, workspace_id, items) {
  if (!items.some(i => i.route === 'clip')) return items;
  const canWritePrompts = typeof ctx.videoPrompter === 'function';
  let earlier = [];
  if (canWritePrompts) {
    try { earlier = (await ctx.repo.wave(ctx.owner, 'list', { project_id, workspace_id }))?.waves ?? []; }
    catch (error) { ctx.log?.({ event: 'video_prompt_failed', stage: 'list_waves', error: error.message }); }
  }
  const reuse = basis => earlier.flatMap(w => w.items ?? []).find(i => i.video_prompt?.basis === basis)?.video_prompt ?? null;
  const out = [];
  for (const item of items) {
    if (item.route !== 'clip') { out.push(item); continue; }
    const bi = await ctx.storyAtom.boardInputs(ctx.owner, { project_id, workspace_id, time_point: item.time_point ?? item.node });
    const workspace_aspect_ratio = clipAspectOf(bi);
    const frozen = {
      ...item,
      params: { ...(item.params ?? {}), aspect_ratio: workspace_aspect_ratio },
      workspace_aspect_version: CLIP_ASPECT_VERSION,
      workspace_aspect_ratio,
    };
    if (!canWritePrompts) {
      ctx.log?.({ event: 'video_prompt_skipped', reason: 'no_prompter' });
      out.push(frozen);
      continue;
    }
    const manifestInfo = inspectBoardManifest(bi);
    try {
      const { slot } = await currentSlots(ctx, project_id, bi.node, workspace_id);
      const video_prompt = await boardVideoPrompt(ctx, {
        project_id, workspace_id, bi, seconds: item.seconds ?? clipSeconds(bi.time_points?.length, bi.duration_seconds ?? bi.pick?.duration_seconds),
        director_board: slot('director_board'), workspace_aspect_ratio, reuse,
      });
      out.push({ ...frozen, ...manifestInfo, ...(video_prompt ? { video_prompt } : {}) });
    } catch (error) {
      ctx.log?.({ event: 'video_prompt_failed', node: item.node, error: error.message, ...(error.details ? { details: error.details } : {}) });
      out.push({ ...frozen, ...manifestInfo });
    }
  }
  return out;
}

// MEDIA_LOCKED §2 (row 2.0): make-references only after the story and the style are confirmed. The style reference is the
// one Story Atom holds for the project (graph_fields.style_ref), and the story is confirmed when graph_fields.story_confirmed
// is true. Without either no references wave is estimated, requested or redone.
// A Story Atom that is down stops the call as it does everywhere; one that cannot answer the question refuses the wave.
// Returns the advisory warnings ([] when both are confirmed). Story Atom being down or not configured still throws.
export async function assertStyleConfirmed(ctx, project_id, workspace_id) {
  let answer;
  try { answer = await ctx.storyAtom.graphFields(ctx.owner, { project_id, workspace_id, node: null }); }
  catch (error) {
    if (error.message === 'story_atom_unavailable' || error.message === 'story_atom_not_configured') throw error;
    return [{ code: 'style_not_confirmed', message: 'The style reference could not be read from Story Atom yet; references wait for it.', workspace_id, reason: 'style_unreadable' }];
  }
  if (!answer?.style_ref) return [{ code: 'style_not_confirmed', message: 'The project has no confirmed STYLE REFERENCE yet: images are made without it, so their look is not anchored. Make or link the style reference first (generate_style_reference, then link_node_media role style_ref).', workspace_id, reason: 'style_not_confirmed' }];
  if (answer.story_confirmed !== true) return [{ code: 'story_not_confirmed', message: 'The story is not confirmed in Story Atom yet; confirm it there.', workspace_id, reason: 'story_not_confirmed' }];
  return [];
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
    ...(item.workspace_aspect_version !== undefined ? {
      workspace_aspect_version: item.workspace_aspect_version, workspace_aspect_ratio: item.workspace_aspect_ratio,
    } : {}),
    ...(item.board_context ? {
      board_context: item.board_context, current_time_point: item.current_time_point,
      board_context_version: item.board_context_version, board_context_sha256: item.board_context_sha256,
      board_source_sha256: item.board_source_sha256, board_basis_sha256: item.board_basis_sha256,
      board_context_origin: item.board_context_origin,
    } : {}),
    ...(item.redo_note ? { redo_note: item.redo_note } : {}),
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
