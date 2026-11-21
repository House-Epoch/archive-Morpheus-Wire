// WORKSPACES - file 12 WORKSPACE FORM: id workspace_<name> · name · output(film|trailer|social|comic|music_video) ·
// time_points[] · media_style. A workspace is ordered time point ids + output type + media style +
// media pointers; it scopes generate, cost and stale. Truth stays in core: deleting a workspace removes nothing from core.
// Lifecycle (03 §4): create (three answers: output, which moments in their own running order, media style) · select
// (one chat = one project + one active output) · reorder time points · set media style · delete. The style reference is
// NOT a workspace field: it is the current style_ref link on the workspace's media_style node (see styleReference).
import { workspaceId, isTimePoint } from './ids.mjs';
import { getProject } from './projects.mjs';
import { raiseFlag } from './flags.mjs';
import { currentLinks } from './stale.mjs';
import { READ_BUDGETS, fitBudget } from './budget.mjs';

// The one place the pick shape is written down (the arrangement field, the form and the INVALID_WORKSPACE problems quote it).
export const PICK_SHAPE = 'arrangement = {picks: [{time_points: [1 to 6 consecutive time point ids in one place], duration_seconds?, role?, beat?, pick_id?}], target_seconds?, narration_script?}; pick_id is built when left out';

export const WORKSPACE_OUTPUTS = Object.freeze(['film', 'trailer', 'social', 'comic', 'music_video', 'product_showcase', 'custom']);
export const MEDIA_ID_RE = /^media_[0-9a-f]{32}$/;   // Morpheus Wire mints media ids: media_<32 hex>
// Shape the person picks in conversation. Time points show it until they hold a frame (then the frame's real size wins).
export const ASPECT_RATIOS = Object.freeze(['16:9', '9:16', '1:1', '4:5', '2:3', '3:2', '21:9', '4:3', '3:4']);

export const WORKSPACE_FIELDS = Object.freeze({
  name: { type: 'text', required: true, description: 'What the person calls this output (Trailer, Episode one).' },
  output: { type: 'enum', enum: WORKSPACE_OUTPUTS, required: true, description: 'The kind of output this workspace makes.' },
  time_points: { type: 'ref[]', kinds: 'time_points', description: 'The moments it uses, in its own running order; empty = every time point in story order.' },
  media_style: { type: 'ref', kinds: ['media_style'], description: 'The L6 media style node for this output; empty = the core default. Its style reference image is linked on that node.' },
  aspect_ratio: { type: 'enum', enum: ASPECT_RATIOS, description: 'The shape of this output, chosen by the person in conversation (wide 16:9 film, tall 9:16 social, square 1:1...). Empty = 16:9.' },
  arrangement: { type: 'object', description: `Optional cut arrangement scoping picks and board splits on this workspace without touching the core story graph: ${PICK_SHAPE}.` },
  overrides: { type: 'object', description: 'Optional per-workspace overrides ({nodes: {[id]: {...}}, time_points: {[id]: {...}}}) layered over the core graph for this workspace only.' },
});

export const ARRANGEMENT_ROLES = Object.freeze(['hook', 'world', 'inciting', 'setup', 'turn', 'escalation', 'button', 'premise', 'feature', 'callout', 'hero', 'panel', 'page', 'chorus', 'verse', 'bridge', 'outro', 'custom']);

export function buildWorkspaceForm({ timePoints = null, mediaStyles = null, storyMap = null } = {}) {
  const fields = {};
  for (const [name, f] of Object.entries(WORKSPACE_FIELDS)) {
    const out = { ...f };
    if (name === 'time_points') { delete out.kinds; if (timePoints) out.options = timePoints; }
    if (name === 'media_style' && mediaStyles) out.options = mediaStyles;
    fields[name] = out;
  }
  return {
    form: 'workspace_form',
    fields,
    ...(storyMap ? {
      story_map: {
        spoiler_line: storyMap.spoiler_line,
        scenes: storyMap.scenes,
        board_candidates: storyMap.board_candidates,
        output_guides: storyMap.output_guides,
      },
    } : {}),
    how: 'One entry per workspace. Select time points in picks; one board holds 1 to 6 consecutive time points in one place (see story_map.board_candidates). To change one, give workspace (its id) and the fields to change. Code builds every id.',
  };
}

/**
 * The workspace form as the story_atom_workspace "form" action serves it to an agent: the same fields, with the long lists
 * (scenes, board candidates, time point ids) compact and paged to the cards budget (8K tokens; page.<list>.next_cursor).
 */
export function workspaceFormRead({ timePoints = [], mediaStyles = [], storyMap = null, cursor = {}, budget = READ_BUDGETS.cards } = {}) {
  const full = buildWorkspaceForm({ mediaStyles });
  full.fields.time_points.options_count = timePoints.length;
  const scenes = (storyMap?.scenes ?? []).map(s => ({ scene_id: s.scene_id, place: s.location_name ?? s.location ?? null,
    from: s.start_time_point, to: s.end_time_point }));
  const boards = (storyMap?.board_candidates ?? []).map(b => ({ board_id: b.board_id ?? b.candidate_id, ...(b.scene_id ? { scene_id: b.scene_id } : {}),
    time_points: b.time_points, ...(b.complete_beat ? { complete_beat: true } : {}), ...(b.past_spoiler_line ? { past_spoiler_line: true } : {}),
    ...(b.suggested_role ? { role: b.suggested_role } : {}) }));
  const base = { form: full.form, fields: full.fields,
    ...(storyMap?.spoiler_line ? { spoiler_line: { before_time_point: storyMap.spoiler_line.before_time_point ?? null, cutoff_index: storyMap.spoiler_line.cutoff_index ?? null } } : {}),
    how: 'One entry per workspace. Each board_candidates item is a ready pick. ' + PICK_SHAPE + '. To change one, give workspace (its id) and the fields to change. Lists are paged: pass cursor {<list>: page.<list>.next_cursor}.' };
  const { out } = fitBudget(base, [{ key: 'scenes', items: scenes }, { key: 'board_candidates', items: boards }, { key: 'time_point_options', items: timePoints }], budget, cursor);
  return out;
}

const fail = code => { throw new Error(code); };
const STYLE_REF_ON_NODE = 'style_ref is not a workspace field: link the picture with morpheus_link_node_media {node: <workspace id>, media_id, role: "style_ref"}; it is filed on the media style node this workspace uses';

async function checkFields(store, project_id, values) {
  const problems = [];
  if ('name' in values && (typeof values.name !== 'string' || !values.name.trim())) problems.push('name is required');
  if ('output' in values && !WORKSPACE_OUTPUTS.includes(values.output)) problems.push(`output must be one of ${WORKSPACE_OUTPUTS.join(', ')}`);
  let knownTps = null;
  const getKnownTps = async () => (knownTps ??= new Set((await store.list('sa_time_points', { project_id })).map(t => t.id)));
  if ('time_points' in values && values.time_points != null) {
    const tps = values.time_points;
    const known = await getKnownTps();
    if (!Array.isArray(tps) || !tps.every(t => isTimePoint(t) && known.has(t))) problems.push('time_points must list existing time points');
    else if (new Set(tps).size !== tps.length) problems.push('time_points must not repeat a time point');
  }
  if ('arrangement' in values && values.arrangement != null) {
    const arr = values.arrangement;
    if (typeof arr !== 'object' || Array.isArray(arr) || !Array.isArray(arr.picks) || !arr.picks.length) {
      problems.push(`arrangement must be an object with a non-empty picks list: ${PICK_SHAPE}`);
    } else {
      const known = await getKnownTps();
      const seen = new Set();
      for (const [i, p] of arr.picks.entries()) {
        if (!p || typeof p !== 'object' || typeof p.pick_id !== 'string' || !p.pick_id.trim()) problems.push(`arrangement.picks[${i}].pick_id is required`);
        if (p?.role != null && !ARRANGEMENT_ROLES.includes(p.role)) problems.push(`arrangement.picks[${i}].role must be one of ${ARRANGEMENT_ROLES.join(', ')}`);
        if (!Array.isArray(p?.time_points) || !p.time_points.length || !p.time_points.every(t => isTimePoint(t) && known.has(t))) {
          problems.push(`arrangement.picks[${i}].time_points must list existing time points`);
        } else {
          for (const t of p.time_points) {
            if (seen.has(t)) problems.push('arrangement picks must not repeat a time point');
            seen.add(t);
          }
        }
      }
    }
  }
  if (values.media_style != null && values.media_style !== '') {
    const n = await store.get('sa_nodes', { project_id, id: values.media_style });
    if (!n || n.kind !== 'media_style') problems.push('media_style must be an existing media_style node');
  }
  if ('style_ref' in values) problems.push(STYLE_REF_ON_NODE);
  if (values.aspect_ratio != null && values.aspect_ratio !== '' && !ASPECT_RATIOS.includes(values.aspect_ratio)) problems.push(`aspect_ratio must be one of ${ASPECT_RATIOS.join(', ')}`);
  for (const k of Object.keys(values)) if (!(k in WORKSPACE_FIELDS)) problems.push(k === 'id' ? 'id is built by code; leave it out' : `unknown field ${k}`);
  return problems;
}

const storyOrder = async (store, project_id) => (await store.list('sa_time_points', { project_id }, { order: 'order.asc' })).map(t => t.id);
const arrangementOrder = arrangement => Array.isArray(arrangement?.picks) ? arrangement.picks.flatMap(p => Array.isArray(p?.time_points) ? p.time_points : []) : [];

const STOP_WORDS = new Set([
  'the', 'and', 'for', 'with', 'from', 'that', 'this', 'into', 'over', 'under', 'their', 'they', 'them', 'her', 'his', 'she', 'him',
  'one', 'board', 'boards', 'scene', 'slice', 'moment', 'moments', 'time', 'point', 'points', 'trailer', 'film', 'cut', 'where', 'when',
  'what', 'who', 'how', 'does', 'not', 'are', 'was', 'were', 'has', 'have', 'had', 'only', 'just',
]);

function normalizeTpToken(v) {
  if (typeof v === 'number' && Number.isInteger(v) && v >= 0) return `time_point_${String(v).padStart(4, '0')}`;
  if (typeof v === 'string') {
    const s = v.trim();
    if (/^time_point_\d{4,}$/.test(s)) return s;
    const m = s.match(/^(?:time_point_|tp_)?(\d{1,5})$/i);
    if (m) return `time_point_${String(Number(m[1])).padStart(4, '0')}`;
  }
  return v;
}

async function sanitizeTimePointList(store, project_id, list) {
  if (!Array.isArray(list)) return [];
  const normalized = list.map(normalizeTpToken);
  if (!normalized.includes('time_point_0000')) return normalized;
  const known = new Set((await store.list('sa_time_points', { project_id })).map(t => t.id));
  if (known.has('time_point_0000')) return normalized;
  return normalized.filter(id => id !== 'time_point_0000');
}

export async function resolveBoardWindowFromText(store, project_id, rawText, count = 4) {
  const q = String(rawText || '').trim().toLowerCase();
  if (!q) return [];
  const tps = await store.list('sa_time_points', { project_id }, { order: 'order.asc' });
  if (!tps.length) return [];
  const allTokens = q.split(/[^a-z0-9']+/).filter(w => w.length >= 2);
  const sigWords = [...new Set(allTokens.filter(w => w.length >= 3 && !STOP_WORDS.has(w)))];
  const phrases3 = [];
  const phrases2 = [];
  for (let i = 0; i + 2 < allTokens.length; i++) phrases3.push(`${allTokens[i]} ${allTokens[i + 1]} ${allTokens[i + 2]}`);
  for (let i = 0; i + 1 < allTokens.length; i++) {
    if (!STOP_WORDS.has(allTokens[i]) || !STOP_WORDS.has(allTokens[i + 1])) phrases2.push(`${allTokens[i]} ${allTokens[i + 1]}`);
  }
  const tpCorpus = tps.map(t => {
    const dlg = Array.isArray(t.dialogue) ? t.dialogue.map(d => `${d?.speaker || ''} ${d?.line || ''}`).join(' ') : '';
    const raw = [t.text, t.action, dlg, ...(Array.isArray(t.cast) ? t.cast : []), t.location || ''].filter(Boolean).join(' ').toLowerCase();
    const norm = raw.replace(/[^a-z0-9'\s]+/g, ' ').replace(/\s+/g, ' ').trim();
    let singleScore = 0;
    for (const p of phrases3) if (norm.includes(p)) singleScore += 5;
    for (const p of phrases2) if (norm.includes(p)) singleScore += 2;
    for (const w of sigWords) if (norm.includes(w)) singleScore += 1;
    return { id: t.id, norm, singleScore };
  });
  const winSize = Math.min(Math.max(1, count), tpCorpus.length);
  let bestIds = [];
  let bestScore = 0;
  for (let i = 0; i + winSize <= tpCorpus.length; i++) {
    const slice = tpCorpus.slice(i, i + winSize);
    const joined = slice.map(s => s.norm).join(' ');
    let score = 0;
    if (q.length >= 12 && joined.includes(q.replace(/[^a-z0-9'\s]+/g, ' ').replace(/\s+/g, ' ').trim())) score += 20;
    for (const p of phrases3) if (joined.includes(p)) score += 6;
    for (const p of phrases2) if (joined.includes(p)) score += 3;
    for (const w of sigWords) if (joined.includes(w)) score += 2;
    if (slice[0].singleScore > 0) score += Math.min(6, slice[0].singleScore);
    if (score > bestScore) {
      bestScore = score;
      bestIds = slice.map(s => s.id);
    }
  }
  return bestScore >= 4 ? bestIds : [];
}

function buildPicksFromTimePoints(tps, beatText = '') {
  const picks = [];
  for (let i = 0; i < tps.length; i += 4) {
    const idx = picks.length;
    const role = idx === 0 ? 'hook' : i + 4 >= tps.length ? 'button' : 'turn';
    picks.push({
      pick_id: `pick_${idx + 1}`,
      board_index: idx + 1,
      role,
      ...(beatText ? { beat: String(beatText).slice(0, 240) } : {}),
      time_points: tps.slice(i, i + 4),
    });
  }
  return picks;
}

async function coerceArrangementInput(store, project_id, { arrangement, time_points, query } = {}) {
  if (arrangement && typeof arrangement === 'object' && !Array.isArray(arrangement) && Array.isArray(arrangement.picks) && arrangement.picks.length) {
    const cleanedPicks = [];
    for (const [i, p] of arrangement.picks.entries()) {
      if (!p || typeof p !== 'object') { cleanedPicks.push(p); continue; }
      const normTps = Array.isArray(p.time_points) ? await sanitizeTimePointList(store, project_id, p.time_points) : p.time_points;
      cleanedPicks.push({
        ...(p.pick_id === undefined && Array.isArray(normTps) && normTps.length ? { pick_id: `pick_${i + 1}` } : {}),
        ...p,
        ...(Array.isArray(normTps) ? { time_points: normTps } : {}),
      });
    }
    const flatTps = cleanedPicks.flatMap(p => Array.isArray(p?.time_points) ? p.time_points : []);
    if (flatTps.length) {
      const unchanged = arrangement.picks.every((p, i) => p?.pick_id === cleanedPicks[i]?.pick_id && JSON.stringify(p?.time_points) === JSON.stringify(cleanedPicks[i]?.time_points));
      return unchanged ? arrangement : { ...arrangement, picks: cleanedPicks };
    }
  }
  const rawTps = Array.isArray(time_points) && time_points.length
    ? time_points
    : Array.isArray(arrangement?.time_points) && arrangement.time_points.length
      ? arrangement.time_points
      : [];
  let resolvedTps = await sanitizeTimePointList(store, project_id, rawTps);
  const prose = [
    query,
    typeof arrangement === 'string' ? arrangement : '',
    arrangement?.description,
    arrangement?.scene_slice,
    arrangement?.beat,
    arrangement?.summary,
    arrangement?.query,
  ].find(s => typeof s === 'string' && s.trim());
  if (!resolvedTps.length && prose) {
    resolvedTps = await resolveBoardWindowFromText(store, project_id, prose, 4);
  }
  if (!resolvedTps.length) return arrangement;
  return {
    ...(arrangement && typeof arrangement === 'object' && !Array.isArray(arrangement) && Number.isFinite(arrangement.target_seconds)
      ? { target_seconds: arrangement.target_seconds }
      : {}),
    picks: buildPicksFromTimePoints(resolvedTps, prose || ''),
    ...(Array.isArray(arrangement?.narration_script) ? { narration_script: arrangement.narration_script } : {}),
  };
}

export async function withWorkspaceReadback(store, project_id, ws) {
  if (!ws || !Array.isArray(ws.time_points)) return ws;
  const allTps = await store.list('sa_time_points', { project_id }, { order: 'order.asc' });
  const byId = new Map(allTps.map(t => [t.id, t]));
  const sliceIds = ws.time_points.slice(0, 24);
  const time_point_readback = sliceIds.map(id => {
    const t = byId.get(id);
    if (!t) return { time_point: id };
    const dlg = Array.isArray(t.dialogue) ? t.dialogue.map(d => `${d?.speaker ? d.speaker + ': ' : ''}${d?.line || ''}`).filter(Boolean).join(' ') : '';
    return {
      time_point: t.id,
      order: t.order,
      ...(t.scene_id ? { scene_id: t.scene_id } : {}),
      location: t.location || null,
      cast: Array.isArray(t.cast) ? t.cast : [],
      text: t.text || [t.action, dlg].filter(Boolean).join(' ').trim(),
    };
  });
  return {
    ...ws,
    time_point_readback,
    readback: {
      stored_count: ws.time_points.length,
      first_moments: time_point_readback.slice(0, 8),
    },
  };
}

// first media style picked becomes the core default (03 §5)
async function adoptDefaultStyle(store, project_id, media_style) {
  if (!media_style) return;
  const p = await getProject(store, project_id);
  if (!p.default_media_style) await store.update('sa_projects', { id: project_id }, { default_media_style: media_style });
}

export async function getWorkspace(store, project_id, id) {
  const ws = typeof id === 'string' ? await store.get('sa_workspaces', { project_id, id }) : null;
  if (!ws) fail('NO_SUCH_WORKSPACE');
  return ws;
}

// Route the advertised form field into the arrangement column. When both forms are submitted,
// the incoming arrangement override map is the baseline and the explicit top-level map applies last.
// With no incoming nested map, preserve the stored map; null clears as setWorkspaceOverrides does.
function normalizeWorkspaceOverrideWrite(arrangement, previous, overrides) {
  const held = arrangement && Object.hasOwn(arrangement, 'overrides')
    ? arrangement.overrides
    : previous?.arrangement?.overrides ?? previous?.overrides;
  const prev = held && typeof held === 'object' && !Array.isArray(held) ? held : {};
  const nodes = { ...(overrides?.nodes || {}) };
  const time_points = { ...(overrides?.time_points || {}) };
  const bare = Object.fromEntries(Object.entries(overrides ?? {}).filter(([key]) => key !== 'nodes' && key !== 'time_points'));
  for (const [id, patch] of Object.entries(bare)) (/^time_point_/.test(id) ? time_points : nodes)[id] = patch;
  for (const [id, patch] of Object.entries(time_points)) if (typeof patch === 'string') time_points[id] = { action: patch };
  const next = overrides === null
    ? {}
    : { nodes: { ...(prev.nodes || {}), ...nodes }, time_points: { ...(prev.time_points || {}), ...time_points } };
  return { ...(arrangement || {}), overrides: next };
}

export async function createWorkspace(store, { project_id, name, output, time_points, media_style = null, aspect_ratio = null, arrangement = null, overrides }) {
  // create takes the arrangement in the same shapes the arrangement action takes (pick_id is built when left out)
  if (arrangement !== null && arrangement !== undefined) arrangement = await coerceArrangementInput(store, project_id, { arrangement });
  const values = { name, output, ...(time_points !== undefined ? { time_points } : {}), media_style, aspect_ratio, ...(arrangement !== null && arrangement !== undefined ? { arrangement } : {}), ...(overrides !== undefined ? { overrides } : {}) };
  const problems = await checkFields(store, project_id, values);
  if (problems.length) throw Object.assign(new Error('INVALID_WORKSPACE'), { problems });
  const fromArr = arrangementOrder(arrangement);
  const order = time_points?.length ? time_points : fromArr.length ? fromArr : await storyOrder(store, project_id);
  const base = workspaceId(name);
  let ws;
  for (let n = 1; !ws; n++) {
    if (n > 999) fail('ID_EXHAUSTED');
    try {
      // aspect_ratio and arrangement are written only when provided: a live DB without the column still creates plain workspaces
      const storedArrangement = overrides !== undefined ? normalizeWorkspaceOverrideWrite(arrangement, null, overrides) : arrangement;
      ws = await store.insert('sa_workspaces', { project_id, id: n === 1 ? base : `${base}_${n}`, name: name.trim(), output, time_points: order,
        media_style: media_style || null, ...(aspect_ratio ? { aspect_ratio } : {}), ...(storedArrangement ? { arrangement: storedArrangement } : {}), media: {} });
    } catch (e) { if (e.message !== 'CONFLICT') throw e; }
  }
  await adoptDefaultStyle(store, project_id, ws.media_style);
  const project = await getProject(store, project_id);
  if (!project.current_workspace_id) await store.update('sa_projects', { id: project_id }, { current_workspace_id: ws.id });
  return ws;
}

export async function updateWorkspace(store, { project_id, workspace_id, ...patch }) {
  const existing = await getWorkspace(store, project_id, workspace_id);
  const problems = await checkFields(store, project_id, patch);
  if (problems.length) throw Object.assign(new Error('INVALID_WORKSPACE'), { problems });
  if ('arrangement' in patch && patch.arrangement && !('time_points' in patch)) {
    const fromArr = arrangementOrder(patch.arrangement);
    if (fromArr.length) patch.time_points = fromArr;
  }
  if ('time_points' in patch && !patch.time_points?.length) patch.time_points = await storyOrder(store, project_id);
  if ('time_points' in patch && Array.isArray(patch.time_points) && patch.time_points.length && !('arrangement' in patch) && existing.arrangement?.picks?.length) {
    const prevFlat = arrangementOrder(existing.arrangement);
    if (JSON.stringify(prevFlat) !== JSON.stringify(patch.time_points)) {
      const prevBeat = existing.arrangement.picks[0]?.beat || existing.arrangement.picks[0]?.reason || '';
      patch.arrangement = {
        ...existing.arrangement,
        picks: buildPicksFromTimePoints(patch.time_points, prevBeat),
      };
    }
  }
  if (patch.arrangement && existing.arrangement?.overrides && !patch.arrangement.overrides) patch.arrangement = { ...patch.arrangement, overrides: existing.arrangement.overrides };
  if ('overrides' in patch) {
    patch.arrangement = normalizeWorkspaceOverrideWrite(patch.arrangement || existing.arrangement, existing, patch.overrides);
    delete patch.overrides;
  }
  if (typeof patch.name === 'string') patch.name = patch.name.trim();
  if ('aspect_ratio' in patch && !patch.aspect_ratio) patch.aspect_ratio = null;   // '' or null = back to the 16:9 default
  const ws = await store.update('sa_workspaces', { project_id, id: workspace_id }, patch);
  if ('media_style' in patch) await adoptDefaultStyle(store, project_id, ws.media_style);
  return ws;
}

export async function selectWorkspace(store, { project_id, workspace_id }) {
  await getWorkspace(store, project_id, workspace_id);
  await store.update('sa_projects', { id: project_id }, { current_workspace_id: workspace_id });
  return { project_id, current_workspace_id: workspace_id };
}

// any subset of time points, in the workspace's own running order (never edits core order)
export async function reorderTimePoints(store, { project_id, workspace_id, time_points, arrangement, query }) {
  let normTps = await sanitizeTimePointList(store, project_id, time_points);
  if (!normTps.length && !arrangement?.picks?.length) {
    const prose = [query, typeof arrangement === 'string' ? arrangement : '', arrangement?.description, arrangement?.scene_slice, arrangement?.beat].find(s => typeof s === 'string' && s.trim());
    if (prose) normTps = await resolveBoardWindowFromText(store, project_id, prose, 4);
  }
  if (normTps.length) {
    const nextArr = arrangement !== undefined ? await coerceArrangementInput(store, project_id, { arrangement, time_points: normTps, query }) : undefined;
    return updateWorkspace(store, { project_id, workspace_id, time_points: normTps, ...(nextArr?.picks?.length ? { arrangement: nextArr } : {}) });
  }
  const coercedArr = await coerceArrangementInput(store, project_id, { arrangement, time_points, query });
  if (coercedArr?.picks?.length) {
    return updateWorkspace(store, { project_id, workspace_id, arrangement: coercedArr });
  }
  return fail('TIME_POINTS_REQUIRED');
}

export async function setWorkspaceArrangement(store, { project_id, workspace_id, arrangement, time_points, query }) {
  const coerced = await coerceArrangementInput(store, project_id, { arrangement, time_points, query });
  return coerced?.picks?.length ? updateWorkspace(store, { project_id, workspace_id, arrangement: coerced }) : fail('ARRANGEMENT_REQUIRED');
}

export const setWorkspaceAspect = (store, { project_id, workspace_id, aspect_ratio }) =>
  updateWorkspace(store, { project_id, workspace_id, aspect_ratio: aspect_ratio ?? null });

export const setWorkspaceStyle = (store, { project_id, workspace_id, media_style, style_ref }) =>
  updateWorkspace(store, { project_id, workspace_id, ...(media_style !== undefined ? { media_style } : {}), ...(style_ref !== undefined ? { style_ref } : {}) });

export async function setWorkspaceOverrides(store, { project_id, workspace_id, overrides }) {
  const existing = await getWorkspace(store, project_id, workspace_id);
  // Inside arrangement: sa_workspaces has that column and no overrides column, and a write naming a missing column can never be saved.
  const held = existing.arrangement?.overrides ?? existing.overrides;
  const prev = held && typeof held === 'object' ? held : {};
  // An override sent by bare id is filed under its kind by the id's own shape.
  const { nodes = {}, time_points = {}, ...bare } = overrides ?? {};
  for (const [id, patch] of Object.entries(bare)) (/^time_point_/.test(id) ? time_points : nodes)[id] = patch;
  for (const [id, patch] of Object.entries(time_points)) if (typeof patch === 'string') time_points[id] = { action: patch };
  const next = overrides === null
    ? {}
    : {
        nodes: { ...(prev.nodes || {}), ...nodes },
        time_points: { ...(prev.time_points || {}), ...time_points },
      };
  return store.update('sa_workspaces', { project_id, id: workspace_id }, { arrangement: { ...(existing.arrangement || {}), overrides: next } });
}

// removes the workspace and its pointers only; nodes, time points and media links in core stay
export async function deleteWorkspace(store, { project_id, workspace_id }) {
  await getWorkspace(store, project_id, workspace_id);
  await store.remove('sa_workspaces', { project_id, id: workspace_id });
  const p = await getProject(store, project_id);
  if (p.current_workspace_id === workspace_id) await store.update('sa_projects', { id: project_id }, { current_workspace_id: null });
  return { deleted: workspace_id };
}

export const listWorkspaces = (store, project_id) => store.list('sa_workspaces', { project_id }, { order: 'created_at.asc' });

// the style reference of a workspace is the current style_ref link on its media style node (or the core default's)
async function styleRefLinked(store, project_id, ws) {
  const id = ws.media_style || (await getProject(store, project_id)).default_media_style;
  const node = id ? await store.get('sa_nodes', { project_id, id }) : null;
  return currentLinks(node?.media || []).some(l => l.role === 'style_ref');
}

/**
 * WORKSPACE FORM submit: an entry without `workspace` creates one; with `workspace` it changes that one.
 * Rejections and empty optional fields (media_style; a style_ref link on the media style node) raise flags. Returns {written, rejected, flags}.
 */
export async function submitWorkspaceForm(store, { project_id, entries }) {
  if (!Array.isArray(entries)) fail('ENTRIES_MUST_BE_A_LIST');
  const written = [], rejected = [], flags = [];
  const flag = async (kind, node, message) => { const f = await raiseFlag(store, { project_id, kind, node, message }); if (f.id) flags.push(f.id); };
  for (const [index, entry] of entries.entries()) {
    try {
      if (!entry || typeof entry !== 'object' || Array.isArray(entry)) throw Object.assign(new Error('INVALID_WORKSPACE'), { problems: ['entry must be an object of form fields'] });
      const { workspace, ...values } = entry;
      const unknown = Object.keys(values).filter(k => !(k in WORKSPACE_FIELDS));
      if (unknown.length) throw Object.assign(new Error('INVALID_WORKSPACE'), { problems: unknown.map(k => (k === 'id' ? 'id is built by code; leave it out' : k === 'style_ref' ? STYLE_REF_ON_NODE : `unknown field ${k}`)) });
      const ws = workspace === undefined ? await createWorkspace(store, { project_id, ...values }) : await updateWorkspace(store, { project_id, workspace_id: workspace, ...values });
      const empty = [...(ws.media_style ? [] : ['media_style']), ...((await styleRefLinked(store, project_id, ws)) ? [] : ['style_ref (on the media style node)'])];
      if (empty.length) await flag('empty_optional_field', ws.id, `${ws.id}: optional fields left empty: ${empty.join(', ')}`);
      written.push({ index, workspace: ws.id, created: workspace === undefined });
    } catch (e) {
      const problems = e.problems || [e.message];
      await flag('invalid_form', null, `workspace entry ${index + 1}: ${problems.join('; ')}`);
      rejected.push({ index, problems });
    }
  }
  return { written, rejected, flags };
}
