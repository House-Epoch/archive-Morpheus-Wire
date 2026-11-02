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

export const WORKSPACE_OUTPUTS = Object.freeze(['film', 'trailer', 'social', 'comic', 'music_video']);
export const MEDIA_ID_RE = /^media_[0-9a-f]{32}$/;   // Morpheus Wire mints media ids: media_<32 hex>
// Shape the person picks in conversation. Time points show it until they hold a frame (then the frame's real size wins).
export const ASPECT_RATIOS = Object.freeze(['16:9', '9:16', '1:1', '4:5', '2:3', '3:2', '21:9', '4:3', '3:4']);

export const WORKSPACE_FIELDS = Object.freeze({
  name: { type: 'text', required: true, description: 'What the person calls this output (Trailer, Episode one).' },
  output: { type: 'enum', enum: WORKSPACE_OUTPUTS, required: true, description: 'The kind of output this workspace makes.' },
  time_points: { type: 'ref[]', kinds: 'time_points', description: 'The moments it uses, in its own running order; empty = every time point in story order.' },
  media_style: { type: 'ref', kinds: ['media_style'], description: 'The L6 media style node for this output; empty = the core default. Its style reference image is linked on that node.' },
  aspect_ratio: { type: 'enum', enum: ASPECT_RATIOS, description: 'The shape of this output, chosen by the person in conversation (wide 16:9 film, tall 9:16 social, square 1:1...). Empty = 16:9.' },
  arrangement: { type: 'object', description: 'Optional cut arrangement ({target_seconds, picks, narration_script}) scoping picks and board splits on this workspace without touching the core story graph.' },
});

export const ARRANGEMENT_ROLES = Object.freeze(['hook', 'world', 'inciting', 'setup', 'turn', 'escalation', 'button', 'premise']);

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
    how: 'One entry per workspace. Select time points in 4-cell board units (see story_map.board_candidates). To change one, give workspace (its id) and the fields to change. Code builds every id.',
  };
}

const fail = code => { throw new Error(code); };
const STYLE_REF_ON_NODE = 'style_ref is not a workspace field: link the style reference image on the media_style node (role style_ref)';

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
      problems.push('arrangement must be an object with a non-empty picks list');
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

export async function createWorkspace(store, { project_id, name, output, time_points, media_style = null, aspect_ratio = null, arrangement = null }) {
  const values = { name, output, ...(time_points !== undefined ? { time_points } : {}), media_style, aspect_ratio, ...(arrangement !== null && arrangement !== undefined ? { arrangement } : {}) };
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
      ws = await store.insert('sa_workspaces', { project_id, id: n === 1 ? base : `${base}_${n}`, name: name.trim(), output, time_points: order,
        media_style: media_style || null, ...(aspect_ratio ? { aspect_ratio } : {}), ...(arrangement ? { arrangement } : {}), media: {} });
    } catch (e) { if (e.message !== 'CONFLICT') throw e; }
  }
  await adoptDefaultStyle(store, project_id, ws.media_style);
  const project = await getProject(store, project_id);
  if (!project.current_workspace_id) await store.update('sa_projects', { id: project_id }, { current_workspace_id: ws.id });
  return ws;
}

export async function updateWorkspace(store, { project_id, workspace_id, ...patch }) {
  await getWorkspace(store, project_id, workspace_id);
  const problems = await checkFields(store, project_id, patch);
  if (problems.length) throw Object.assign(new Error('INVALID_WORKSPACE'), { problems });
  if ('arrangement' in patch && patch.arrangement && !('time_points' in patch)) {
    const fromArr = arrangementOrder(patch.arrangement);
    if (fromArr.length) patch.time_points = fromArr;
  }
  if ('time_points' in patch && !patch.time_points?.length) patch.time_points = await storyOrder(store, project_id);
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
export const reorderTimePoints = (store, { project_id, workspace_id, time_points, arrangement }) =>
  Array.isArray(time_points) && time_points.length
    ? updateWorkspace(store, { project_id, workspace_id, time_points, ...(arrangement !== undefined ? { arrangement } : {}) })
    : arrangement?.picks?.length
      ? updateWorkspace(store, { project_id, workspace_id, arrangement })
      : fail('TIME_POINTS_REQUIRED');

export const setWorkspaceArrangement = (store, { project_id, workspace_id, arrangement }) =>
  arrangement?.picks?.length ? updateWorkspace(store, { project_id, workspace_id, arrangement }) : fail('ARRANGEMENT_REQUIRED');

export const setWorkspaceAspect = (store, { project_id, workspace_id, aspect_ratio }) =>
  updateWorkspace(store, { project_id, workspace_id, aspect_ratio: aspect_ratio ?? null });

export const setWorkspaceStyle = (store, { project_id, workspace_id, media_style, style_ref }) =>
  updateWorkspace(store, { project_id, workspace_id, ...(media_style !== undefined ? { media_style } : {}), ...(style_ref !== undefined ? { style_ref } : {}) });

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
  const flag = async (kind, node, message) => flags.push((await raiseFlag(store, { project_id, kind, node, message })).id);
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
