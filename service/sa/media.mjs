// MEDIA HANDOFFS (Story Atom side) - shared contract §3:
//   SA → MW  required_media(workspace_id) → [{node, slot, kind}]       slots = Morpheus route names
//   MW → SA  link_media {node, media_id, role, workspace_id, time_point, rebase, slot?}
//            slot (optional, SA-3): the required_media slot / Morpheus route the media fills. It keeps assets of one role
//            apart. Without it, a top-level location's slot is read from its 3-step chain (see locationSlot).
//   MW → SA  frame_flag {time_point, value: regenerate|edit|keep}
// Rules 1-2: truth only in core; every frame/clip also links to its ORIGINAL time point (snap-back).
// Media sits above the DAG: a link never moves it, except a rebase link (rebase=true = new base), which makes
// everything built on the old base stale (rule 11, along born_from).
import { isTimePoint } from './ids.mjs';
import { raiseFlag } from './flags.mjs';
import { getWorkspace, setWorkspaceStyle, MEDIA_ID_RE } from './workspaces.mjs';
import { changeGraph } from './pass.mjs';
import { getProject } from './projects.mjs';
import { propagateStale, markMediaStale, currentLinks, clearStale, staleSet } from './stale.mjs';
import { STATE_KIND } from './validator.mjs';
import { stateConfirmed } from './states.mjs';
import { foldSameAs, personaOf } from './same-as.mjs';

// Morpheus media roles (src/core/tools/schemas.js role enum)
/** The top-level place of every room in the list, following parents. A room that matters has its own sheets and brings nothing. */
export function placesOfRooms(ids, byId) {
  const out = new Set();
  for (const id of ids) {
    let cur = byId.get(id);
    if (cur?.kind !== 'locations' || !cur.fields?.parent || cur.fields?.room_matters === true) continue;
    const seen = new Set([id]);
    while (cur?.fields?.parent && byId.has(cur.fields.parent) && !seen.has(cur.fields.parent)) { seen.add(cur.fields.parent); cur = byId.get(cur.fields.parent); }
    if (cur?.id && cur.id !== id) out.add(cur.id);
  }
  return out;
}

export const MEDIA_ROLES = Object.freeze(['reference', 'icon', 'state', 'sheet', 'frame', 'board', 'clip', 'comic_page', 'cover', 'style_ref', 'audio_track', 'voiceover', 'assembly']);
// outputs that hang on time points: these snap back to their original time point
export const TIME_POINT_ROLES = Object.freeze(['frame', 'board', 'clip', 'comic_page']);
export const FRAME_VALUES = Object.freeze(['regenerate', 'edit', 'keep']);
const LINK_ID_RE = /^link_[0-9a-f]{32}$/;
const SLOT_RE = /^[a-z][a-z0-9]*(_[a-z0-9]+)*$/;
export const LOCATION_SLOTS = Object.freeze(['location_draft', 'location_icon', 'location_final']);

// A top-level location is made in 3 steps (04 / file 12): top-down draft → eye-level icon (perspective) → final top-down.
// Draft and final share a role, so without an explicit slot: an icon is location_icon; a reference / sheet rebuilds the
// earliest stale step (a stale rebuild runs the chain in order), else it is the location_final once the location has its
// icon, else (still) the location_draft.
export function locationSlot(row, role) {
  if (row?.kind !== 'locations' || row.fields?.parent) return null;
  if (role === 'icon') return 'location_icon';
  if (role !== 'reference' && role !== 'sheet') return null;
  const cur = currentLinks(row.media);
  return ['location_draft', 'location_final'].find(s => cur.some(l => l.slot === s && l.stale))
    ?? (cur.some(l => l.slot === 'location_icon') ? 'location_final' : 'location_draft');
}
// A board holds 1 to MAX_BOARD_FRAMES frames (owner decision 2026-11-11), made one at a time. DEFAULT_BOARD_FRAMES is only the
// length of the default cover when nothing was picked; it is not a rule and a pick of any length 1..6 is one board.
export const MAX_BOARD_FRAMES = 6;
export const DEFAULT_BOARD_FRAMES = 4;
export const BOARD_FRAMES = Object.freeze({ min: 1, default: DEFAULT_BOARD_FRAMES, max: MAX_BOARD_FRAMES });

// THE SHEET FIELD (EJ 2026-10-26): a cast member either has its full sheet or is explicitly skipped. fields.sheet holds the media id
// of the sheet's front piece (written here when that piece is linked) or "skip" (the person's choice, written through the form). Any
// other value, or none, is empty. This is the one gate a storyboard is held at (Morpheus Wire refuses CAST_SHEET_MISSING).
export const SHEET_SKIP = 'skip';
export const castSheet = n => { const v = n?.fields?.sheet; return v === SHEET_SKIP || /^media_[0-9a-f]{32}$/.test(String(v ?? '')) ? v : null; };
const fail = (code, extra = {}) => { throw Object.assign(new Error(code), extra); };

// The style reference lives on the L6 media_style node (one current style_ref link per node). A workspace id, as Morpheus
// Wire sends it, resolves to the media style that workspace uses (or the core default); any other node must be a media_style.
// A workspace with no media style yet (a fresh story) gets "The story look" filed through the same forms the Studio uses
// (story_atom_change media_style), and the workspace is told to use it: the first style reference never fails for a missing node.
const STORY_LOOK = 'The story look';
const PLAIN_LOOK_LINE = "The look of the person's style reference picture.";
async function ensureStyleNode(store, project_id, workspace_id) {
  const first = async () => (await store.list('sa_nodes', { project_id, kind: 'media_style' }))[0]?.id ?? null;
  let id = await first();
  if (!id) {
    await changeGraph(store, { project_id, forms: { media_style: [{ name: STORY_LOOK, style_line: PLAIN_LOOK_LINE, description: PLAIN_LOOK_LINE }] } });
    id = await first();
  }
  if (!id) fail('NO_STYLE_NODE');
  await setWorkspaceStyle(store, { project_id, workspace_id, media_style: id });
  return id;
}
async function styleNodeOf(store, project_id, node, workspace_id) {
  let id = node;
  if (node === workspace_id || (typeof node === 'string' && node.startsWith('workspace_'))) {
    const ws = await getWorkspace(store, project_id, node);
    id = ws.media_style || (await getProject(store, project_id)).default_media_style || null;
    if (!id) id = await ensureStyleNode(store, project_id, node);
  }
  const row = id ? await store.get('sa_nodes', { project_id, id }) : null;
  if (row?.kind !== 'media_style') fail('NO_STYLE_NODE');
  return id;
}

/**
 * MW → SA link_media. The node may be a graph node, a time point, a workspace (audio) or the project (cover).
 * Idempotent on link_id (Morpheus re-delivers held links after an outage). Returns {ok, node, media_id, snap_back, stale}.
 */
export async function linkMedia(store, { project_id, link_id = null, node, media_id, role, workspace_id = null, time_point = null, rebase = false, slot = null }) {
  if (!MEDIA_ID_RE.test(String(media_id || ''))) fail('INVALID_MEDIA_ID');
  if (slot !== null && !(typeof slot === 'string' && slot.length <= 60 && SLOT_RE.test(slot))) fail('INVALID_SLOT');
  if (!MEDIA_ROLES.includes(role)) fail('INVALID_ROLE');
  if (role === 'style_ref') node = await styleNodeOf(store, project_id, node, workspace_id);
  if (link_id !== null && !LINK_ID_RE.test(String(link_id))) fail('INVALID_LINK_ID');
  if (typeof rebase !== 'boolean') fail('INVALID_REBASE');
  if (workspace_id !== null) await getWorkspace(store, project_id, workspace_id);
  if (time_point !== null && !(isTimePoint(time_point) && await store.get('sa_time_points', { project_id, id: time_point }))) fail('NO_SUCH_TIME_POINT');

  // where the link lives in core
  let target;
  if (isTimePoint(node)) target = { table: 'sa_time_points', row: await store.get('sa_time_points', { project_id, id: node }) };
  else if (node === project_id) target = { table: 'sa_projects', row: await store.get('sa_projects', { id: project_id }) };
  else if (node === workspace_id || (typeof node === 'string' && node.startsWith('workspace_'))) target = { table: 'sa_workspaces', row: await store.get('sa_workspaces', { project_id, id: node }) };
  else target = { table: 'sa_nodes', row: typeof node === 'string' ? await store.get('sa_nodes', { project_id, id: node }) : null };
  if (!target.row) fail('NO_SUCH_NODE');

  if (target.table === 'sa_nodes') slot ??= locationSlot(target.row, role);
  if (target.table === 'sa_nodes' && LOCATION_SLOTS.includes(slot) && (role === 'icon') !== (slot === 'location_icon')) fail('SLOT_ROLE_MISMATCH');
  if (role === 'style_ref' && target.table === 'sa_nodes' && target.row.kind === 'media_style') {
    const proj = await getProject(store, project_id);
    if (!proj.default_media_style) await store.update('sa_projects', { id: project_id }, { default_media_style: node });
  }
  const at = new Date().toISOString();
  const link = { link_id, node, media_id, role, ...(slot ? { slot } : {}), workspace_id, time_point, rebase, at, stale: false };
  const result = { ok: true, node, resolved_node: node, media_id, snap_back: null, stale: [] };
  if (target.table === 'sa_projects') {
    // the project cover (2:3) hangs on the project node
    if (role === 'cover') await store.update('sa_projects', { id: project_id }, { cover_media_id: media_id });
  } else if (target.table === 'sa_workspaces') {
    workspace_id ??= node;   // workspace media (audio track): the pointer below is the link
  } else {
    // a rebase replaces the same role + slot; a style reference replaces the node's previous one (one current style per node)
    const replaces = l => !l.superseded && ((rebase && target.table === 'sa_nodes' && l.role === role && (l.slot || null) === (slot || null)) || (role === 'style_ref' && l.role === 'style_ref'));
    const same = link_id ? (target.row.media || []).find(l => l.link_id === link_id) : null;
    if (same) {
      // The same link handed again is the person choosing that picture again (Morpheus Wire makes it current: newest request wins): a
      // stale one is current again, and a replaced one is current again and replaces the others of its role, as a new link would.
      if (same.stale || same.superseded) {
        // It moves to the end: the links stay in the order they were chosen.
        const others = target.row.media.filter(l => l !== same).map(l => (same.superseded && replaces(l) ? { ...l, superseded: true } : l));
        // Handed again as the base, it becomes the base (a re-hand never drops it back), so its own words no longer make it stale.
        await store.update(target.table, { project_id, id: target.row.id }, { media: [...others, { ...same, rebase: Boolean(same.rebase || rebase), stale: false, stale_reason: null, superseded: false, at }] });
        return { ok: true, duplicate: true, refreshed: true, node, resolved_node: node, media_id, snap_back: null, stale: [] };
      }
      const patch = { ...(rebase && !same.rebase ? { rebase: true } : {}), ...(slot && same.slot !== slot ? { slot } : {}) };
      if (Object.keys(patch).length) await store.update(target.table, { project_id, id: target.row.id }, { media: target.row.media.map(l => (l === same ? { ...l, ...patch } : l)) });
      if (patch.slot) await fillSheet(store, project_id, target, slot, media_id, same.stale);
      return { ok: true, duplicate: true, node, resolved_node: node, media_id, snap_back: null, stale: [] };
    }
    const older = (target.row.media || []).map(l => (replaces(l) ? { ...l, superseded: true } : l));
    await store.update(target.table, { project_id, id: target.row.id }, { media: [...older, link] });
    await fillSheet(store, project_id, target, slot, media_id, false);
  }

  // snap-back (rule 2): a frame / board / clip / comic page also links to its original time point
  if (time_point && TIME_POINT_ROLES.includes(role) && node !== time_point) {
    const tp = await store.get('sa_time_points', { project_id, id: time_point });
    if (!(tp.media || []).some(l => l.link_id && l.link_id === link_id)) await store.update('sa_time_points', { project_id, id: time_point }, { media: [...tp.media || [], link] });
    result.snap_back = time_point;
  }

  // the workspace keeps a pointer only (truth stays in core)
  if (workspace_id) {
    const ws = await getWorkspace(store, project_id, workspace_id);
    const pointer = [node, slot || role, time_point].filter(Boolean).join(':');
    await store.update('sa_workspaces', { project_id, id: workspace_id }, { media: { ...ws.media, [pointer]: media_id } });
  }

  if (target.table === 'sa_nodes') {
    if (rebase) {
      // new base: the node's other media and everything born from it were made from the old base
      const why = `rebase: new base ${media_id}`;
      await markMediaStale(store, project_id, [node], `${node}: ${why}`, { keep: l => l.media_id === media_id });
      result.stale = await propagateStale(store, project_id, node, why);
      await clearStale(store, project_id, node);
    } else {
      // a rebuild on the current base: when nothing of this node is stale any more, the node is no longer stale
      const fresh = await store.get('sa_nodes', { project_id, id: node });
      if (fresh.stale && !currentLinks(fresh.media).some(l => l.stale)) await clearStale(store, project_id, node);
    }
  }
  return result;
}

// The sheet's front piece landing on a cast member fills its sheet field (a skip the person chose is kept).
async function fillSheet(store, project_id, target, slot, media_id, stale) {
  if (stale || target.table !== 'sa_nodes' || slot !== 'cast_turnaround_front') return;
  const n = await store.get('sa_nodes', { project_id, id: target.row.id });
  if (n?.kind !== 'characters' || n.fields?.sheet === SHEET_SKIP) return;
  await store.update('sa_nodes', { project_id, id: n.id }, { fields: { ...(n.fields || {}), sheet: media_id } });
}

// a location's top-level place: sublocations stay on their parent's board (rule 16)
/** The place a board shows: the closest room that matters, else the top-level place. */
export function boardPlace(id, byId) {
  const seen = new Set();
  while (id && byId.get(id)?.fields?.parent && byId.get(id)?.fields?.room_matters !== true && !seen.has(id)) { seen.add(id); id = byId.get(id).fields.parent; }
  return id;
}

export function topLocation(id, byId) {
  const seen = new Set();
  while (id && byId.get(id)?.fields?.parent && !seen.has(id)) { seen.add(id); id = byId.get(id).fields.parent; }
  return id;
}

/**
 * Boards: consecutive workspace time points (default cover DEFAULT_BOARD_FRAMES, never more than MAX_BOARD_FRAMES), split at a location change
 * (one location per board, rule 16) or an arrangement pick boundary. A pick is never split by place; a pick longer than MAX_BOARD_FRAMES is split by length.
 * A time point with no location stays with the board before it. Returns [[time point ids], ...].
 */
export function boardsOf(order, timePoints, locations, arrangement = null, nodes = []) {
  const tp = new Map(timePoints.map(t => [t.id, t])), loc = new Map(locations.map(n => [n.id, n]));
  const pickOfTp = new Map();
  if (Array.isArray(arrangement?.picks)) {
    for (const [idx, p] of arrangement.picks.entries()) {
      const pid = p?.pick_id || `pick_${idx + 1}`;
      for (const id of p?.time_points || []) if (!pickOfTp.has(id)) pickOfTp.set(id, pid);
    }
  }
  const boards = [];
  const splitOnWardrobe = Boolean(arrangement?.split_on_wardrobe);
  const wardrobeNodes = splitOnWardrobe && Array.isArray(nodes) ? nodes.filter(n => n?.kind === 'wardrobe') : [];
  const outfitSigAt = id => { if (!wardrobeNodes.length) return null; const a = wardrobeNodes.filter(w => (w.time_points || []).includes(id)).map(w => w.id).sort(); return a.length ? a.join('|') : null; };
  let cur = [], curPlace = null, curPickId = null, curOutfitSig = null;
  for (const id of order) {
    const place = topLocation(tp.get(id)?.location || null, loc);
    const pickId = pickOfTp.get(id) || null, outfitSig = outfitSigAt(id);
    // Inside one pick the place does not split: the person confirmed that pick as one board, and its story_map candidate reads the resolved place, not each time point's stored one.
    const samePick = Boolean(pickId && pickId === curPickId);
    if (cur.length && (cur.length === MAX_BOARD_FRAMES || (!samePick && cur.length === DEFAULT_BOARD_FRAMES) || (!samePick && place && curPlace && place !== curPlace) || (splitOnWardrobe && !samePick && outfitSig && curOutfitSig && outfitSig !== curOutfitSig) || (pickId && curPickId && pickId !== curPickId))) {
      boards.push(cur);
      cur = [];
      curPlace = null;
      curPickId = null;
      curOutfitSig = null;
    }
    cur.push(id);
    curPlace = place || curPlace;
    curPickId = pickId || curPickId;
    curOutfitSig = outfitSig || curOutfitSig;
  }
  if (cur.length) boards.push(cur);
  return boards;
}

// A whole sheet's slot (never one of its crops, cast_turnaround_<piece>) or its label: "turnaround", "character sheet".
const TURNAROUND = /(?:^|\s)(?:cast_turnaround|turnaround_sheet)(?:\s|$)|\bturnaround\b(?!_)|\bcharacter sheet\b/i;
const OUTPUT_SLOT = { film: 'clip', trailer: 'clip', social: 'clip', music_video: 'clip', comic: 'comic_page', product_showcase: 'clip', custom: 'clip' };
const has = (links, roles, ws, tp = undefined) => links.some(l => roles.includes(l.role) && (!l.workspace_id || l.workspace_id === ws) && (tp === undefined || !l.time_point || l.time_point === tp));

/** The canonical nodes on a workspace's time points, and those time points: where a rebuild looks for work an older process made. */
export async function workspaceNodes(store, project_id, workspace_id) {
  const ws = await getWorkspace(store, project_id, workspace_id);
  const inWs = new Set(ws.time_points);
  const [rawNodes, rawTps, edges] = await Promise.all([store.list('sa_nodes', { project_id }, { order: 'id.asc' }), store.list('sa_time_points', { project_id }), store.list('sa_edges', { project_id })]);
  const { nodes, timePoints } = foldSameAs(rawNodes, rawTps, edges);
  const byId = new Map(nodes.map(n => [n.id, n]));
  const present = new Set();
  for (const t of timePoints.filter(x => inWs.has(x.id))) for (const id of [t.location, ...(t.cast || []), ...(t.props || [])]) if (id && byId.has(id)) present.add(id);
  for (const id of placesOfRooms(present, byId)) present.add(id);
  return { nodes: [...present], time_points: ws.time_points };
}

/**
 * SA → MW required_media(workspace_id) → [{node, slot, kind, time_point?, time_points?}]: every slot the workspace
 * needs and lacks. Uploads and promoted media fill a slot when their role matches, except a character: it is done only by its
 * turnaround sheet (the sheet's front crop, a role sheet link, or a reference marked as a turnaround), never by a plain portrait.
 * Scoped to the workspace: only nodes that appear on its time points; boards in its own running order.
 * Slots are Morpheus route names: references, then storyboards, then the output (clip or comic_page) per board.
 */
export async function requiredMedia(store, project_id, workspace_id) {
  const ws = await getWorkspace(store, project_id, workspace_id);
  const inWs = new Set(ws.time_points);
  const [rawNodes, rawTps, edges, allWorkspaces, project] = await Promise.all([
    store.list('sa_nodes', { project_id }, { order: 'id.asc' }),
    store.list('sa_time_points', { project_id }),
    store.list('sa_edges', { project_id }),
    store.list('sa_workspaces', { project_id }),
    getProject(store, project_id),
  ]);
  const wsById = new Map((allWorkspaces || []).map(w => [w.id, w]));
  const defaultStyle = project?.default_media_style ?? null;
  const targetStyle = ws.media_style || defaultStyle;
  const inStylePool = l => {
    if (!l.workspace_id || l.workspace_id === workspace_id) return true;
    const otherWs = wsById.get(l.workspace_id);
    if (!otherWs) return false;
    const otherStyle = otherWs.media_style || defaultStyle;
    return !targetStyle || !otherStyle || otherStyle === targetStyle;
  };
  const has = (links, roles, tp = undefined) =>
    links.some(l => roles.includes(l.role) && inStylePool(l) && (tp === undefined || !l.time_point || l.time_point === tp));
  // one item per same_as group (same-as.mjs): a place written twice is made once, on its canonical node
  const { nodes, timePoints: tps, canonOf } = foldSameAs(rawNodes, rawTps, edges);
  const byId = new Map(nodes.map(n => [n.id, n]));
  // One sheet per person. WP1 (spec 2026-11-09): only a STORED same_as makes two character nodes one person (foldSameAs above); a
  // character-to-character born_from edge no longer folds here. aliasOf stays empty so rootOf is the identity: kept for the callers below.
  const isCast = id => byId.get(id)?.kind === 'characters';
  const order = new Map(nodes.map((n, i) => [n.id, i]));
  const aliasOf = new Map();
  const rootOf = id => {
    const path = [], at = new Map();
    let cur = id;
    while (cur !== undefined && !at.has(cur)) { at.set(cur, path.length); path.push(cur); cur = aliasOf.get(cur); }
    if (cur === undefined) return path[path.length - 1];
    return path.slice(at.get(cur)).reduce((a, b) => (order.get(b) < order.get(a) ? b : a));
  };
  const tpById = new Map(tps.map(t => [t.id, t]));
  const stagedVisible = new Set();
  for (const n of nodes) {
    if (n.kind !== 'information' || !n.id.startsWith('information_scene_staging_') || !n.fields?.staging) continue;
    for (const [tpId, st] of Object.entries(n.fields.staging)) {
      if (!inWs.has(tpId) || !st || typeof st !== 'object') continue;
      for (const v of (Array.isArray(st.visible_cast) ? st.visible_cast : [])) {
        if (v?.id) stagedVisible.add(canonOf(v.id));
      }
    }
  }
  const present = new Set();
  // A place, person or prop is here where a time point names it or the staging shows it. Its own time points also hold every moment it was only talked about.
  for (const n of nodes) {
    if (['locations', 'characters', 'props'].includes(n.kind)) continue;
    if ((n.time_points || []).some(t => inWs.has(t))) present.add(n.id);
  }
  for (const id of stagedVisible) if (byId.has(id)) present.add(id);
  for (const t of tps.filter(x => inWs.has(x.id))) for (const id of [t.location, ...(t.cast || []), ...(t.props || [])]) if (id && byId.has(id)) present.add(id);
  // A room gets no item of its own and reuses its top-level place's pictures, so a room on the workspace brings that place.
  for (const id of placesOfRooms(present, byId)) present.add(id);
  // Nik 2026-10-30: one image per cast, one per location, one per prop. An age variant on the workspace brings its base identity, whose one sheet covers it
  // Nik 2026-10-30: one sheet per person; a born_from alias folds into its root. An alias on the workspace brings its root identity
  for (const id of [...present]) {
    if (!isCast(id)) continue;
    const base = byId.get(id).fields?.identity_of;
    present.add(rootOf(isCast(base) ? base : id));
  }
  // WP1: a same_body persona's sheet is chained from its performer's sheet, so a same_body persona on the workspace brings its performer
  for (const id of [...present]) {
    const p = isCast(id) ? personaOf(byId.get(id), canonOf) : null;
    if (p?.physical === 'same_body' && isCast(p.performer)) present.add(rootOf(p.performer));
  }

  const items = [];
  const need = (n, slot, roles, extra = {}) => { if (!has(currentLinks(n.media), roles)) items.push({ node: n.id, slot, kind: 'reference', ...extra }); };
  // i3 §4.2 (Morpheus Wire look reuse): a state item carries its identity (of_node), its differences, its time points and whether it
  // has media already, plus `states`: EVERY confirmed, not-dropped state of that identity (id, differences, has_media), so a twin
  // that already has media can be found even though it is not itself an item. Morpheus Wire groups by of_node (waves.js reuseStates).
  const activeWardrobeOf = (s, base) => {
    if (base?.kind !== 'characters') return null;
    if (typeof s.fields?.wardrobe_node === 'string' && byId.get(s.fields.wardrobe_node)?.kind === 'wardrobe') return byId.get(s.fields.wardrobe_node);
    const sTps = new Set(s.time_points || []);
    if (!sTps.size) return null;
    const ownerIds = new Set([base.id, ...(base.same_as_members || [])]);
    return nodes.find(w => w.kind === 'wardrobe' && (Array.isArray(w.fields?.worn_by) ? w.fields.worn_by : (typeof w.fields?.worn_by === 'string' ? [w.fields.worn_by] : [])).some(id => ownerIds.has(rootOf(isCast(byId.get(id)?.fields?.identity_of) ? byId.get(id).fields.identity_of : id)) || ownerIds.has(id)) && (w.time_points || []).some(t => sTps.has(t))) ?? null;
  };
  const stateFields = (s, base) => { const activeWardrobe = activeWardrobeOf(s, base); return ({ of_node: base.id, ...(activeWardrobe ? { parent: activeWardrobe.id, wardrobe_node: activeWardrobe.id } : {}), differences: s.fields?.differences ?? null, time_points: s.time_points || [],
    has_media: has(currentLinks(s.media), ['state', 'reference']), states: nodes.filter(t => stateConfirmed(t) && t.fields?.of_node === base.id)
      .map(t => ({ id: t.id, differences: t.fields?.differences ?? null, has_media: has(currentLinks(t.media), ['state', 'reference']) })) }); };
  // a location step is filled only by a link of that very slot (one draft never fills the final; Morpheus Wire links location_final under slot location_topdown)
  const needSlot = (n, slot) => {
    const matchSlot = l => l.slot === slot || (slot === 'location_final' && l.slot === 'location_topdown');
    if (!currentLinks(n.media).some(l => matchSlot(l) && inStylePool(l))) items.push({ node: n.id, slot, kind: 'reference' });
  };
  // A prop (MEDIA_LOCKED §5): one base (slot prop_base, route prop_base) while it has no image; ONE state grid (slot prop_grid,
  // route prop_grid) over the base and every CONFIRMED, not-dropped state, required only while a confirmed state has no cell
  // image. Never prop_mode: a prop state is a cell of its grid. states = the ordered state ids, n = how many states (the base is cell 1).
  const propItems = n => {
    if (!currentLinks(n.media).some(l => (l.slot === 'prop_base' || l.role === 'icon') && inStylePool(l)))
      items.push({ node: n.id, slot: 'prop_base', kind: 'reference', route: 'prop_base' });
    const confirmed = nodes.filter(s => stateConfirmed(s) && s.fields?.of_node === n.id);
    if (confirmed.some(s => !has(currentLinks(s.media), ['state', 'reference'])))
      items.push({ node: n.id, slot: 'prop_grid', kind: 'reference', route: 'prop_grid', states: confirmed.map(s => s.id), n: confirmed.length });
  };
  for (const n of nodes.filter(x => present.has(x.id))) {
    if (n.kind === 'characters') {
      // Nik 2026-10-30: one image per cast, one per location, one per prop. An age variant (identity_of another character) gets no item of its own
      if (byId.get(n.fields?.identity_of)?.kind === 'characters') continue;
      // Nik 2026-10-30: one sheet per person; a born_from alias folds into its root. Only the root asks; an alias's own sheet never fills the root's
      if (rootOf(n.id) !== n.id) continue;
      // Done only once its turnaround sheet is made: the sheet's FRONT crop (slot cast_turnaround_front, Morpheus Wire's dissect) or a
      // whole sheet. A plain portrait (a person's photo or a picked picture) is the sheet's source, image 3, not the sheet (EJ 2026-10-26).
      // A whole finished sheet the person linked counts too: role sheet, or a reference whose slot or label names it a turnaround.
      // The sheet field decides first: a sheet made or a skip the person chose (castSheet); then the links, for sheets made before it.
      const sheetDone = Boolean(castSheet(n)) || currentLinks(n.media).some(l => (l.slot === 'cast_turnaround_front' || l.role === 'sheet' || (l.role === 'reference' && TURNAROUND.test(`${l.slot ?? ''} ${l.label ?? ''}`)))
        && inStylePool(l));
      // WP1 persona: same_body (costume, disguise) = its own sheet generated FROM the performer's sheet (parent, chain); transformed =
      // an independent sheet (a different face and body on screen), which only names its performer.
      const persona = personaOf(n, canonOf);
      const personaExtra = !persona || !isCast(persona.performer) ? {} : persona.physical === 'same_body'
        ? { parent: rootOf(persona.performer), chain: 'same_body', performer: persona.performer }
        : { performer: persona.performer, ...(persona.physical ? { physical: persona.physical } : {}) };
      if (!sheetDone) items.push({ node: n.id, slot: 'cast_turnaround', kind: 'reference', ...personaExtra });
    }
    else if (n.kind === 'props') propItems(n);
    else if (n.kind === 'wardrobe') {
      const hasLook = Boolean((typeof n.fields?.appearance === 'string' && n.fields.appearance.trim()) || (typeof n.description === 'string' && n.description.trim()));
      const wornBy = Array.isArray(n.fields?.worn_by) ? n.fields.worn_by : (typeof n.fields?.worn_by === 'string' ? [n.fields.worn_by] : []);
      const wearer = wornBy.find(id => isCast(id));
      const wearerRoot = wearer ? rootOf(isCast(byId.get(wearer)?.fields?.identity_of) ? byId.get(wearer).fields.identity_of : wearer) : null;
      // Nik 2026-11-06: every outfit gets its own state reference, the main outfit (the one on the turnaround sheet) included:
      // an edit of the wearer's identity sheet that changes only the outfit, made once that sheet exists (parent).
      if (hasLook && wearerRoot && present.has(wearerRoot)) need(n, 'wardrobe', ['state', 'reference', 'sheet'], { route: 'wardrobe', parent: wearerRoot });
    }
    else if (n.kind === 'locations' && n.fields?.parent) {
      // Nik 2026-11-03: a room where story happens gets its own top-down and sheet, like a place. Other rooms reuse their building's.
      if (n.fields?.room_matters === true) for (const slot of LOCATION_SLOTS) needSlot(n, slot);
    }
    else if (n.kind === 'locations') {
      // 3 generations (04): top-down draft → eye-level icon → final top-down
      for (const slot of LOCATION_SLOTS) needSlot(n, slot);
    } else if (n.kind === STATE_KIND) {
      // only a state the person confirmed is generated; a suggested or dropped state is never queued
      if (!stateConfirmed(n)) continue;
      const base = byId.get(n.fields?.of_node);
      // a prop state has no slot of its own: it is a cell of its prop's grid (propItems)
      const slot = { characters: 'cast_state', locations: 'location_state', wardrobe: 'wardrobe' }[base?.kind];
      if (slot) need(n, slot, ['state', 'reference'], stateFields(n, base));
    }
  }
  const tpRow = new Map(tps.map(t => [t.id, t]));
  const locNodes = nodes.filter(n => n.kind === 'locations');
  const boards = boardsOf(ws.time_points, tps, locNodes, ws.arrangement ?? null, nodes);
  const boardsByWs = new Map();
  const getWsBoards = wId => {
    if (!wId) return null;
    if (boardsByWs.has(wId)) return boardsByWs.get(wId);
    const other = wsById.get(wId);
    const list = other ? boardsOf(other.time_points || [], tps, locNodes, other.arrangement ?? null, nodes) : [];
    boardsByWs.set(wId, list);
    return list;
  };
  const sameBoardTps = (a, b) => Array.isArray(a) && Array.isArray(b) && a.length === b.length && a.every((v, idx) => v === b[idx]);
  const hasBoardOutput = (links, slot, board) => {
    const first = board[0];
    return links.some(l => {
      if (l.role !== slot || !inStylePool(l)) return false;
      if (l.time_point && l.time_point !== first) return false;
      if (!l.workspace_id || l.workspace_id === workspace_id) return true;
      const otherBoards = getWsBoards(l.workspace_id) || [];
      return otherBoards.some(ob => sameBoardTps(ob, board));
    });
  };
  for (const board of boards) {
    const first = board[0];
    const framed = board.every(id => has(currentLinks(tpRow.get(id)?.media), ['frame', 'board'], id));
    if (!framed) items.push({ node: first, slot: 'storyboard', kind: 'board', time_point: first, time_points: board });
    const slot = OUTPUT_SLOT[ws.output];
    if (!hasBoardOutput(currentLinks(tpRow.get(first)?.media), slot, board)) {
      const pick = Array.isArray(ws.arrangement?.picks)
        ? ws.arrangement.picks.find(p => Array.isArray(p?.time_points) && p.time_points.some(id => board.includes(id))) ?? null
        : null;
      const duration_seconds = Number(pick?.duration_seconds) > 0
        ? Number(pick.duration_seconds)
        : (Number(ws.arrangement?.target_seconds) > 0 && boards.length > 0
          ? Math.max(4, Math.min(30, Math.round(Number(ws.arrangement.target_seconds) / boards.length)))
          : null);
      items.push({ node: first, slot, kind: ws.output === 'comic' ? 'comic_page' : 'clip', time_point: first, time_points: board, ...(duration_seconds && ws.output !== 'comic' ? { duration_seconds } : {}), ...(pick ? { pick } : {}) });
    }
  }
  return items;
}

/**
 * MW → SA frame_flag {project_id, workspace_id, time_point, value}. The FRAME REVIEW decision is recorded on the
 * time point for that workspace. regenerate / edit raises a frame_review flag (FRAME REVIEW → raise_flag);
 * keep resolves the open frame_review flags of that time point.
 */
export async function frameFlag(store, { project_id, workspace_id, time_point, value }) {
  if (!FRAME_VALUES.includes(value)) fail('INVALID_FRAME_VALUE');
  const ws = await getWorkspace(store, project_id, workspace_id);
  const tp = isTimePoint(time_point) ? await store.get('sa_time_points', { project_id, id: time_point }) : null;
  if (!tp) fail('NO_SUCH_TIME_POINT');
  if (!ws.time_points.includes(time_point)) fail('TIME_POINT_NOT_IN_WORKSPACE');
  const at = new Date().toISOString();
  await store.update('sa_time_points', { project_id, id: time_point }, { frame_review: { ...tp.frame_review, [workspace_id]: { value, at } } });
  if (value === 'keep') {
    for (const f of await store.list('sa_flags', { project_id, status: 'open', kind: 'frame_review', node: time_point }))
      await store.update('sa_flags', { project_id, id: f.id }, { status: 'resolved', resolved_at: at }, { status: 'open' });
    return { ok: true, time_point, value, flag_id: null };
  }
  const flag = await raiseFlag(store, { project_id, kind: 'frame_review', node: time_point,
    message: `Frame review in ${workspace_id}: ${time_point} marked ${value === 'regenerate' ? 'to regenerate' : 'to edit'}.` });
  return { ok: true, time_point, value, flag_id: flag.id };
}

/**
 * The REBASE FORM for a workspace: one row per changed node whose change made something here stale
 * (old → new version, what it touches). Answers go to Morpheus as rebase_choices.
 */
export async function rebaseForm(store, project_id, workspace_id) {
  const items = await staleSet(store, project_id, workspace_id);
  const changed = new Map();
  for (const it of items) {
    const from = String(it.reason || '').split(':')[0] || it.node;
    if (!changed.has(from)) changed.set(from, { node: from, touches: [] });
    changed.get(from).touches.push({ node: it.node, media_id: it.media_id });
  }
  const rows = [];
  for (const c of changed.values()) {
    const n = await store.get('sa_nodes', { project_id, id: c.node });
    rows.push({ node: c.node, name: n?.name ?? null, version: n?.version ?? null, previous_version: n?.version > 1 ? n.version - 1 : null, touches: c.touches });
  }
  return { form: 'rebase_form', workspace_id, choices: ['rebase', 'edit_only', 'keep_old'], changed: rows,
    how: 'Per changed node: rebase (rebuild everything stale from it), edit_only (keep the edit, rebuild nothing downstream), keep_old (the previous version is current again).' };
}
