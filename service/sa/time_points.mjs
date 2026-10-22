// TIME POINT FORM (file 12): id time_point_0001 · order · location · cast[] · props[] · action · dialogue[] ·
// time_of_day(enum) · source_span. Segmentation creates the time point (id, order, verbatim text, source_span: code);
// the agent fills the rest through this form. Time of day is set only when stated and holds until the next stated
// change (02, 10): an empty time_of_day carries over from the last time point that states one.
// CAST billing is counted by code from the time points, never filled by the agent.
import { checkEntry, isEmpty } from './forms.mjs';
import { loadGraph } from './validator.mjs';
import { raiseFlag } from './flags.mjs';

export const TIME_OF_DAY = Object.freeze(['dawn', 'morning', 'midday', 'afternoon', 'late_afternoon', 'dusk', 'evening', 'night']);

const ref = (kinds, description) => ({ type: 'ref', kinds, description });
const refs = (kinds, description) => ({ type: 'ref[]', kinds, description });
export const TIME_POINT_FIELDS = Object.freeze({
  location: ref(['locations'], 'The location this moment happens in.'),
  cast: refs(['characters'], 'Every cast member present in this moment.'),
  props: refs(['props'], 'Every prop seen, held or used in this moment.'),
  action: { type: 'text', description: 'What happens on screen in this moment, in plain words.' },
  dialogue: { type: 'text[]', description: 'Each line spoken or shown in this moment, exact words as written.' },
  time_of_day: { type: 'enum', enum: TIME_OF_DAY, description: 'Only when the text states or plainly shows it; empty = carries over from the last stated one.' },
});
// time_of_day empty is the normal "carries over" case, never an empty-field flag
const FLAGGED_WHEN_MISSING = ['location', 'cast', 'props', 'action', 'dialogue'];

export function buildTimePointForm(graph = null) {
  const byKind = kinds => graph ? [...graph.nodes.values()].filter(n => kinds.includes(n.kind)).map(n => n.id).sort() : undefined;
  const fields = {};
  for (const [name, f] of Object.entries(TIME_POINT_FIELDS)) fields[name] = { ...f, ...(f.kinds && graph ? { options: byKind(f.kinds) } : {}) };
  return {
    form: 'time_point_form', fields,
    time_points: graph ? [...graph.timePoints].sort() : undefined,
    how: 'One entry per time point: give time_point (its id) and the fields you can fill from its text. id, order and source_span are set by code. ' +
      'location, cast and props take ids from the options, or the exact names of nodes written in this same submit (they are written before time points). ' +
      'An empty list or empty text means "none here"; a field left out is flagged as not yet captured.',
  };
}

/**
 * Submit TIME POINT FORM entries: [{time_point, location?, cast?, props?, action?, dialogue?, time_of_day?}].
 * Only the fields given are written. Rejections and fields left out raise flags. Returns {written, rejected, flags}.
 */
export async function submitTimePointForm(store, { project_id, entries }) {
  if (!Array.isArray(entries)) throw new Error('ENTRIES_MUST_BE_A_LIST');
  const graph = await loadGraph(store, project_id);
  const written = [], rejected = [], flags = [];
  const flag = async (kind, node, message) => flags.push((await raiseFlag(store, { project_id, kind, node, message })).id);
  for (const [index, entry] of entries.entries()) {
    const tp = entry?.time_point;
    const { problems, values } = checkEntry('time_point', entry && typeof entry === 'object' ? Object.fromEntries(Object.entries(entry).filter(([k]) => k !== 'time_point')) : entry,
      graph, TIME_POINT_FIELDS, { nameRequired: false });
    if (!graph.timePoints.has(tp)) problems.push(`time_point ${tp} does not exist; pick from time_points`);
    if (problems.length) {
      await flag('invalid_form', graph.timePoints.has(tp) ? tp : null, `time point entry ${index + 1}: ${problems.join('; ')}`);
      rejected.push({ index, time_point: tp ?? null, problems: problems.map(message => ({ kind: 'invalid_form', message })) });
      continue;
    }
    const patch = {};
    for (const [k, v] of Object.entries(values)) patch[k] = k === 'location' || k === 'action' || k === 'time_of_day' ? (isEmpty(v) ? null : v) : (v ?? []);
    const row = await store.update('sa_time_points', { project_id, id: tp }, patch);
    await resolveRepairedRejections(store, project_id, tp, Object.keys(values));
    const missing = FLAGGED_WHEN_MISSING.filter(f => !(f in values) && isEmpty(row[f]));
    if (missing.length) await flag('empty_optional_field', tp, `${tp}: not yet captured: ${missing.join(', ')}`);
    written.push({ index, time_point: tp });
  }
  return { written, rejected, flags };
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
