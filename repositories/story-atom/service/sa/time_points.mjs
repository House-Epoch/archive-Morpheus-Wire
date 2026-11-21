// TIME POINT FORM (file 12): id time_point_0001 · order · location · cast[] · props[] · action · dialogue[] ·
// time_of_day(enum) · source_span. Segmentation creates the time point (id, order, verbatim text, source_span: code),
// or the agent creates/inserts/reorders/deletes beats directly through story_atom_change (time_point form).
// Time of day is set only when stated and holds until the next stated change (02, 10): an empty time_of_day carries
// over from the last time point that states one.
// CAST billing is counted by code from the time points, never filled by the agent.
import { agentManifest } from './frame-manifest.mjs';
import { splitEntry, asEntry, asList, isEmpty, GENERIC_KIND } from './forms.mjs';
import { loadGraph } from './validator.mjs';
import { raiseFlag } from './flags.mjs';
import { createNode, updateNodeMerged } from './nodes.mjs';
import { nodeId, isTimePoint, timePointId } from './ids.mjs';
import { insertPlan } from './sources.mjs';
import { noteLine, mergeNotes } from './notes.mjs';

export const TIME_OF_DAY = Object.freeze(['dawn', 'morning', 'midday', 'afternoon', 'late_afternoon', 'dusk', 'evening', 'night']);
export const DELIVERY_MODES = Object.freeze(['on_camera', 'voiceover', 'off_screen']);

const ref = (kinds, description) => ({ type: 'ref', kinds, description });
const refs = (kinds, description) => ({ type: 'ref[]', kinds, description });
export const TIME_POINT_FIELDS = Object.freeze({
  location: ref(['locations'], 'The location this moment happens in.'),
  cast: refs(['characters'], 'Every cast member present in this moment.'),
  props: refs(['props'], 'Every prop seen, held or used in this moment.'),
  action: { type: 'text', description: 'What happens on screen in this moment, in plain words.' },
  dialogue: { type: 'text[]', description: 'Each line spoken or shown in this moment, exact words as written (strings or {line, speaker?, delivery?} objects).' },
  delivery: { type: 'enum', enum: DELIVERY_MODES, description: 'Default delivery for lines in this time point when set at the time-point level (on_camera, voiceover, off_screen).' },
  time_of_day: { type: 'enum', enum: TIME_OF_DAY, description: 'Only when the text states or plainly shows it; empty = carries over from the last stated one.' },
  staging: { type: 'text', description: 'Camera framing, blocking, or shot staging notes for this moment (e.g. wide establishing shot, close-up over shoulder).' },
  lane: { type: 'text', description: 'The story-time or concurrency lane this sequential moment belongs to (e.g., main, parallel, flashback, flashforward, dream, memory, frame, or a named lane).' },
  frame_manifest: { type: 'object', description: 'WP2: who and what the frame shows: {place:{node,room}, camera:{shot,angle,pose}, visible:[{node, performer, wardrobe, states, screen_position, facing, posture, coverage, occluded, speaking}], props_visible, present_not_visible}. Stored as source "agent" and used for this frame instead of the staging; null clears it.' },
});
// time_of_day empty is the normal "carries over" case, never an empty-field flag
export const FLAGGED_WHEN_MISSING = ['location', 'cast', 'props', 'action', 'dialogue'];
const CONTROL_KEYS = ['time_point', 'text', 'after_time_point', 'create', 'delete', 'retire', '_created_tp'];

export function buildTimePointForm(graph = null) {
  const byKind = kinds => graph ? [...graph.nodes.values()].filter(n => kinds.includes(n.kind)).map(n => n.id).sort() : undefined;
  const fields = {};
  for (const [name, f] of Object.entries(TIME_POINT_FIELDS)) fields[name] = { ...f, ...(f.kinds && graph ? { options: byKind(f.kinds) } : {}) };
  return {
    form: 'time_point_form', fields,
    time_points: graph ? [...graph.timePoints].sort() : undefined,
    how: 'One entry per time point: give time_point (its id) and the fields you can fill from its text, or create/insert/reorder/delete beats directly (pass text, create: true, after_time_point, or delete: true). ' +
      'location, cast and props take ids from the options, or the exact names of nodes written in this same submit (they are written before time points). ' +
      'An empty list or empty text means "none here"; a field left out is flagged as not yet captured. The fields guide: anything that does not fit (unknown field, value that is not an option, unknown time point) is kept as text in a notes node, never refused.',
  };
}

function normalizeTimePointDialogueInput(rawDialogue, rawDelivery) {
  if (rawDialogue === undefined) return { hasDialogue: false, items: undefined, bad: [] };
  if (rawDialogue === null || rawDialogue === '' || (Array.isArray(rawDialogue) && rawDialogue.length === 0)) {
    return { hasDialogue: true, items: [], bad: [] };
  }
  const list = Array.isArray(rawDialogue) ? rawDialogue : [rawDialogue];
  const items = [], bad = [];
  for (const x of list) {
    if (typeof x === 'string') {
      const s = x.trim();
      if (!s) continue;
      if (rawDelivery && DELIVERY_MODES.includes(rawDelivery)) {
        items.push({ line: s, delivery: rawDelivery });
      } else {
        items.push(s);
      }
    } else if (x && typeof x === 'object' && !Array.isArray(x)) {
      const line = String(x.line ?? x.text ?? x.name ?? '').trim();
      if (!line) { bad.push(x); continue; }
      const entry = { line };
      if (typeof x.speaker === 'string' && x.speaker.trim()) entry.speaker = x.speaker.trim();
      const del = x.delivery ?? rawDelivery;
      if (typeof del === 'string' && DELIVERY_MODES.includes(del)) entry.delivery = del;
      items.push(entry);
    } else {
      bad.push(x);
    }
  }
  return { hasDialogue: true, items, bad };
}

function computeOrderAfter(existing, afterTp) {
  if (afterTp === null || afterTp === '' || afterTp === 'start') {
    return existing.length ? existing[0].order / 2 : 1;
  }
  const anchor = existing.find(t => t.id === String(afterTp).trim());
  if (!anchor) {
    return Math.floor(existing.reduce((m, t) => Math.max(m, t.order ?? 0), 0)) + 1;
  }
  const [planned] = insertPlan(existing, anchor, 1);
  return planned.order;
}

/**
 * Pre-creates new sa_time_points rows requested by direct agent authoring (create: true, text, after_time_point, or
 * entries on an empty project) BEFORE node forms run in applyForms, so nodes written in the same story_atom_change
 * call can reference the newly created time_point ids immediately.
 */
export async function precreateTimePoints(store, { project_id, entries }) {
  const list = asList(entries);
  if (!list.length) return [];
  const existing = await store.list('sa_time_points', { project_id }, { order: 'order.asc' });
  const emptyProject = existing.length === 0;
  const createdIds = [];

  for (const raw of list) {
    if (!raw || typeof raw !== 'object' || Array.isArray(raw)) continue;
    const tp = raw.time_point;
    const known = typeof tp === 'string' && existing.some(t => t.id === tp);
    if (known) continue;
    const wantsCreate = raw.create === true
      || typeof raw.text === 'string'
      || raw.after_time_point !== undefined
      || emptyProject;
    if (!wantsCreate) continue;

    let id, order;
    const afterTp = raw.after_time_point;
    if (typeof afterTp === 'string' && afterTp.trim() && afterTp.trim() !== 'start') {
      const anchor = existing.find(t => t.id === afterTp.trim());
      if (anchor) {
        const [planned] = insertPlan(existing, anchor, 1);
        order = planned.order;
        id = isTimePoint(tp) && !existing.some(t => t.id === tp) ? tp : planned.id;
      } else {
        const nextInt = Math.floor(existing.reduce((m, t) => Math.max(m, t.order ?? 0), 0)) + 1;
        order = nextInt;
        id = isTimePoint(tp) && !existing.some(t => t.id === tp) ? tp : timePointId(nextInt);
      }
    } else if (afterTp === null || afterTp === '' || afterTp === 'start') {
      order = existing.length ? existing[0].order / 2 : 1;
      let nextInt = Math.floor(existing.reduce((m, t) => Math.max(m, t.order ?? 0), 0)) + 1;
      while (existing.some(t => t.id === timePointId(nextInt))) nextInt++;
      id = isTimePoint(tp) && !existing.some(t => t.id === tp) ? tp : timePointId(nextInt);
    } else {
      let nextInt = Math.floor(existing.reduce((m, t) => Math.max(m, t.order ?? 0), 0)) + 1;
      order = nextInt;
      while (existing.some(t => t.id === timePointId(nextInt))) nextInt++;
      id = isTimePoint(tp) && !existing.some(t => t.id === tp) ? tp : timePointId(nextInt);
    }

    const text = typeof raw.text === 'string' && raw.text.trim()
      ? raw.text.trim()
      : typeof raw.action === 'string' && raw.action.trim()
        ? raw.action.trim()
        : id;
    const row = await store.insert('sa_time_points', {
      project_id,
      id,
      order,
      text,
      source_span: { source_id: 'agent_direct', direct: true },
      location: null,
      cast: [],
      props: [],
      action: null,
      dialogue: [],
      time_of_day: null,
      media: [],
    });
    existing.push(row);
    existing.sort((a, b) => a.order - b.order);
    raw.time_point = id;
    raw._created_tp = true;
    createdIds.push(id);
  }
  return createdIds;
}

/**
 * Submit TIME POINT FORM entries: [{time_point?, text?, after_time_point?, create?, delete?, location?, cast?, props?, action?, dialogue?, delivery?, time_of_day?}].
 * Only the fields given are written. Nothing is refused: what fits a field is written to the time point; what does not
 * (unknown field, enum miss, unresolved reference, unknown time point) is kept as text on a notes node for that time
 * point. Fields left out raise a notice. Returns {written, rejected, flags}.
 */
export async function submitTimePointForm(store, { project_id, entries }) {
  const list = asList(entries);
  await precreateTimePoints(store, { project_id, entries: list });
  const graph = await loadGraph(store, project_id);
  const written = [], rejected = [], flags = [];
  const flag = async (kind, node, message) => { const f = await raiseFlag(store, { project_id, kind, node, message }); if (f.id) flags.push(f.id); };

  for (const [index, raw] of list.entries()) {
    const { entry: e0 } = asEntry(raw);
    const tp = e0.time_point;
    const known = typeof tp === 'string' && graph.timePoints.has(tp);

    if (known && (e0.delete === true || e0.retire === true)) {
      await store.remove('sa_time_points', { project_id, id: tp });
      graph.timePoints.delete(tp);
      for (const n of graph.nodes.values()) {
        if ((n.time_points || []).includes(tp)) {
          const r = await updateNodeMerged(store, {
            project_id, id: n.id, reason: 'time point deleted',
            build: cur => ({ time_points: (cur.time_points || []).filter(x => x !== tp) }),
          });
          if (!r.missing) graph.nodes.set(n.id, r.node);
        }
      }
      written.push({ index, time_point: tp, deleted: true, notes_added: [] });
      continue;
    }

    const dNorm = normalizeTimePointDialogueInput(e0.dialogue, e0.delivery);
    const skip = known
      ? [...CONTROL_KEYS, 'frame_manifest', ...(dNorm.hasDialogue ? ['dialogue'] : [])]
      : ['time_point', ...(dNorm.hasDialogue ? ['dialogue'] : [])];
    const { values, lines } = splitEntry('time_point', raw, graph, TIME_POINT_FIELDS, { skip });
    if (dNorm.bad.length) lines.push(noteLine('dialogue', dNorm.bad));
    if (dNorm.hasDialogue) values.dialogue = dNorm.items;
    if (e0.time_point !== undefined && !known) lines.push(noteLine('time_point', tp));
    if (known) {
      const patch = {};
      for (const [k, v] of Object.entries(values)) {
        if (k === 'delivery') continue; // folded onto dialogue entries below
        patch[k] = k === 'location' || k === 'action' || k === 'time_of_day' || k === 'staging' || k === 'lane'
          ? (isEmpty(v) ? null : v)
          : (v ?? []);
      }
      if ('frame_manifest' in e0) {
        const fm = agentManifest(e0.frame_manifest, graph, tp);
        lines.push(...fm.lines);
        if (fm.value !== undefined) patch.frame_manifest = fm.value;
      }
      if (typeof e0.text === 'string' && e0.text.trim()) {
        patch.text = e0.text.trim();
      } else if (e0._created_tp && typeof values.action === 'string' && values.action.trim()) {
        patch.text = values.action.trim();
      }
      if (e0.after_time_point !== undefined && !e0._created_tp) {
        const others = (await store.list('sa_time_points', { project_id }, { order: 'order.asc' })).filter(t => t.id !== tp);
        patch.order = computeOrderAfter(others, e0.after_time_point);
      }
      // If delivery was provided without dialogue, apply delivery to existing dialogue entries on this time point
      if (values.delivery && !dNorm.hasDialogue) {
        const curTp = await store.get('sa_time_points', { project_id, id: tp });
        if (curTp && Array.isArray(curTp.dialogue) && curTp.dialogue.length) {
          patch.dialogue = curTp.dialogue.map(item => (typeof item === 'string' ? { line: item, delivery: values.delivery } : { ...item, delivery: values.delivery }));
        }
        // Also update any dialogue nodes anchored at this time point
        for (const n of graph.nodes.values()) {
          if (n.kind === 'dialogue' && (n.time_points || []).includes(tp)) {
            const r = await updateNodeMerged(store, {
              project_id, id: n.id, reason: 'time point delivery updated',
              build: cur => ({ fields: { ...cur.fields, delivery: values.delivery, _user_edited: true } }),
            });
            if (!r.missing) graph.nodes.set(n.id, r.node);
          }
        }
      }
      const row = await store.update('sa_time_points', { project_id, id: tp }, patch);
      await resolveRepairedRejections(store, project_id, tp, Object.keys(values));
      const missing = FLAGGED_WHEN_MISSING.filter(f => !(f in values) && isEmpty(row[f]));
      if (missing.length) await flag('empty_optional_field', tp, `${tp}: not yet captured: ${missing.join(', ')}`);
    }
    const kept = known ? lines : [...lines, ...Object.entries(values).map(([k, v]) => noteLine(k, v))];   // an unknown time point keeps every field as text
    let note = null;
    if (kept.length) note = await attachTimePointNotes(store, graph, project_id, typeof tp === 'string' && tp.trim() ? tp.trim() : null, known, kept);
    written.push({
      index,
      time_point: known ? tp : null,
      ...(e0._created_tp ? { created: true } : {}),
      notes_added: kept,
      ...(note ? { notes_node: note } : {}),
    });
  }
  return { written, rejected, flags };
}

// Text that does not fit a time point lives on one notes node per time point (create it, or append to it); the node
// links the time point when it exists, so it is found from that moment.
async function attachTimePointNotes(store, graph, project_id, tp, known, lines) {
  const name = `${tp || 'time point'} notes`, found = [...graph.nodes.values()].find(n => n.kind === GENERIC_KIND && n.name === name);
  if (found) {
    const r = await updateNodeMerged(store, { project_id, id: found.id, reason: 'time point notes added',
      build: cur => { const m = mergeNotes(cur.fields?.notes, lines); return m.added.length ? { fields: { ...cur.fields, notes: m.text } } : null; } });
    if (!r.missing) { graph.nodes.set(found.id, r.node); return found.id; }
  }
  const id = nodeId(GENERIC_KIND, name, x => graph.nodes.has(x) || graph.reservedIds?.has(x));
  const node = await createNode(store, { project_id, id, kind: GENERIC_KIND, name, fields: { notes: mergeNotes('', lines).text }, time_points: known ? [tp] : [] });
  graph.nodes.set(id, node);
  return id;
}

// A rejected time point entry raises `invalid_form` ("time point entry N: location must ...; cast must ...").
// When a later accepted write to the same time point covers every field that rejection named, the rejection is
// repaired: resolve it. A repair that covers only some of the fields leaves it open.
async function resolveRepairedRejections(store, project_id, tp, writtenFields) {
  const open = await store.list('sa_flags', { project_id, kind: 'invalid_form', node: tp, status: 'open' });
  const written = new Set(writtenFields);
  for (const f of open) {
    const body = String(f.message).replace(/^time point entry \d+: /, '');
    if (body === f.message) continue;   // not a time point form rejection
    const named = body.split('; ').map(p => p.split(' ')[0]);
    if (named.length && named.every(k => k in TIME_POINT_FIELDS && written.has(k)))
      await store.update('sa_flags', { project_id, id: f.id }, { status: 'resolved', resolved_at: new Date().toISOString() }, { status: 'open' });
  }
}

// time_of_day at each time point, in story order: stated value, else the last stated one before it (or null)
export function resolveTimeOfDay(timePoints) {
  let last = null;
  return [...timePoints].sort((a, b) => a.order - b.order).map(t => {
    if (t.time_of_day) last = t.time_of_day;
    return { time_point: t.id, time_of_day: last, stated: Boolean(t.time_of_day) };
  });
}

/**
 * CAST billing, counted by code: a cast member's billing weight is the number of distinct time points they appear in
 * (their node's time_points plus every TIME POINT whose cast lists them). Billing 1 = most time points; ties go to
 * the earlier first appearance, then the id. Used for cast sheet order and "cap 9, drop lowest billing" (rule 16).
 */
export async function castBilling(store, project_id) {
  const [nodes, tps] = await Promise.all([store.list('sa_nodes', { project_id, kind: 'characters' }), store.list('sa_time_points', { project_id })]);
  const order = new Map(tps.map(t => [t.id, t.order]));
  const seen = new Map(nodes.map(n => [n.id, new Set((n.time_points || []).filter(id => order.has(id)))]));
  for (const t of tps) for (const c of t.cast || []) seen.get(c)?.add(t.id);
  const rows = nodes.map(n => {
    const at = [...seen.get(n.id)];
    return { node: n.id, name: n.name, time_points: at.length, first: at.length ? Math.min(...at.map(id => order.get(id))) : Infinity };
  }).sort((a, b) => b.time_points - a.time_points || a.first - b.first || (a.node < b.node ? -1 : 1));
  return rows.map((r, i) => ({ node: r.node, name: r.name, time_points: r.time_points, billing: i + 1 }));
}

// the cast of a set of time points in billing order, at most `cap` (cast sheet: only that board's cast, cap 9)
export async function castFor(store, project_id, timePointIds, cap = 9) {
  const want = new Set(timePointIds);
  const [billing, nodes, tps] = await Promise.all([castBilling(store, project_id), store.list('sa_nodes', { project_id, kind: 'characters' }),
    store.list('sa_time_points', { project_id })]);
  const present = new Set(tps.filter(t => want.has(t.id)).flatMap(t => t.cast || []));
  for (const n of nodes) if ((n.time_points || []).some(id => want.has(id))) present.add(n.id);
  return billing.filter(b => present.has(b.node)).slice(0, cap);
}
