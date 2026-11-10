// FRAME MANIFEST (WP2 producer side, spec 2026-11-09): one structured visibility contract per time point, instead of the staging
// line flattened to text. Who is in the picture (and who plays them), what they wear, their states, where they stand, which props
// are seen, who is present but not seen, the place and the camera. Read only, except the agent edit through the time point form.
//
//   { time_point, place: {node, room}, camera: {shot, angle, pose}, visible: [{node, performer, wardrobe, states, screen_position,
//     facing, posture, coverage, occluded, speaking}], props_visible: [...], present_not_visible: [...], source }
//
// source: 'agent' or 'spatial' when one is stored on the time point (sa_time_points.frame_manifest, written by the time point form
// or a spatial render); else 'staging' (the build's per-frame staging); else 'time_point' (only the cast list is known, positions
// null). A stored manifest replaces the derived one for that frame; clearing it (frame_manifest: null) goes back to the staging.
import { foldSameAs, personaOf } from './same-as.mjs';
// same rule as states.mjs stateConfirmed (kept local: time_points.mjs imports this module, states.mjs would close an import cycle)
const stateConfirmed = n => n?.kind === 'state' && n.fields?.confirmed === true && n.fields?.dropped !== true;

const asIds = v => (Array.isArray(v) ? v : typeof v === 'string' && v ? [v] : []).filter(x => typeof x === 'string');
const clean = v => (typeof v === 'string' && v.trim() ? v.trim() : null);
export const MANIFEST_SOURCES = Object.freeze(['staging', 'spatial', 'agent', 'time_point']);
const VISIBLE_KEYS = ['node', 'performer', 'wardrobe', 'states', 'screen_position', 'facing', 'posture', 'coverage', 'occluded', 'speaking'];

/** The staging of every time point: information nodes' fields.staging[tp] (the build's per-board staging nodes). */
export const stagingIndex = nodes => new Map(nodes.filter(n => n.fields?.staging && typeof n.fields.staging === 'object').flatMap(n => Object.entries(n.fields.staging)));

/**
 * The manifest of one time point row. nodes: folded nodes (foldSameAs), canonOf from the same fold, staging: stagingIndex(nodes).
 */
export function frameManifest(t, { nodes, byId = new Map(nodes.map(n => [n.id, n])), canonOf = x => x, staging = stagingIndex(nodes) }) {
  if (!t) return null;
  const stored = t.frame_manifest && typeof t.frame_manifest === 'object' && Array.isArray(t.frame_manifest.visible) ? t.frame_manifest : null;
  // a stored manifest (agent or spatial) is returned as stored, except that a visible person with no performer given gets the one
  // the graph's persona_of states, so a reveal frame still knows who is behind the persona
  if (stored) {
    const visible = stored.visible.map(v => (v && typeof v.node === 'string' && v.performer == null ? { ...v, performer: personaOf(byId.get(canonOf(v.node)), canonOf)?.performer ?? null } : v));
    return { ...stored, visible, time_point: t.id, source: MANIFEST_SOURCES.includes(stored.source) ? stored.source : 'agent' };
  }
  const st = staging.get(t.id) && typeof staging.get(t.id) === 'object' ? staging.get(t.id) : null;
  const statesAt = id => nodes.filter(s => s.kind === 'state' && stateConfirmed(s) && canonOf(s.fields?.of_node) === id && (s.time_points || []).includes(t.id)).map(s => s.id);
  const outfitAt = id => nodes.find(w => w.kind === 'wardrobe' && asIds(w.fields?.worn_by).some(x => canonOf(x) === id) && (w.time_points || []).includes(t.id))?.id ?? null;
  const performerOf = id => personaOf(byId.get(id), canonOf)?.performer ?? null;
  const loc = canonOf(st?.place && byId.get(canonOf(st.place))?.kind === 'locations' ? st.place : t.location) || null;
  const parent = loc ? byId.get(loc)?.fields?.parent : null;
  const place = loc ? (parent && byId.has(canonOf(parent)) ? { node: canonOf(parent), room: loc } : { node: loc, room: null }) : { node: null, room: null };
  const cast = asIds(t.cast).map(canonOf).filter(id => byId.get(id)?.kind === 'characters');
  let visible;
  if (st && Array.isArray(st.visible_cast)) {
    visible = st.visible_cast.filter(v => v && typeof v.id === 'string').map(v => {
      const id = canonOf(v.id), wear = typeof v.wearing === 'string' && byId.get(canonOf(v.wearing))?.kind === 'wardrobe' ? canonOf(v.wearing) : outfitAt(id);
      return { node: id, performer: performerOf(id), wardrobe: wear, states: statesAt(id), screen_position: clean(v.screen_position), facing: clean(v.facing),
        posture: clean(v.posture), coverage: clean(v.coverage) ?? null, occluded: v.occluded ?? null, speaking: v.lip_sync === true };
    });
  } else {
    visible = cast.map(id => ({ node: id, performer: performerOf(id), wardrobe: outfitAt(id), states: statesAt(id), screen_position: null, facing: null, posture: null, coverage: null, occluded: null, speaking: null }));
  }
  const seen = new Set(visible.map(v => v.node));
  const referenced = asIds(st?.referenced_cast).map(canonOf);
  const present_not_visible = [...new Set([...cast, ...referenced])].filter(id => !seen.has(id) && byId.get(id)?.kind === 'characters');
  // props the staging names: by id, or by the name of a prop on this time point; a name that resolves to nothing stays a name
  const tpProps = asIds(t.props).map(canonOf).filter(id => byId.get(id)?.kind === 'props');
  const propOf = p => {
    if (typeof p !== 'string') return null;
    if (byId.get(canonOf(p))?.kind === 'props') return canonOf(p);
    const hit = tpProps.find(id => String(byId.get(id)?.name ?? '').toLowerCase() === p.trim().toLowerCase());
    return hit ?? { name: p };
  };
  const props_visible = st && Array.isArray(st.props) ? st.props.map(propOf).filter(Boolean) : tpProps;
  return { time_point: t.id, place, camera: { shot: clean(st?.shot), angle: clean(st?.angle), pose: null }, visible, props_visible, present_not_visible,
    // 'staging' only when the staging really says who is in the picture; a staging with no visible list knows no more than the cast list
    source: st && Array.isArray(st.visible_cast) ? 'staging' : 'time_point' };
}

/** The MCP read: manifests for one time point or a span (at most 12). */
export async function readFrameManifests(store, project_id, { time_point = null, from = null, to = null } = {}) {
  const [rawNodes, rawTps, edges] = await Promise.all([store.list('sa_nodes', { project_id }, { order: 'id.asc' }), store.list('sa_time_points', { project_id }, { order: 'order.asc' }), store.list('sa_edges', { project_id })]);
  const { nodes, timePoints, canonOf } = foldSameAs(rawNodes.filter(n => !n.fields?._retired), rawTps, edges);
  const byId = new Map(nodes.map(n => [n.id, n])), staging = stagingIndex(nodes);
  const raw = new Map(rawTps.map(t => [t.id, t]));
  const ordered = timePoints.sort((a, b) => (a.order ?? 0) - (b.order ?? 0));
  const a = time_point ?? from, b = time_point ?? to ?? from;
  const i = ordered.findIndex(t => t.id === a), j = ordered.findIndex(t => t.id === b);
  if (i < 0 || j < 0) throw new Error('NO_SUCH_TIME_POINT');
  const span = ordered.slice(Math.min(i, j), Math.max(i, j) + 1);
  if (span.length > 12) throw new Error('SPAN_TOO_LARGE: at most 12 time points per read');
  return { project_id, frame_manifests: span.map(t => frameManifest({ ...t, frame_manifest: raw.get(t.id)?.frame_manifest }, { nodes, byId, canonOf, staging })) };
}

/**
 * The agent edit (time point form field frame_manifest): the manifest is stored as given, structurally checked only: visible
 * entries need a node id of the graph (an entry that does not is kept as text in notes, never refused); unknown keys go to notes.
 * null clears the stored manifest. Returns {value, lines}.
 */
export function agentManifest(raw, graph, tp) {
  if (raw === null) return { value: null, lines: [] };
  const lines = [];
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return { value: undefined, lines: [`frame_manifest: ${JSON.stringify(raw)}`] };
  const known = id => typeof id === 'string' && graph.nodes.has(id);
  const visible = [];
  for (const v of Array.isArray(raw.visible) ? raw.visible : []) {
    if (!v || !known(v.node)) { lines.push(`frame_manifest visible (not a node): ${JSON.stringify(v)}`); continue; }
    const entry = Object.fromEntries(VISIBLE_KEYS.map(k => [k, v[k] ?? (k === 'states' ? [] : null)]));
    for (const k of Object.keys(v)) if (!VISIBLE_KEYS.includes(k)) lines.push(`frame_manifest visible ${v.node} ${k}: ${JSON.stringify(v[k])}`);
    visible.push(entry);
  }
  const ids = list => (Array.isArray(list) ? list : []).filter(x => (typeof x === 'string' ? known(x) || (lines.push(`frame_manifest: ${x} is not a node`), false) : x && typeof x === 'object'));
  const source = MANIFEST_SOURCES.includes(raw.source) && raw.source !== 'staging' && raw.source !== 'time_point' ? raw.source : 'agent';
  const value = {
    time_point: tp, place: raw.place && typeof raw.place === 'object' ? { node: raw.place.node ?? null, room: raw.place.room ?? null } : { node: null, room: null },
    camera: raw.camera && typeof raw.camera === 'object' ? { shot: raw.camera.shot ?? null, angle: raw.camera.angle ?? null, pose: raw.camera.pose ?? null } : { shot: null, angle: null, pose: null },
    visible, props_visible: ids(raw.props_visible), present_not_visible: ids(raw.present_not_visible), source, edited_at: new Date().toISOString(),
  };
  for (const k of Object.keys(raw)) if (!['time_point', 'place', 'camera', 'visible', 'props_visible', 'present_not_visible', 'source'].includes(k)) lines.push(`frame_manifest ${k}: ${JSON.stringify(raw[k])}`);
  return { value, lines };
}
