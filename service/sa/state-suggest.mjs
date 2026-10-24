// STATE SUGGESTIONS - STEP 1 CONFIRM STATES (spec 413:2401, PROPOSED · HOW STATES ARE DETECTED). Deterministic: no model call.
// Per cast, in story order, it reads the stated appearance at each time point and the actions that touch the cast's body
// or clothes, then marks triggers:
//   A stated appearance differs from the stated look in effect      B an action touches body or clothes
//   C setting jump: time-skip words in the time point, or a new location after a gap of >= 3 time points from the cast
//   D age differs from the base age: an identity candidate (age variant), never a state
// A possible state scores the sum of its distinct hint weights, capped at 1. Score >= 0.5 is flagged. Identical stated
// looks merge into one suggestion with every time point it shows (reuse). Nothing here changes the graph; the one write
// is the state_evidence flag, raised once per cast and refreshed in place while open.
import { raiseStateEvidence } from './flags.mjs';

export const STATE_THRESHOLD = 0.5;
export const SETTING_GAP = 3;
export const HINT_WEIGHT = Object.freeze({ A: 0.5, B: 0.4, C: 0.2, D: 0.5 });

const escapeRe = s => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
const BODY_WORDS = ['takes off', 'puts on', 'changes', 'dresses', 'undresses', 'removes', 'wears', 'injur', 'bleed', 'wound',
  'cut', 'wet', 'soaked', 'dirty', 'shave', 'haircut', 'ages', 'years later', 'older'];
const BODY_RE = new RegExp(`\\b(?:${BODY_WORDS.map(escapeRe).join('|')})`, 'i');
const TIME_SKIP_RE = /\b(?:the next (?:day|morning|week|month|year)|the following (?:day|morning|week|month|year)|(?:days?|weeks?|months?|years?|hours?) later|morning after|new day|time skip)\b/i;
const AGE_RE = /\bage[:\s]+(\d{1,3})\b|\b(\d{1,3})[\s-]*(?:years?[\s-]*old|yrs?[\s-]*old|yo|y\/o)\b/i;
const AGE_RE_ALL = new RegExp(AGE_RE.source, 'gi');

const norm = s => String(s ?? '').toLowerCase().replace(/[^\p{L}\p{N}]+/gu, ' ').trim();
const round2 = n => Math.round(n * 100) / 100;

// a stated look: {look (as written), key (comparable, age removed), age (number or null)}; null when nothing is stated
export function splitLook(raw) {
  if (typeof raw !== 'string' || !raw.trim()) return null;
  const m = AGE_RE.exec(raw);
  return { look: raw.trim(), key: norm(raw.replace(AGE_RE_ALL, ' ')), age: m ? Number(m[1] ?? m[2]) : null };
}

// The node keeps only its latest appearance, so the look stated at a time point is the appearance of the first version
// whose time_points include it (the write that introduced the time point). Empty appearance = not stated there.
export async function statedLooks(store, project_id, node_id) {
  const versions = await store.list('sa_node_versions', { project_id, node_id }, { order: 'version.asc' });
  const seen = new Set(), looks = new Map();
  for (const v of versions) {
    for (const t of v.data?.time_points || []) {
      if (seen.has(t)) continue;
      seen.add(t);
      const look = v.data?.fields?.appearance;
      if (typeof look === 'string' && look.trim()) looks.set(t, look);
    }
  }
  return looks;
}

async function readContext(store, project_id) {
  const [tps, casts, actions, locations] = await Promise.all([
    store.list('sa_time_points', { project_id }, { order: 'order.asc' }),
    store.list('sa_nodes', { project_id, kind: 'characters' }),
    store.list('sa_nodes', { project_id, kind: 'action' }),
    store.list('sa_nodes', { project_id, kind: 'locations' }),
  ]);
  return { tps: new Map(tps.map(t => [t.id, t])), casts, actions, locations };
}

// an action is linked to the cast at a time point by a done_by / involves fact that cites that time point
const touches = (action, cast_id, tp_id) => (action.fields?._semantic_relations || []).some(r =>
  (r.relation === 'done_by' || r.relation === 'involves') && r.target === cast_id && (r.time_points || []).includes(tp_id));
const actionText = a => [a.name, a.description, a.fields?.notes].filter(s => typeof s === 'string').join(' ');
const hint = (type, p, detail) => ({ type, time_point: p.id, detail });

const locationsAt = (ctx, tp_id) => new Set(ctx.locations.filter(l => (l.time_points || []).includes(tp_id)).map(l => l.id));
function newLocation(ctx, p, prev) {
  const now = locationsAt(ctx, p.id), before = locationsAt(ctx, prev.id);
  return now.size > 0 && [...now].some(id => !before.has(id));
}

// one suggestion from the points and hints that make it
function suggestion(cast, kind, { hints, points, look, stated }) {
  const ordered = [...points].sort((a, b) => a.order - b.order);
  const uniq = [...new Map(hints.map(h => [`${h.type}|${h.time_point}|${h.detail}`, h])).values()];
  const types = new Set(uniq.map(h => h.type));
  const score = round2(Math.min(1, [...types].reduce((sum, t) => sum + HINT_WEIGHT[t], 0)));
  return { cast: cast.id, cast_name: cast.name, kind, look, stated, from_time_point: ordered[0].id, to_time_point: ordered.at(-1).id,
    time_points: ordered.map(p => p.id), hints: uniq, score, flagged: kind === 'state' && score >= STATE_THRESHOLD };
}

// Walks the cast's appearances in story order. A candidate starts at every point with an A, B or C hint and runs to the
// next candidate. Its look is the stated look at that point, or none (inferred) when the point states no look.
function suggestForCast(cast, ctx, looks) {
  const pts = (cast.time_points || []).map(id => ctx.tps.get(id)).filter(Boolean).sort((a, b) => a.order - b.order);
  const segments = [], rows = [];
  let baseKey = null, baseAge = null, effective = null, prev = null, current = null;
  for (const p of pts) {
    const stated = splitLook(looks.get(p.id));
    const hints = [];
    if (stated && effective && stated.key !== effective.key) hints.push(hint('A', p, `stated look changed: ${stated.look}`));
    for (const a of ctx.actions) if (touches(a, cast.id, p.id) && BODY_RE.test(actionText(a))) hints.push(hint('B', p, a.name));
    if (TIME_SKIP_RE.test(p.text || '')) hints.push(hint('C', p, 'time skip words in the time point'));
    else if (prev && p.order - prev.order >= SETTING_GAP && newLocation(ctx, p, prev))
      hints.push(hint('C', p, `new location after a gap of ${p.order - prev.order} time points`));
    if (stated && baseKey === null) baseKey = stated.key;   // the first stated look is the base identity, not a change
    if (stated && baseAge === null && stated.age !== null) baseAge = stated.age;
    if (hints.some(h => h.type !== 'D')) {
      current = { key: stated ? stated.key : `inferred:${p.id}`, look: stated?.look ?? null, stated: !!stated,
        skipped: !!stated && stated.key === baseKey, hints, points: [p] };
      segments.push(current);
    } else if (current) current.points.push(p);
    rows.push({ p, age: stated?.age ?? null });
    if (stated) effective = stated;
    prev = p;
  }
  // identical stated looks collapse into one state; returning to the base look needs no state (the identity covers it)
  const groups = new Map();
  for (const s of segments) {
    if (s.skipped) continue;
    const g = groups.get(s.key) || { look: s.look, stated: s.stated, hints: [], points: new Map() };
    groups.set(s.key, g);
    g.hints.push(...s.hints);
    for (const p of s.points) g.points.set(p.id, p);
  }
  const states = [...groups.values()].map(g => suggestion(cast, 'state', { hints: g.hints, points: [...g.points.values()], look: g.look, stated: g.stated }));
  // D: age differs from the base age -> identity candidate (age variant), never a state
  const ages = new Map();
  for (const r of rows) if (r.age !== null && baseAge !== null && r.age !== baseAge) {
    const g = ages.get(r.age) || { hints: [], points: [] };
    ages.set(r.age, g);
    g.points.push(r.p);
    g.hints.push(hint('D', r.p, `age ${r.age} (base ${baseAge})`));
  }
  const identities = [...ages].map(([age, g]) => suggestion(cast, 'identity', { hints: g.hints, points: g.points, look: `age ${age}`, stated: true }));
  return [...states, ...identities];
}

async function readSuggestions(store, project_id, { cast = null } = {}) {
  const ctx = await readContext(store, project_id);
  const only = cast === null || cast === undefined ? null : new Set([cast].flat());
  const out = [];
  for (const c of ctx.casts) {
    if (only && !only.has(c.id)) continue;
    out.push(...suggestForCast(c, ctx, await statedLooks(store, project_id, c.id)));
  }
  const order = s => ctx.tps.get(s.from_time_point)?.order ?? 0;
  const rank = s => (s.kind === 'state' ? 0 : 2) + (s.stated ? 0 : 1);
  return out.sort((a, b) => rank(a) - rank(b) || order(a) - order(b) || a.cast.localeCompare(b.cast));
}

/** The suggestions for the project (or the given cast ids), read-only. States first, stated before inferred. */
export const listStateSuggestions = (store, project_id) => readSuggestions(store, project_id);

/**
 * Computes the suggestions and raises the state_evidence flag once per cast that has a state at or above the threshold.
 * returns {suggestions, flags: [{cast, action, flag}]}; action is raised | updated | unchanged | dismissed.
 */
export async function suggestStates(store, project_id, { cast = null } = {}) {
  const suggestions = await readSuggestions(store, project_id, { cast });
  const flags = [];
  const byCast = new Map();
  for (const s of suggestions) if (s.flagged) byCast.set(s.cast, [...(byCast.get(s.cast) || []), s]);
  for (const [cast_id, list] of byCast) {
    const payload = list.map(s => ({ look: s.look, stated: s.stated, score: s.score, from: s.from_time_point, to: s.to_time_point,
      time_points: s.time_points, hints: s.hints.map(h => h.type) }));
    const message = `${list[0].cast_name || cast_id} (${cast_id}): ${list.length} possible state${list.length === 1 ? '' : 's'} at or above ${STATE_THRESHOLD * 100}%: ${JSON.stringify(payload)}`;
    const r = await raiseStateEvidence(store, { project_id, node: cast_id, message });
    flags.push({ cast: cast_id, action: r.action, flag: r.flag?.id ?? null });
  }
  return { suggestions, flags };
}
