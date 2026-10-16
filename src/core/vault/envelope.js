import { ENVELOPE_KEYS, FOLDED, KINDS, PLOT_MARKS, PRODUCTION_TYPES, VIEWER_CLASSES, atomClass, isKind, kindsAt, levelOf } from './kinds.js';
import { MEDIA_STYLE_PREFIX } from '../execution/media-style.js';

// The note envelope (docs/contracts/vault-skeleton.md §2): structural checks before a write. SQL repeats the ones that
// must hold on every path (kind, cid prefix, level, unresolved, principles approval); this module adds the graph rules
// that need the stored vault: time bindings resolve, depends_on points at the same or an earlier level (level 6: earlier
// only), never at an unresolved note, and never closes a cycle.
const rule = (message, details) => Object.assign(Error('VAULT_RULE'), { status: 400, category: 'invalid_input', details: { reason: message, ...details } });
const list = v => (Array.isArray(v) ? v : v == null ? [] : [v]).filter(x => typeof x === 'string' && x);

// Envelope or graph_node shape → one story_write node. Returns null when the node is not a vault note.
export function asNote(input) {
  const kind = input.kind || input.type;
  const id = input.id || input.cid;
  if (!kind || !id) return null;
  if (Object.hasOwn(FOLDED, kind)) throw Object.assign(Error('KIND_NOT_IN_VAULT'), { status: 400, category: 'invalid_input', details: { cid: id, type: kind, reason: 'fold it into ' + FOLDED[kind] } });
  if (!isKind(kind)) return null;
  const fields = { ...(input.fields || {}) };
  for (const key of ['at', 'during', 'depends_on', 'relates_to']) if (input[key] !== undefined) fields[key] = list(input[key]);
  if (input.title !== undefined) fields.name = input.title;
  fields.level = KINDS[kind].level;
  return {
    cid: id, type: kind, fields, ...(input.body !== undefined ? { body: input.body } : {}),
    ...(input.expected_version !== undefined ? { expected_version: input.expected_version } : {}),
    ...(input.lock ? { lock: input.lock } : {}), ...(input.unlock ? { unlock: input.unlock } : {}),
    ...(input.edges?.length ? { edges: input.edges } : {}), _level: input.level,
  };
}

// notes: story_write nodes (asNote output, or merged fields for an update). vault: mwcp_vault_read snapshot.
// approved: the person approved this write (principles revision).
export function validateNotes(notes, vault, { approved = false, vaultProject = vault?.skeleton === 'vault-v1' } = {}) {
  const stored = new Map((vault?.nodes || []).filter(n => n.scope == null).map(n => [n.cid, n]));
  const batch = new Map();
  for (const n of notes) {
    if (batch.has(n.cid)) throw rule('duplicate id in this write', { cid: n.cid });
    batch.set(n.cid, n);
  }
  // Effective fields after the write: stored fields merged with the change (null removes, as in SQL).
  const effective = cid => {
    const b = batch.get(cid), s = stored.get(cid);
    if (!b) return s ? { type: s.type, fields: s.fields || {}, body: s.body } : null;
    const fields = { ...(s?.fields || {}) };
    for (const [k, v] of Object.entries(b.fields || {})) { if (v === null) delete fields[k]; else fields[k] = v; }
    return { type: s?.type || b.type, fields, body: b.body !== undefined ? b.body : s?.body, created: !s };
  };
  const classOf = cid => { const e = effective(cid); return e ? atomClass(e.type) : null; };
  const levelFor = cid => { const e = effective(cid); return e ? (levelOf(e.type) ?? (typeof e.fields?.level === 'number' ? e.fields.level : null)) : null; };
  const unresolved = cid => {
    const e = effective(cid);
    if (!e || !isKind(e.type) || KINDS[e.type].timeless || e.type === 'span') return false;
    return !list(e.fields.at).length && !list(e.fields.during).length;
  };

  for (const n of notes) {
    const e = effective(n.cid);
    const kind = e.type;
    if (!isKind(kind)) {
      if (vaultProject && e.created && !PRODUCTION_TYPES.has(kind)) throw Object.assign(Error('KIND_NOT_IN_VAULT'), { status: 400, category: 'invalid_input', details: { cid: n.cid, type: kind } });
      continue;
    }
    const level = KINDS[kind].level;
    if (e.created && !n.cid.startsWith(kind + '_')) throw rule('id is {kind}_{slug}', { cid: n.cid, kind });
    if (n._level !== undefined && n._level !== level) throw rule(kind + ' is a level ' + level + ' kind (allowed at level ' + n._level + ': ' + kindsAt(n._level).join(', ') + ')', { cid: n.cid, kind, level: n._level });
    if (e.created && (typeof (e.fields.name ?? e.fields.title) !== 'string' || !String(e.fields.name ?? e.fields.title).trim())) throw rule('title is required', { cid: n.cid });
    if (e.created && typeof e.body !== 'string') throw rule('body is required', { cid: n.cid });
    const at = list(e.fields.at), during = list(e.fields.during), deps = list(e.fields.depends_on), rel = list(e.fields.relates_to);
    for (const p of at) if (classOf(p) !== 'point') throw rule('at lists point ids; ' + p + ' is ' + (classOf(p) ? 'a ' + classOf(p) : 'not stored'), { cid: n.cid, at: p });
    for (const s of during) if (classOf(s) !== 'span') throw rule('during lists span ids; ' + s + ' is ' + (classOf(s) ? 'a ' + classOf(s) : 'not stored'), { cid: n.cid, during: s });
    if (kind === 'point' && during.length !== 1) throw rule('a point belongs to exactly one span (during)', { cid: n.cid });
    if (kind === 'span' && e.fields.clock !== undefined && !['world', 'imagined', 'remembered'].includes(e.fields.clock)) throw rule('span clock is world, imagined or remembered', { cid: n.cid });
    if (kind === 'span' && e.fields.root === true) {
      const other = [...new Set([...stored.keys(), ...batch.keys()])].find(c => c !== n.cid && classOf(c) === 'span' && effective(c).fields.root === true);
      if (other) throw rule('one root span per story; ' + other + ' is the root', { cid: n.cid });
    }
    if (kind === 'narrative') {
      const spans = deps.filter(d => classOf(d) === 'span');
      if (!spans.length || !spans.some(s => during.includes(s))) throw rule('a narrative depends_on a span and is during that span', { cid: n.cid });
    }
    if (kind === 'media_style' && e.fields.style_id !== undefined && !Object.hasOwn(MEDIA_STYLE_PREFIX, e.fields.style_id))
      throw rule('style_id is one of ' + Object.keys(MEDIA_STYLE_PREFIX).join(', '), { cid: n.cid });
    if (kind === 'plot') {
      for (const step of Array.isArray(e.fields.steps) ? e.fields.steps : []) {
        if (!step || classOf(step.point) !== 'point') throw rule('plot steps cite stored points', { cid: n.cid, step });
        if (step.mark !== undefined && !PLOT_MARKS.includes(step.mark)) throw rule('plot mark is ' + PLOT_MARKS.join(', '), { cid: n.cid, step });
      }
    }
    if (kind === 'point' && e.fields.knowledge !== undefined) {
      if (!e.fields.knowledge || typeof e.fields.knowledge !== 'object' || Array.isArray(e.fields.knowledge)) throw rule('knowledge is { holder: { fact_id: [classes] } }', { cid: n.cid });
      for (const [holder, facts] of Object.entries(e.fields.knowledge)) {
        if (holder !== 'audience' && classOf(holder) !== 'character') throw rule('knowledge holders are audience or a character id', { cid: n.cid, holder });
        for (const [fact, classes] of Object.entries(facts || {})) {
          if (!effective(fact)) throw rule('knowledge names stored facts', { cid: n.cid, fact });
          if (!Array.isArray(classes) || !classes.length || classes.some(c => !VIEWER_CLASSES.includes(c))) throw rule('viewer classes are ' + VIEWER_CLASSES.join(', '), { cid: n.cid, fact });
        }
      }
    }
    for (const d of deps) {
      if (d === n.cid) throw rule('a note cannot depend on itself', { cid: n.cid });
      const dl = levelFor(d);
      if (dl == null) throw rule('depends_on targets must be stored or in this write; ' + d + ' is not', { cid: n.cid, depends_on: d });
      if (dl > level) throw rule('depends_on points at the same level or an earlier one; ' + d + ' is level ' + dl, { cid: n.cid, depends_on: d });
      if (level === 6 && dl === 6) throw rule('a level 6 note depends only on levels 1–5; use relates_to between expression notes', { cid: n.cid, depends_on: d });
      if (unresolved(d)) throw rule(d + ' has no time binding yet (unresolved); bind it before depending on it', { cid: n.cid, depends_on: d });
    }
    for (const r of rel) if (!effective(r)) throw rule('relates_to targets must be stored or in this write; ' + r + ' is not', { cid: n.cid, relates_to: r });
    if (kind === 'principles' && !e.created && !approved) {
      const s = stored.get(n.cid);
      const changed = Object.entries(n.fields || {}).some(([k, v]) => JSON.stringify(s.fields?.[k] ?? null) !== JSON.stringify(v)) || (n.body !== undefined && n.body !== s.body);
      if (changed) throw Object.assign(Error('APPROVAL_REQUIRED'), { status: 403, details: { cid: n.cid, reason: 'Revising principles needs the person\'s approval' } });
    }
  }
  // No depends_on cycle once this write lands.
  const all = new Set([...stored.keys(), ...batch.keys()]);
  const state = new Map();
  const visit = (cid, path) => {
    if (state.get(cid) === 2) return;
    if (state.get(cid) === 1) throw Object.assign(Error('DEPENDENCY_CYCLE'), { status: 400, category: 'invalid_input', details: { cycle: [...path.slice(path.indexOf(cid)), cid] } });
    state.set(cid, 1);
    for (const d of list(effective(cid)?.fields?.depends_on)) if (all.has(d)) visit(d, [...path, cid]);
    state.set(cid, 2);
  };
  for (const cid of batch.keys()) visit(cid, []);
  return notes.map(({ _level, ...n }) => n);
}

export const touchesEnvelope = fields => Object.keys(fields || {}).some(k => ENVELOPE_KEYS.includes(k) || ['knowledge', 'steps', 'style_id', 'root'].includes(k));
