import { createHash } from 'node:crypto';
import sharp from 'sharp';
import { canonicalJson } from '../press.js';
import { nameOf } from '../ids.js';
import { generationCopy, generationInput, linkMedia, tagLinkFor } from '../execution/links.js';
import { panelLayoutSheet, shotLayoutSheet, singleCellSheet } from './layout-sheet.js';
import { castSheet, locationSheet, missingReferences, propSheet, resolveAllAt, resolveAt } from './reference-sheets.js';
import { dissectPropGrid, checkedFrame, dissectStoryboard, dissectTurnaround } from './dissect.js';
import { composeDirectorBoard } from './director-board.js';
// The cut each link was made with (the guide it was cut by): a sheet cut again by a changed guide links its new pieces.
const CUT = { turnaround: 'g' + GUIDES.cast_turnaround.sha256.slice(0, 8), storyboard: 'g' + GUIDES.storyboard_grid.sha256.slice(0, 8) };
import { mp4Info } from './assembly.js';
import { boardInputOrder } from '../prompts/presets.js';
import { GUIDES } from './guides.js';
import { BOARD_CELLS } from '../execution/routes.js';

// The compositors as service jobs (01 §2: Morpheus owns the compositors; 04: read → fill → route → output + dissect →
// write). Everything here is code: no prompt, no judgement, no paid call. Stored results are derived media: crops are shown
// to the person; sheets and the director board are working files that are visible like any other media.
const fail = (m, status = 400) => Object.assign(Error(m), { status });
const sha = b => createHash('sha256').update(b).digest('hex');

// Stored bytes of a media item. For generation inputs the name-tagged copy (12 rule 18) under the node the item is linked to:
// its stored tagged copy (store both, EJ 2026-10-26; links.js generationCopy), the bytes generation receives.
export async function bytesOf(ctx, project_id, media_id, { tagged = true, node = null, also = [] } = {}) {
  ctx.assemblySignal?.throwIfAborted();
  const tag = tagged ? await tagLinkFor(ctx, project_id, node, media_id, { also }) : null;
  if (tag) {
    const copy = await generationCopy(ctx, project_id, media_id, { role: tag.role, node: tag.node ?? node, label: tag.label ?? undefined });
    ctx.assemblySignal?.throwIfAborted();
    return copy.bytes;
  }
  const id = tagged ? await generationInput(ctx, project_id, media_id, { node, also }) : media_id;
  const m = await ctx.repo.media(ctx.owner, 'media_capability', { project_id, media_id: id });
  if (m.status !== 'ready') throw fail('media_not_ready', 409);
  const bytes = await ctx.repo.download(m.object_path);
  ctx.assemblySignal?.throwIfAborted();
  return bytes;
}

export async function storeDerived(ctx, project_id, { bytes, mime_type = 'image/png', filename, kind, of_media_id = null, internal = false, details = {} }) {
  const meta = mime_type.startsWith('image/') ? await sharp(bytes).metadata() : {};
  const slot = await ctx.repo.media(ctx.owner, 'derived_reserve', { project_id, filename, mime_type, size: bytes.length, kind, of_media_id, internal, details });
  await ctx.repo.store(slot.object_path, bytes, mime_type);
  await ctx.repo.media(ctx.owner, 'derive_finalize', { project_id, media_id: slot.media_id, sha256: sha(bytes), width: meta.width, height: meta.height });
  return slot.media_id;
}

// ONE LOCATION PER BOARD (03 §8, decided with Nik): boards of up to 4 consecutive (2×2 cells, Nik 2026-10-31) workspace time points, split where the
// location changes. A sublocation stays on its parent location's board (parent_location names the parent).
export function splitBoards(timePoints) {
  const boards = [];
  let current = null;
  for (const tp of timePoints) {
    const where = tp.parent_location || tp.location || null;
    if (!current || current.time_points.length === BOARD_CELLS || current.location !== where) boards.push(current = { location: where, time_points: [] });
    current.time_points.push(tp.time_point);
  }
  return boards.map((b, i) => ({ board: i + 1, ...b }));
}

const LAYOUTS = { shots: shotLayoutSheet, panels: panelLayoutSheet, single: (tps, images) => singleCellSheet(tps[0], images) };
const appearsIn = (node, tps, field) => tps.filter(tp => (tp[field] || []).includes(node)).map(tp => tp.time_point);

// Load the image map of a resolved entity: { name: media_id } → { name: bytes } (tagged copies, under the entity's node).
// `base` is the entity's own node: a state (a place's state keeps its base's eye-level icon) names a picture linked under the base.
async function loadImages(ctx, project_id, images, node, base = null) {
  const out = {};
  const also = base && base !== node ? [base] : [];
  for (const [name, v] of Object.entries(images || {})) {
    if (Array.isArray(v)) { out[name] = []; for (const id of v) out[name].push(await bytesOf(ctx, project_id, id, { node, also })); }
    else if (v) out[name] = await bytesOf(ctx, project_id, v, { node, also });
  }
  return out;
}

// The inputs of one storyboard (or one regenerated frame, or one comic page), built from the graph details the caller
// read from Story Atom: the layout sheet, and the location, cast and prop sheets holding ONLY what appears in these time
// points, each entity resolved to its state at the time point (04 Time point resolve). Input orders (OPEN PLANNING GAPS 4):
// storyboard = layout → location → cast → prop → style ref; video = director board → location → cast → prop → style ref → grounding video (optional slot 6; execution.js prepareClipItem).
// THE GRAPH IS THE SOURCE: every entity is resolved here from its graph images at its time points, and the whole board is
// refused (references_missing) before anything is stored when one of them lacks the reference images its sheet needs.
export async function composeBoardSheets(ctx, p) {
  const tps = p.time_points;
  const names = new Map([...(p.cast || []), ...(p.props || [])].map(e => [e.node, e.name || nameOf(e.node)]));
  if (p.location) names.set(p.location.node, p.location.name || nameOf(p.location.node));
  const cells = tps.map(tp => ({ ...tp, location: tp.location ? names.get(tp.location) || nameOf(tp.location) : null,
    cast: (tp.cast || []).map(n => names.get(n) || nameOf(n)), props: (tp.props || []).map(n => names.get(n) || nameOf(n)) }));

  // Resolve every entity first (no bytes loaded, nothing stored yet), so a missing reference refuses the board before a sheet is made.
  const castIn = [];
  for (const c of p.cast || []) {
    const at = appearsIn(c.node, tps, 'cast');
    if (at.length) { const resolved = resolveAllAt(c, at); resolved.forEach((r, idx) => castIn.push({ node: idx === 0 ? c.node : r.node, base_node: c.node, billing: idx === 0 ? c.billing : (c.billing ?? 1) + idx * 0.1, r })); }
  }
  // The top-down is the one the location links (step 3, or step 1 when the person chose to keep it): nothing is decided here.
  const locationIn = p.location ? resolveAt({ node: p.location.node, images: { topdown: p.location.topdown, icon: p.location.icon }, states: p.location.states }, tps.map(t => t.time_point)) : null;
  const propIn = [];
  for (const pr of p.props || []) {
    const at = appearsIn(pr.node, tps, 'props');
    if (at.length) propIn.push({ node: pr.node, connections: pr.connections, r: resolveAt({ node: pr.node, images: { cell: pr.cell }, states: (pr.states || []).map(s => ({ ...s, images: { cell: s.cell } })) }, at) });
  }
  const gaps = [
    ...castIn.map(e => ({ node: e.node, kind: 'cast', missing: missingReferences('cast', e.r.images) })),
    ...(locationIn ? [{ node: p.location.node, kind: 'location', missing: missingReferences('location', locationIn.images) }] : []),
    ...propIn.map(e => ({ node: e.node, kind: 'prop', missing: missingReferences('prop', e.r.images) })),
  ].filter(g => g.missing.length);
  if (gaps.length) throw Object.assign(fail('references_missing'), { details: { entities: gaps } });

  // Grounding frames (optional): a time point's grounding_media is loaded clean (untagged) and drawn into its cell of the layout sheet.
  const frames = [];
  for (const tp of tps) {
    frames.push(tp.grounding_media ? await bytesOf(ctx, p.project_id, tp.grounding_media, { tagged: false }) : null);
  }
  const layout = await LAYOUTS[p.layout || 'shots'](cells, frames.some(Boolean) ? frames : null);
  const details = { workspace_id: p.workspace_id, node: p.node, time_points: tps.map(t => t.time_point) };
  const sheets = { layout: await storeDerived(ctx, p.project_id, { bytes: layout.bytes, filename: (p.layout || 'shots') + '_layout_sheet.png', kind: 'morpheus.layout_sheet/v1', internal: true, details }) };
  const cut = {};

  const cast = [];
  for (const c of castIn) cast.push({ node: c.node, billing: c.billing, images: await loadImages(ctx, p.project_id, c.r.images, c.r.node, c.base_node ?? c.node) });
  if (cast.length) {
    const s = await castSheet(cast);
    sheets.cast = await storeDerived(ctx, p.project_id, { bytes: s.bytes, filename: 'cast_sheet.png', kind: 'morpheus.cast_sheet/v1', internal: true, details: { ...details, cut: s.cut, dropped_cast: s.dropped_cast } });
    cut.cast = { cut: s.cut, dropped_cast: s.dropped_cast };
  }
  if (p.location) {
    const loaded = await loadImages(ctx, p.project_id, locationIn.images, locationIn.node, p.location.node);
    const subs = [];
    for (const s of p.location.sublocations || []) if (s.icon) subs.push({ node: s.node, connections: s.connections, icon: await bytesOf(ctx, p.project_id, s.icon, { node: s.node }) });
    const s = await locationSheet({ node: p.location.node, topdown: loaded.topdown, icon: loaded.icon, sublocations: subs });
    sheets.location = await storeDerived(ctx, p.project_id, { bytes: s.bytes, filename: 'location_sheet.png', kind: 'morpheus.location_sheet/v1', internal: true, details: { ...details, cut: s.cut } });
    cut.location = s.cut;
  }
  const props = [];
  for (const pr of propIn) props.push({ node: pr.node, connections: pr.connections, cell: (await loadImages(ctx, p.project_id, pr.r.images, pr.r.node, pr.node)).cell });
  if (props.length) {
    const s = await propSheet(props);
    sheets.prop = await storeDerived(ctx, p.project_id, { bytes: s.bytes, filename: 'prop_sheet.png', kind: 'morpheus.prop_sheet/v1', internal: true, details: { ...details, cut: s.cut } });
    cut.prop = s.cut;
  }
  // One-shot board inputs (Nik 2026-10-28, D-20261028-016): 1 the cell guide (layout sheet / grid input png), 2 location sheet,
  // 3 cast sheet, 4 prop sheet, 5 style reference sheet (when passed as p.style_ref).
  const styleRef = p.style_ref ?? null;
  const styleNode = p.media_style ?? (styleRef ? 'media_style' : null);
  const { images: generation_inputs, style_sentence } = boardInputOrder({ template: sheets.layout, cast: sheets.cast ? [sheets.cast] : [],
    location: sheets.location, props: sheets.prop ? [sheets.prop] : [], style_ref: styleRef, style_line: p.style_line });
  // The video's inputs after the director board keep their own order: location → cast → prop; prepareClipItem adds the style reference sheet (5) and the grounding video (6).
  const order = ['location', 'cast', 'prop'].filter(k => sheets[k]).map(k => sheets[k]);
  return {
    project_id: p.project_id, workspace_id: p.workspace_id, node: p.node, layout: p.layout || 'shots', sheets, cut,
    ...(styleRef ? { style_ref: styleRef } : {}),
    // Keep the media-id list for existing consumers; provider requests require typed input objects.
    generation_inputs, style_sentence,
    provider_inputs: generation_inputs.map(media_id => ({
      media_id,
      role: 'image_references',
      ...(styleRef && media_id === styleRef && styleNode ? { node: styleNode } : {}),
    })),
    video_inputs_after_board: order,
    layout_cells: layout.cells.filter(c => c.time_point).map(c => ({ time_point: c.time_point, font_size: c.font_size, overflow: c.overflow,
      ...(tps[c.index]?.grounding_media ? { grounding_media: tps[c.index].grounding_media } : {}) })),
  };
}

// The director board from the frames of one board (dissected, or after a frame was redone), stored as an internal working
// file and linked to the board node (role board, slot director_board) in the workspace.
export async function directorBoard(ctx, p) {
  const frames = [];
  for (const f of p.frames) frames.push({ ...f, image: await bytesOf(ctx, p.project_id, f.media_id, { tagged: false }) });
  const cast = [];
  for (const c of p.cast || []) cast.push({ node: c.node, images: await loadImages(ctx, p.project_id, { front: c.front, back: c.back, icon: c.icon, eyes: c.eyes, strip: c.strip, mark: c.mark, sheet: c.sheet }, c.state_node || c.node, c.node) });
  // The location top-down arrives as a bare media id (no node), so it is read clean: a tag-role input needs its node (input_node_required).
  const location = p.location_topdown ? await bytesOf(ctx, p.project_id, p.location_topdown, { tagged: false }) : null;
  const board = await composeDirectorBoard({ frames, cast, location });
  const media_id = await storeDerived(ctx, p.project_id, { bytes: board.bytes, filename: 'director_board.png', kind: 'morpheus.director_board/v1', internal: true,
    of_media_id: p.of_media_id ?? null, details: { workspace_id: p.workspace_id, node: p.node, frames: p.frames.map(f => ({ time_point: f.time_point, media_id: f.media_id })) } });
  const linked = await linkMedia(ctx, p.project_id, { node: p.node, media_id, role: 'board', slot: 'director_board', workspace_id: p.workspace_id ?? null,
    association_meta: { frames: p.frames.length } }, { idempotency_key: 'director-board-' + media_id });
  return { media_id, links: linked.links.map(l => l.link_id), dropped_cast: board.dropped_cast };
}

// OUTPUT + DISSECT after a generation is stored (04): cut at known lines and link each piece to its node, so the crops,
// cells and frames are media of their own (version history, stale, snap-back). The job froze what to cut (spec.dissect).
// Where a turnaround crop lands. A base sheet's icon is the node's icon; a state sheet's icon is never the icon (state_icon).
const PIECE_TAG = Object.freeze({ front: 'FRONT', back: 'BACK', icon: 'ICON', eyes: 'EYES', profile_left: 'L-PROFILE', profile_right: 'R-PROFILE', back_head: 'BACK HEAD', mark: 'MARK' });
const turnaroundLink = (crop, state, base) => {
  if (crop === 'icon') return state ? { role: 'state', slot: 'state_icon' } : { role: 'icon', slot: base + '_icon' };
  return { role: state ? 'state' : 'reference', slot: base + '_' + crop };
};
export async function dissectAfterIngest(ctx, job, file) {
  const d = job.spec.dissect, a = job.spec.association || {};
  if (!d || !file || !/^image\//.test(file.mime)) return null;
  const project_id = job.project_id, workspace_id = a.workspace_id ?? job.workspace_id ?? null;
  const link = (m, l, key) => linkMedia(ctx, project_id, { workspace_id, rebase: Boolean(a.rebase), ...l, media_id: m }, { idempotency_key: key });
  const out = { kind: d.kind, media: [] };
  if (d.kind === 'turnaround') {
    // identity.media / state.media: sheet · front · back · icon · eyes · head (profile left · profile right · back of head, or
    // mark), the same lines for states (04). Icon on a graph node = base icon: a state sheet's icon is only its state_icon.
    // Each piece carries its tag NAME · <piece> as association_meta.label; the name-tagged copy is stamped from it when it is
    // linked and stored beside it (store both, EJ 2026-10-26). The strip has no piece tag: it stays linked as the director board's source
    // (internal), and at dispatch it takes the node's own name.
    const state = a.role === 'state';
    const who = a.label || nameOf(a.node);
    const parts = await dissectTurnaround(file.bytes, { mark: d.mark === true });
    for (const name of Object.keys(parts).filter(k => k !== 'sheet')) {
      const id = await storeDerived(ctx, project_id, { bytes: parts[name], filename: name + '.png', kind: 'morpheus.turnaround_crop/v1', of_media_id: file.media_id, details: { crop: name } });
      const { role, slot } = turnaroundLink(name, state, a.slot || job.spec.route);
      const piece = PIECE_TAG[name] ? { label: who + ' · ' + PIECE_TAG[name] } : {};
      await link(id, { node: a.node, role, slot, association_meta: { crop: name, sheet_media_id: file.media_id, ...piece } }, 'dissect-' + job.job_id + '-' + CUT.turnaround + '-' + name);
      out.media.push({ crop: name, media_id: id });
    }
  } else if (d.kind === 'prop_grid') {
    // prop.media.grid · state.cell_index; icon = base cell.
    const cells = await dissectPropGrid(file.bytes, d.cells.length);
    for (const [i, cell] of cells.entries()) {
      const id = await storeDerived(ctx, project_id, { bytes: cell, filename: 'cell_' + i + '.png', kind: 'morpheus.prop_cell/v1', of_media_id: file.media_id, details: { cell_index: i } });
      await link(id, { node: d.cells[i].node, role: i === 0 ? 'icon' : 'state', slot: 'prop_grid_cell', association_meta: { cell_index: i, grid_media_id: file.media_id } }, 'dissect-' + job.job_id + '-cell-' + i);
      out.media.push({ cell_index: i, node: d.cells[i].node, media_id: id });
    }
  } else if (d.kind === 'storyboard') {
    // Four frames, each linked to its own time point (snap-back), then the director board composed from them.
    const tps = d.board.time_points;
    const frames = await dissectStoryboard(file.bytes, tps.length);
    const boardFrames = [];
    for (const [i, f] of frames.entries()) {
      const tp = tps[i];
      // A frame whose checks failed (blank, wrong ratio) keeps its problems in its details and its link, so the review shows them (fC).
      const problems = f.problems ?? [];
      const id = await storeDerived(ctx, project_id, { bytes: f.original, filename: 'frame_' + (i + 1) + '.png', kind: 'morpheus.frame/v1', of_media_id: file.media_id, details: { cell: i + 1, time_point: tp.time_point, problems } });
      await link(id, { node: tp.time_point, role: 'frame', slot: 'storyboard_frame', time_point: tp.time_point, association_meta: { cell: i + 1, board_node: a.node ?? null, grid_media_id: file.media_id, problems } },
        'dissect-' + job.job_id + '-' + CUT.storyboard + '-frame-' + (i + 1));
      out.media.push({ time_point: tp.time_point, media_id: id });
      boardFrames.push({ ...tp, media_id: id });
    }
    out.director_board = await directorBoard(ctx, { project_id, workspace_id, node: d.board.node || a.node, frames: boardFrames, cast: d.board.cast, location_topdown: d.board.location_topdown, of_media_id: file.media_id });
  } else if (d.kind === 'board_frame') {
    // One frame of a board painted a frame at a time. The frame that completes the board composes the director board.
    const board = d.board.node || a.node;
    const { original, problems } = await checkedFrame(file.bytes);
    const id = await storeDerived(ctx, project_id, { bytes: original, filename: 'frame_' + d.cell + '.png', kind: 'morpheus.frame/v1', of_media_id: file.media_id, details: { cell: d.cell, time_point: d.time_point, problems } });
    await link(id, { node: d.time_point, role: 'frame', slot: 'storyboard_frame', time_point: d.time_point, association_meta: { cell: d.cell, board_node: board, grid_media_id: file.media_id, problems, ...(a.association_meta?.made_with ? { made_with: a.association_meta.made_with } : {}) } }, 'frame-' + job.job_id);
    out.media.push({ time_point: d.time_point, media_id: id });
    const frames = [];
    for (const tp of d.board.time_points) {
      const { links } = await ctx.repo.media(ctx.owner, 'node_links', { project_id, node: tp.time_point, role: 'frame' });
      const mine = links.find(l => !l.is_stale && l.is_current !== false && (l.association_meta?.board_node ?? board) === board);
      if (mine) frames.push({ ...tp, media_id: tp.time_point === d.time_point ? id : mine.media_id });
    }
    if (frames.length === d.board.time_points.length) {
      out.director_board = await directorBoard(ctx, { project_id, workspace_id, node: board, frames, cast: d.board.cast, location_topdown: d.board.location_topdown, of_media_id: file.media_id });
    }
  }
  return out;
}

// Resolve the complete stored pick sequence. A requested subset or reordered clip list is not an approved cut.
export async function resolveWorkspaceAssemblyPlan(ctx, p) {
  if (typeof ctx.storyAtom?.workspaceNodes !== 'function' || typeof ctx.storyAtom?.boardInputs !== 'function') {
    throw fail('workspace_arrangement_capability_unavailable', 503);
  }
  const graph = await ctx.storyAtom.workspaceNodes(ctx.owner, p.project_id, p.workspace_id);
  const rows = Array.isArray(graph?.time_points) ? graph.time_points : [];
  const pointId = row => typeof row === 'string' ? row : row?.time_point ?? row?.node ?? null;
  if (!rows.length) {
    const media = await ctx.repo.media(ctx.owner, 'media_capability', { project_id: p.project_id, media_id: p.clips[0] });
    const jobId = media?.job_id;
    if (!jobId) throw fail('workspace_arrangement_capability_unavailable', 503);
    const job = await ctx.repo.execution(ctx.owner, 'read', { project_id: p.project_id, job_id: jobId });
    const time_point = job?.spec?.association?.time_point;
    if (!time_point) throw fail('workspace_arrangement_capability_unavailable', 503);
    const probe = await ctx.storyAtom.boardInputs(ctx.owner, { project_id: p.project_id, workspace_id: p.workspace_id, time_point });
    if (probe?.workspace_arrangement_present === false) return null;
    if (probe?.workspace_arrangement_present === true) throw fail('workspace_time_points_invalid', 409);
    throw fail('workspace_arrangement_capability_unavailable', 503);
  }
  const orderedPoints = rows.map(pointId);
  if (orderedPoints.some(id => typeof id !== 'string' || !id) || new Set(orderedPoints).size !== orderedPoints.length) {
    throw fail('workspace_time_points_invalid', 409);
  }
  const pointIndex = new Map(orderedPoints.map((id, index) => [id, index]));
  const discovered = new Map();
  const pointPicks = new Map();
  let capability;
  for (let offset = 0; offset < orderedPoints.length; offset += 12) {
    const batch = orderedPoints.slice(offset, offset + 12);
    const boards = await Promise.all(batch.map(time_point => ctx.storyAtom.boardInputs(ctx.owner, {
      project_id: p.project_id, workspace_id: p.workspace_id, time_point,
    })));
    for (let i = 0; i < boards.length; i++) {
      const bi = boards[i], requestedPoint = batch[i];
      if (typeof bi?.workspace_arrangement_present !== 'boolean') throw fail('workspace_arrangement_capability_unavailable', 503);
      if (capability === undefined) capability = bi.workspace_arrangement_present;
      else if (capability !== bi.workspace_arrangement_present) throw fail('workspace_arrangement_inconsistent', 409);
      if (!capability) continue;
      const pick = bi.pick;
      if (!pick) continue;
      if (typeof pick.pick_id !== 'string' || !pick.pick_id || typeof pick.duration_seconds !== 'number' ||
          !Number.isFinite(pick.duration_seconds) || pick.duration_seconds <= 0 ||
          !Array.isArray(pick.time_points) || !pick.time_points.length || typeof bi.node !== 'string' || !bi.node ||
          (pick.board_index !== undefined && (!Number.isInteger(pick.board_index) || pick.board_index < 1))) {
        throw fail('assembly_pick_provenance_unavailable', 409);
      }
      const pickPoints = pick.time_points.map(pointId);
      const priorPick = pointPicks.get(requestedPoint);
      if (priorPick && priorPick !== pick.pick_id) throw fail('workspace_arrangement_inconsistent', 409);
      pointPicks.set(requestedPoint, pick.pick_id);
      const boardPoints = Array.isArray(bi.time_points) ? bi.time_points.map(pointId) : [];
      if (boardPoints.length !== pickPoints.length || boardPoints.some((id, idx) => !id || id !== pickPoints[idx]) ||
          !pickPoints.includes(requestedPoint) || pickPoints.some(id => !pointIndex.has(id))) {
        throw fail('assembly_arrangement_mismatch', 409);
      }
      const indices = pickPoints.map(id => pointIndex.get(id));
      if (indices.some((index, idx) => idx > 0 && index !== indices[idx - 1] + 1)) throw fail('assembly_arrangement_mismatch', 409);
      const previous = discovered.get(pick.pick_id);
      const normalized = { pick_id: pick.pick_id, node: bi.node, time_points: pickPoints, duration_seconds: pick.duration_seconds,
        ...(pick.board_index !== undefined ? { board_index: pick.board_index } : {}) };
      if (previous && JSON.stringify(previous) !== JSON.stringify(normalized)) throw fail('workspace_arrangement_inconsistent', 409);
      if (!previous) discovered.set(pick.pick_id, normalized);
    }
  }
  if (capability === false) return null;
  if (capability !== true) throw fail('workspace_arrangement_capability_unavailable', 503);
  const discoveredPicks = [...discovered.values()];
  const indexed = discoveredPicks.filter(pick => pick.board_index !== undefined).length;
  if (indexed !== 0 && indexed !== discoveredPicks.length) throw fail('workspace_arrangement_inconsistent', 409);
  const picks = discoveredPicks.sort((a, b) => pointIndex.get(a.time_points[0]) - pointIndex.get(b.time_points[0]));
  if (indexed && picks.some((pick, index) => pick.board_index !== index + 1)) throw fail('workspace_arrangement_inconsistent', 409);
  if (!picks.length) throw fail('assembly_arrangement_mismatch', 409);
  const pickedPoints = picks.flatMap(pick => pick.time_points);
  if (pickedPoints.length !== orderedPoints.length || pickedPoints.some((id, index) => id !== orderedPoints[index]) ||
      orderedPoints.some(id => !pointPicks.has(id))) throw fail('assembly_arrangement_mismatch', 409);

  const clipPlans = [];
  for (const pick of picks) {
    const links = (await ctx.repo.media(ctx.owner, 'node_links', { project_id: p.project_id, node: pick.node, role: 'clip' })).links ?? [];
    const matching = links.filter(l => l.role === 'clip' && l.slot === 'clip' && l.workspace_id === p.workspace_id &&
      l.is_current === true && l.is_stale !== true);
    if (matching.length !== 1) throw fail('assembly_clip_link_mismatch', 409);
    const link = matching[0], media_id = link.media_id;
    const media = await ctx.repo.media(ctx.owner, 'media_capability', { project_id: p.project_id, media_id });
    if (media.status !== 'ready' || media.variant !== 'clean' || !String(media.mime_type).startsWith('video/')) {
      throw fail('assembly_input_not_ready', 422);
    }
    const job_id = media.job_id ?? link.created_by_job_id;
    if (!job_id) throw fail('assembly_pick_provenance_unavailable', 409);
    const job = await ctx.repo.execution(ctx.owner, 'read', { project_id: p.project_id, job_id });
    const association = job?.spec?.association;
    const output = (job?.outputs ?? []).find(o => o.media_id === media_id && o.status === 'ready');
    if (job?.state !== 'ingested' || job.spec?.route !== 'clip' || !output || association?.workspace_id !== p.workspace_id ||
        association?.node !== pick.node || !pick.time_points.includes(association.time_point) || association?.role !== 'clip' || association?.slot !== 'clip') {
      throw fail('assembly_pick_provenance_unavailable', 409);
    }
    const frozenRaw = job.spec?.arguments?.params?.duration;
    if (typeof frozenRaw !== 'number' || !Number.isFinite(frozenRaw) || frozenRaw <= 0) {
      throw fail('assembly_pick_duration_unverifiable', 409);
    }
    if (Math.abs(frozenRaw - pick.duration_seconds) > 1e-6) throw fail('assembly_pick_duration_mismatch', 409);
    const frameValue = pick.duration_seconds * 24, frames = Math.round(frameValue);
    if (Math.abs(frameValue - frames) > 1e-7) throw fail('assembly_pick_duration_not_frame_aligned', 409);
    clipPlans.push({
      pick_id: pick.pick_id, media_id, node: pick.node, time_points: pick.time_points,
      duration_seconds: pick.duration_seconds, frames, frozen_source_duration_seconds: frozenRaw,
    });
  }
  const orderedMedia = clipPlans.map(item => item.media_id);
  if (JSON.stringify(p.clips) !== JSON.stringify(orderedMedia)) throw fail('assembly_arrangement_mismatch', 409);
  const total_frames = clipPlans.reduce((sum, item) => sum + item.frames, 0);
  if (total_frames > 7200 * 24) throw fail('assembly_arrangement_mismatch', 409);
  return { version: 1, workspace_id: p.workspace_id, frame_rate: 24, total_frames, clips: clipPlans };
}

// ASSEMBLY of one workspace: clips in cut order (a clip set silent with set_clip_audio plays muted), A1 under, voiceover
// over; stored as the workspace's assembled cut (shown and downloadable) and linked to the workspace (role assembly).
export async function assembleWorkspace(ctx, p, renderer) {
  const arrangementPlan = p.arrangement_plan ?? null;
  const audio = p.audio_snapshot || await ctx.repo.media(ctx.owner, 'audio_get', { project_id: p.project_id, workspace_id: p.workspace_id });
  const assemblyBaseRequest = { clips: p.clips, size: p.size ?? null, voiceovers: p.voiceovers ?? [] };
  const assemblyRequestHash = sha(Buffer.from(canonicalJson({ ...assemblyBaseRequest, arrangement_plan: arrangementPlan, audio })));
  // The same key is reusable only for the same original request, audio snapshot and frozen ordered pick plan.
  const existing = (await ctx.repo.media(ctx.owner, 'node_links', { project_id: p.project_id, node: p.workspace_id, role: 'assembly', history: true })).links
    .find(l => l.association_meta?.idempotency_key === p.idempotency_key);
  if (existing) {
    const savedHash = existing.association_meta?.assembly_request_hash;
    if ((savedHash && savedHash !== assemblyRequestHash) || (!savedHash && arrangementPlan)) throw fail('idempotency_conflict', 409);
    return { media_id: existing.media_id, ...(await ctx.repo.media(ctx.owner, 'media_capability', { project_id: p.project_id, media_id: existing.media_id })).metadata.details, held: false, repeated: true };
  }
  const muted = new Set(audio.muted || []);
  const load = id => bytesOf(ctx, p.project_id, id, { tagged: false });
  const clips = [];
  for (const id of p.clips) {
    const m = await ctx.repo.media(ctx.owner, 'media_capability', { project_id: p.project_id, media_id: id });
    if (!String(m.mime_type).startsWith('video/')) throw fail('clip_not_video');
    const bytes = await load(id);
    const info = m.mime_type === 'video/mp4' ? mp4Info(bytes) : { has_audio: true, duration_s: null };
    const itemPlan = arrangementPlan?.clips?.find(item => item.media_id === id);
    if (arrangementPlan && !itemPlan) throw fail('assembly_arrangement_mismatch', 409);
    clips.push({ media_id: id, muted: muted.has(id), bytes, has_audio: info.has_audio,
      seconds: itemPlan?.duration_seconds ?? (m.duration_ms ? m.duration_ms / 1000 : info.duration_s),
      ...(itemPlan ? { target_frames: itemPlan.frames, target_seconds: itemPlan.duration_seconds } : {}) });
  }
  const a1 = audio.a1?.media_id ? { media_id: audio.a1.media_id, bytes: await load(audio.a1.media_id) } : null;
  const voiceovers = [];
  for (const v of p.voiceovers || []) voiceovers.push({ ...v, bytes: await load(v.media_id) });
  let bytes;
  try { bytes = await renderer({ clips, a1, voiceovers, size: p.size, arrangement_plan: arrangementPlan }); }
  catch (error) {
    await ctx.storyAtom.raiseFlag(ctx.owner, { project_id: p.project_id, kind: 'assembly_failed', node: p.workspace_id,
      message: 'The cut of ' + p.workspace_id + ' could not be assembled (' + error.message + '). Every clip, the song and the voiceover are unchanged.' });
    throw error;
  }
  const details = { workspace_id: p.workspace_id, clips: clips.map(c => ({ media_id: c.media_id, muted: c.muted, ...(c.has_audio ? {} : { silent: true }) })), a1: a1?.media_id ?? null,
    voiceovers: voiceovers.map(v => ({ media_id: v.media_id, at_seconds: v.at_seconds })),
    ...(arrangementPlan ? { arrangement_plan: arrangementPlan } : {}) };
  ctx.assemblySignal?.throwIfAborted();
  const media_id = await storeDerived(ctx, p.project_id, { bytes, mime_type: 'video/mp4', filename: 'assembly.mp4', kind: 'morpheus.assembly/v1', details });
  ctx.assemblySignal?.throwIfAborted();
  const linked = await linkMedia(ctx, p.project_id, { node: p.workspace_id, media_id, role: 'assembly', slot: 'assembly', workspace_id: p.workspace_id,
    association_meta: { clips: clips.length, a1: Boolean(a1), voiceovers: voiceovers.length, idempotency_key: p.idempotency_key,
      assembly_base_request: assemblyBaseRequest, assembly_request_hash: assemblyRequestHash } }, { idempotency_key: 'assembly-' + p.idempotency_key });
  return { media_id, ...details, held: linked.held };
}

