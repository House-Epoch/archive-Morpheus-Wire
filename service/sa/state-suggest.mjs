// STATE SUGGESTIONS - STEP 1 CONFIRM STATES (spec 413:2401, PROPOSED · HOW STATES ARE DETECTED, DECIDED · STATES ARE TOUCHED LAST).
// Per cast, in story order, it reads the stated appearance at each time point and the actions that touch the cast's body
// or clothes, then marks triggers:
//   A stated appearance differs from the stated look in effect      B an action touches body or clothes
//   C setting jump: time-skip words in the time point, or a new location after a gap of >= 3 time points from the cast
//   D age differs from the base age: an identity candidate (age variant), never a state
// DECIDE (optional, one model call per cast that has triggers): at each trigger the model answers SAME | NEW | BACK TO an
// earlier look, given only that cast's evidence and trigger points. Its answers are cached on the cast node
// (fields.state_decide) under a hash of that input, so a re-read or an accept never calls the model again for unchanged evidence.
// A possible state scores the sum of its distinct hint weights, capped at 1. Score >= 0.5 is flagged. Identical looks merge
// into one suggestion with every time point it shows. A suggestion whose time points a confirmed or dropped state already
// covers is not suggested again. The graph is not changed here: the writes are the cache and the state_evidence flag.
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { raiseStateEvidence, answerFlag } from './flags.mjs';

export const STATE_THRESHOLD = 0.5;
export const SETTING_GAP = 3;
export const HINT_WEIGHT = Object.freeze({ A: 0.5, B: 0.4, C: 0.2, D: 0.5 });
export const DECIDE_ANSWERS = Object.freeze(['SAME', 'NEW', 'BACK TO']);
const DECIDE_PROMPT = readFileSync(new URL('../../skill/prompts/decide_states.md', import.meta.url), 'utf8').trim();

// Time of day and lighting are never a state (MEDIA_LOCKED 4.7). A location state that says only these is refused (LOCATION_STATE_NOT_PHYSICAL).
export const TIME_OR_LIGHT_WORDS = Object.freeze(['morning', 'mornings', 'night', 'nights', 'dusk', 'dusks', 'dawn', 'dawns', 'evening', 'evenings',
  'noon', 'noons', 'sunset', 'sunsets', 'sunrise', 'sunrises', 'lighting', 'dark', 'daylight']);
// connecting words a time-or-lighting description may use around those words (no physical content of their own)
const TIME_OR_LIGHT_FILLER = new Set(['a', 'an', 'the', 'of', 'in', 'at', 'on', 'it', 'is', 'are', 'was', 'its', 'now', 'during', 'this', 'that',
  'be', 'by', 'and', 'or', 'to', 'through', 'outside', 'inside', 'time', 'hour', 'hours', 'day', 'light', 'lit', 'sun', 'moon', 'sky', 'scene']);
const TIME_OR_LIGHT = new Set(TIME_OR_LIGHT_WORDS);
// true when the text names time of day or lighting and nothing else: "it is dark", "dusk light". "dark, broken windows" is physical, so false
export const isTimeOrLightOnly = text => {
  const words = norm(text).split(' ').filter(Boolean);
  return words.some(w => TIME_OR_LIGHT.has(w)) && words.every(w => TIME_OR_LIGHT.has(w) || TIME_OR_LIGHT_FILLER.has(w));
};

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
  const [tps, casts, actions, locations, states] = await Promise.all([
    store.list('sa_time_points', { project_id }, { order: 'order.asc' }),
    store.list('sa_nodes', { project_id, kind: 'characters' }),
    store.list('sa_nodes', { project_id, kind: 'action' }),
    store.list('sa_nodes', { project_id, kind: 'locations' }),
    store.list('sa_nodes', { project_id, kind: 'state' }),
  ]);
  return { tps: new Map(tps.map(t => [t.id, t])), casts, actions, locations, states };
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

// the cast's ordered evidence (DECIDE input): its stated look and the body or clothes actions linked to it, per time point.
// The script text is not part of it.
function evidenceFor(cast, ctx, looks) {
  return (cast.time_points || []).map(id => ctx.tps.get(id)).filter(Boolean).sort((a, b) => a.order - b.order).map(p => ({
    time_point: p.id, order: p.order, appearance: looks.get(p.id) ?? null,
    actions: ctx.actions.filter(a => touches(a, cast.id, p.id) && BODY_RE.test(actionText(a))).map(a => ({ action: a.id, text: actionText(a) })),
  }));
}

// Walks the cast's appearances in story order. Trigger segments start at every point with an A, B or C hint and run to the
// next trigger. A segment's look is the stated look at its trigger point, or none (inferred) when that point states no look.
function candidatesForCast(cast, ctx, looks) {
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
      current = { key: stated ? stated.key : `inferred:${p.id}`, look: stated?.look ?? null, stated: !!stated, hints, points: [p],
        trigger: p.id, decision: null, back_to: null, dropped: false };
      segments.push(current);
    } else if (current) current.points.push(p);
    rows.push({ p, age: stated?.age ?? null });
    if (stated) effective = stated;
    prev = p;
  }
  return { segments, rows, baseKey, baseAge };
}

const triggerOf = (s, ctx) => ({ time_point: s.trigger, order: ctx.tps.get(s.trigger).order, triggers: [...new Set(s.hints.map(h => h.type))],
  details: [...new Set(s.hints.map(h => h.detail))], stated_look: s.stated ? s.look : null });

const normAnswer = a => { const s = String(a ?? '').trim().toUpperCase().replace(/[\s_-]+/g, ' '); return DECIDE_ANSWERS.includes(s) ? s : null; };

// model output: {decisions: [{time_point, answer, look, back_to}]}. Unknown time points are ignored; a bad answer is refused.
function parseAnswers(raw, triggers) {
  if (!Array.isArray(raw?.decisions)) throw new Error('DECIDE_BAD_OUTPUT');
  const ids = new Set(triggers.map(t => t.time_point));
  const out = {};
  for (const d of raw.decisions) {
    if (!ids.has(d?.time_point)) continue;
    const answer = normAnswer(d.answer);
    if (!answer) throw new Error('DECIDE_BAD_OUTPUT');
    out[d.time_point] = { answer, back_to: typeof d.back_to === 'string' ? d.back_to : null,
      look: typeof d.look === 'string' && d.look.trim() ? d.look.trim() : null };
  }
  return out;
}

// SAME drops the trigger. NEW keeps it; an inferred trigger takes the model's description. BACK TO takes the stated look of an
// earlier time point, so the trigger merges into that state. A C-only trigger with no stated look is always NEW (inferred).
function applyDecision(s, got, looks, ctx) {
  const onlyC = !s.stated && s.hints.every(h => h.type === 'C');
  const a = onlyC ? { answer: 'NEW', look: got?.look ?? null } : (got ?? { answer: 'NEW', look: null });
  if (a.answer === 'SAME') { s.dropped = true; s.decision = 'SAME'; return; }
  s.decision = 'NEW';
  if (a.answer === 'BACK TO') {
    const earlier = a.back_to ? ctx.tps.get(a.back_to) : null, at = ctx.tps.get(s.trigger);
    const look = earlier && at && earlier.order < at.order ? looks.get(a.back_to) : undefined;
    if (look) { const sp = splitLook(look); Object.assign(s, { key: sp.key, look: sp.look, stated: true, decision: 'BACK TO', back_to: a.back_to }); return; }
  }
  if (!s.stated) s.look = a.look;
}

// DECIDE for one cast: one model call (none when the cached answers match this evidence), then the answers are applied.
// Returns true when DECIDE was skipped because there is no model client and no cached answer: the deterministic read stands.
async function decideCast(store, project_id, cast, ctx, looks, cand, callModel) {
  if (!cand.segments.length) return false;
  const input = { cast: { id: cast.id, name: cast.name }, evidence: evidenceFor(cast, ctx, looks),
    trigger_points: cand.segments.map(s => triggerOf(s, ctx)) };
  const hash = createHash('sha256').update(JSON.stringify(input)).digest('hex');
  let answers = cast.fields?.state_decide?.hash === hash ? cast.fields.state_decide.answers : null;
  if (!answers) {
    if (typeof callModel !== 'function') return true;
    answers = parseAnswers(await callModel({ task: 'decide_states', system: DECIDE_PROMPT, input }), input.trigger_points);
    await store.update('sa_nodes', { project_id, id: cast.id }, { fields: { ...cast.fields, state_decide: { hash, answers } } });
  }
  for (const s of cand.segments) applyDecision(s, answers[s.trigger], looks, ctx);
  return false;
}

// one suggestion from the points and hints that make it
function suggestion(cast, kind, { hints, points, look, stated, decision = null, back_to = null }) {
  const ordered = [...points].sort((a, b) => a.order - b.order);
  const uniq = [...new Map(hints.map(h => [`${h.type}|${h.time_point}|${h.detail}`, h])).values()];
  const types = new Set(uniq.map(h => h.type));
  const score = round2(Math.min(1, [...types].reduce((sum, t) => sum + HINT_WEIGHT[t], 0)));
  const from = ordered[0].id;
  return { cast: cast.id, cast_name: cast.name, kind, key: `${kind}:${cast.id}:${from}`, look, stated, from_time_point: from,
    to_time_point: ordered.at(-1).id, time_points: ordered.map(p => p.id), hints: uniq, score, flagged: kind === 'state' && score >= STATE_THRESHOLD,
    decision, back_to };
}

// the state suggestions of one cast (identical looks merged, covered ones dropped) and its age-variant identities
function suggestionsForCast(cast, ctx, cand) {
  const groups = new Map();
  for (const s of cand.segments) {
    if (s.dropped || s.key === cand.baseKey) continue;   // returning to the base look needs no state (the identity covers it)
    const g = groups.get(s.key) || { look: null, stated: false, hints: [], points: new Map(), decision: null, back_to: null };
    groups.set(s.key, g);
    g.look = g.look ?? s.look;
    g.stated = g.stated || s.stated;
    g.hints.push(...s.hints);
    for (const p of s.points) g.points.set(p.id, p);
    if (s.decision === 'BACK TO' || !g.decision) g.decision = s.decision;
    g.back_to = g.back_to ?? s.back_to;
  }
  // a look that is only time of day or lighting is never proposed as a state (4.7)
  const states = [...groups.values()].filter(g => !(typeof g.look === 'string' && isTimeOrLightOnly(g.look))).map(g => suggestion(cast, 'state', {
    hints: g.hints, points: [...g.points.values()], look: g.look, stated: g.stated, decision: g.decision, back_to: g.back_to }));
  const covered = new Set(ctx.states.filter(n => n.fields?.of_node === cast.id && (n.fields?.confirmed === true || n.fields?.dropped === true))
    .flatMap(n => n.time_points || []));
  const open = states.filter(s => !s.time_points.every(t => covered.has(t)));
  // D: age differs from the base age -> identity candidate (age variant), never a state
  const ages = new Map();
  for (const r of cand.rows) if (r.age !== null && cand.baseAge !== null && r.age !== cand.baseAge) {
    const g = ages.get(r.age) || { hints: [], points: [] };
    ages.set(r.age, g);
    g.points.push(r.p);
    g.hints.push(hint('D', r.p, `age ${r.age} (base ${cand.baseAge})`));
  }
  const identities = [...ages].map(([age, g]) => suggestion(cast, 'identity', { hints: g.hints, points: g.points, look: `age ${age}`, stated: true }));
  return [...open, ...identities];
}

// report (optional) receives skipped_no_model: true when DECIDE could not run for some cast and the read is deterministic
export async function readSuggestions(store, project_id, { cast = null, decide = false, callModel = null, report = {} } = {}) {
  const ctx = await readContext(store, project_id);
  const only = cast === null || cast === undefined ? null : new Set([cast].flat());
  const out = [];
  for (const c of ctx.casts) {
    if (only && !only.has(c.id)) continue;
    const looks = await statedLooks(store, project_id, c.id);
    const cand = candidatesForCast(c, ctx, looks);
    if (decide && await decideCast(store, project_id, c, ctx, looks, cand, callModel)) report.skipped_no_model = true;
    out.push(...suggestionsForCast(c, ctx, cand));
  }
  const order = s => ctx.tps.get(s.from_time_point)?.order ?? 0;
  const rank = s => (s.kind === 'state' ? 0 : 2) + (s.stated ? 0 : 1);
  return out.sort((a, b) => rank(a) - rank(b) || order(a) - order(b) || a.cast.localeCompare(b.cast));
}

/** The suggestions for the project (or the given cast ids), read-only, deterministic (no DECIDE). States first, stated before inferred. */
export const listStateSuggestions = (store, project_id) => readSuggestions(store, project_id);

/**
 * Computes the suggestions and raises the state_evidence flag once per cast that has a state at or above the threshold.
 * A cast with an open flag and nothing left at the threshold has its flag resolved (the loop closes after accept or decline).
 * decide: true runs DECIDE (without a callModel, cached answers still apply; otherwise the read stays deterministic and
 * decide: 'skipped_no_model' is returned). returns {suggestions, flags, decide?}; a flag action is
 * raised | updated | unchanged | dismissed | resolved.
 */
export async function suggestStates(store, project_id, { cast = null, decide = false, callModel = null } = {}) {
  const report = {};
  const suggestions = await readSuggestions(store, project_id, { cast, decide, callModel, report });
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
  const scope = cast === null || cast === undefined ? null : new Set([cast].flat());
  const open = await store.list('sa_flags', { project_id, kind: 'state_evidence', status: 'open' }, { order: 'id.asc' });
  for (const f of open) {
    if (byCast.has(f.node) || (scope && !scope.has(f.node))) continue;
    await answerFlag(store, project_id, f.id, 'yes');
    flags.push({ cast: f.node, action: 'resolved', flag: f.id });
  }
  return { suggestions, flags, ...(report.skipped_no_model ? { decide: 'skipped_no_model' } : {}) };
}

/** The chat gate: suggestions and the states they lead to are only read once the pre-graph is complete (the living stage). */
export async function assertMature(store, project_id) {
  const project = await store.get('sa_projects', { id: project_id });
  if (!project?.living_stage_completed_at) throw new Error('GRAPH_NOT_MATURE');
}

const summaryOf = s => s.kind === 'identity'
  ? `${s.cast_name || 'Cast member'}: ${s.look} (age variant, not a state)`
  : `${s.cast_name || 'Cast member'}: ${s.look ?? 'a change the setting suggests'} (${s.stated ? 'stated' : 'inferred'}, ${Math.round(s.score * 100)}% confidence)`;

/** The plain fields the chat reads out. index is 1-based and follows this order; key is stable for the same evidence. */
export function suggestionView(list) {
  return list.map((s, i) => ({ index: i + 1, key: s.key, kind: s.kind, cast: s.cast, cast_name: s.cast_name, look: s.look,
    stated: s.stated, basis: s.stated ? 'stated' : 'inferred', confidence: s.score, flagged: s.flagged, time_points: s.time_points,
    hints: [...new Set(s.hints.map(h => h.type))], decision: s.decision, back_to: s.back_to, summary: summaryOf(s) }));
}

/** Resolves picks (1-based index or key) to suggestions. Refuses the whole batch when one pick is unknown or not of a kind allowed (default: state). */
export function pickSuggestions(list, picks, kinds = ['state']) {
  const out = [];
  for (const p of picks) {
    const idx = Number(p);
    const hit = String(p).trim() !== '' && Number.isInteger(idx) ? list[idx - 1] : list.find(s => s.key === p);
    if (!hit) throw new Error('NO_SUCH_SUGGESTION');
    if (!kinds.includes(hit.kind)) throw new Error('NOT_A_STATE');
    if (!out.includes(hit)) out.push(hit);
  }
  return out;
}
