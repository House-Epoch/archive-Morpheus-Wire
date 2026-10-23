// PREGRAPH STAGE 1 GATHER (local mode). A toolless single-shot model reads ONE short window of the script and lists,
// verbatim, what it contains. Code then checks every string against the window (verbatimGate), joins dialogue lines the
// window edge cut (gatherForms, pure) and Story Atom writes the result in time-point order (applyGathered) through its
// own ops: currentJob, submitJob, changeGraph, loadGraph, raiseFlag. No new schema, no direct node writes.
import { currentJob, submitJob, changeGraph } from './pass.mjs';
import { loadGraph } from './validator.mjs';
import { raiseFlag } from './flags.mjs';

export const STAGE1_INSTRUCTION = [
  'You read one short window of a script. Nothing else exists for you: no tools, no other text. Use only this window.',
  'List what is in it, VERBATIM:',
  '- characters: names or identifiers as written, for cast and people.',
  '- dialogue: words spoken aloud or narrated, the exact words, copied character for character. speaker only if the window names it.',
  '- props: items interacted with or that exist.',
  '- locations: where events take place.',
  'Copy exact substrings of the window. Never paraphrase, fix, complete or summarize. A fragment cut by the window edge is copied as it appears.',
  'Return only compact JSON: {"characters":[],"dialogue":[{"speaker":"","text":""}],"props":[],"locations":[]}',
  'Use empty lists when there are none. No prose.',
].join('\n');

/** All time points in order, each with `extracted` = already past the Stage 1 cursor. */
export async function stage1Windows(store, project_id) {
  const project = await store.get('sa_projects', { id: project_id });
  const through = project?.graph_pass?.extract_through ?? 0;
  const tps = await store.list('sa_time_points', { project_id }, { order: 'order.asc' });
  return tps.map(t => ({ time_point: t.id, order: t.order, text: t.text, extracted: t.order <= through }));
}

const strList = v => (Array.isArray(v) ? v.filter(x => typeof x === 'string') : []);

/** Read the model's answer. Tolerates code fences and prose around the JSON. null when no usable object is found. */
export function parseJudgment(text) {
  const raw = String(text ?? '');
  const candidates = [raw.trim()];
  const fence = raw.match(/```(?:json)?\s*([\s\S]*?)```/i);
  if (fence) candidates.push(fence[1].trim());
  const a = raw.indexOf('{'), b = raw.lastIndexOf('}');
  if (a >= 0 && b > a) candidates.push(raw.slice(a, b + 1));
  for (const c of candidates) {
    let obj;
    try { obj = JSON.parse(c); } catch { continue; }
    if (!obj || typeof obj !== 'object' || Array.isArray(obj)) continue;
    if (!['characters', 'dialogue', 'props', 'locations'].some(k => k in obj)) continue;
    const dialogue = (Array.isArray(obj.dialogue) ? obj.dialogue : []).flatMap(d => {
      if (typeof d === 'string') return [{ text: d }];
      if (d && typeof d === 'object' && typeof d.text === 'string') return [typeof d.speaker === 'string' && d.speaker !== '' ? { speaker: d.speaker, text: d.text } : { text: d.text }];
      return [];
    });
    return { characters: strList(obj.characters), dialogue, props: strList(obj.props), locations: strList(obj.locations) };
  }
  return null;
}

const countOcc = (hay, needle) => { let n = 0; for (let i = hay.indexOf(needle); i >= 0; i = hay.indexOf(needle, i + needle.length)) n++; return n; };

/** Keep only strings that are exact substrings of the window. Nothing is trimmed or repaired. */
export function verbatimGate(windowText, judgment) {
  const w = String(windowText ?? ''), rejects = [];
  const kept = { characters: [], dialogue: [], props: [], locations: [] };
  for (const field of ['characters', 'props', 'locations']) {
    const seen = new Set();
    for (const v of judgment?.[field] || []) {
      if (typeof v !== 'string' || v === '') continue;
      if (!w.includes(v)) { rejects.push({ field, value: v }); continue; }
      if (!seen.has(v)) { seen.add(v); kept[field].push(v); }
    }
  }
  const used = new Map();
  for (const d of judgment?.dialogue || []) {
    if (!d || typeof d.text !== 'string' || d.text === '') continue;
    if (!w.includes(d.text)) { rejects.push({ field: 'dialogue.text', value: d.text }); continue; }
    const n = (used.get(d.text) || 0) + 1;
    if (n > countOcc(w, d.text)) continue;   // a repeat the window cannot hold: exact duplicate, dropped
    used.set(d.text, n);
    const line = { text: d.text };
    if (typeof d.speaker === 'string' && d.speaker !== '') {
      if (w.includes(d.speaker)) line.speaker = d.speaker; else rejects.push({ field: 'dialogue.speaker', value: d.speaker });
    }
    kept.dialogue.push(line);
  }
  return { judgment: kept, rejects };
}

const blank = s => s.trim() === '';

/**
 * PURE. windows: [{time_point, text}] in order (they concatenate to the source). judgments: Map<tp, gated judgment|null>.
 * Returns Map<tp, forms|null> with forms = {characters, props, locations, dialogue, continues, time_point}.
 *   dialogue entry   {name, time_points, key, speaker?}: emitted in the FIRST window of a chain; time_points lists every window
 *   continues entry  {key, time_point, first_time_point, name}: in each later window of a chain, the writer adds that time point to the chain node
 */
export function gatherForms(windows, judgments) {
  // 1. locate every dialogue fragment in its window
  const frags = windows.map((w, i) => {
    const j = judgments.get(w.time_point);
    if (!j) return [];
    const last = new Map(), out = [];
    for (const d of j.dialogue || []) {
      if (typeof d?.text !== 'string' || d.text === '') continue;
      const from = last.has(d.text) ? last.get(d.text) + d.text.length : 0;
      const at = w.text.indexOf(d.text, from);
      if (at < 0) continue;
      last.set(d.text, at);
      out.push({ i, tp: w.time_point, text: d.text, speaker: d.speaker, start: at, end: at + d.text.length, wlen: w.text.length });
    }
    return out;
  });
  // 2. chain: tail of window N (only whitespace after it) + head of window N+1 (only whitespace before it)
  const next = new Map();   // fragment -> following fragment
  const hasPrev = new Set();
  for (let i = 0; i + 1 < windows.length; i++) {
    if (!frags[i].length || !frags[i + 1].length) continue;
    const tail = frags[i].reduce((a, b) => (b.end > a.end ? b : a));
    const head = frags[i + 1].reduce((a, b) => (b.start < a.start ? b : a));
    if (blank(windows[i].text.slice(tail.end)) && blank(windows[i + 1].text.slice(0, head.start)) && !hasPrev.has(head) && !next.has(tail)) { next.set(tail, head); hasPrev.add(head); }
  }
  const offsets = []; let run = 0;
  for (const w of windows) { offsets.push(run); run += w.text.length; }
  const source = windows.map(w => w.text).join('');
  const chainOf = new Map();   // fragment -> {key, first, members}
  for (const list of frags) for (const f of list) {
    if (hasPrev.has(f) || chainOf.has(f)) continue;
    const members = [f];
    for (let c = f; next.has(c); c = next.get(c)) members.push(next.get(c));
    const key = `${f.tp}#${offsets[f.i] + f.start}`;
    const chain = { key, first: f, members, name: source.slice(offsets[f.i] + f.start, offsets[members.at(-1).i] + members.at(-1).end) };
    for (const m of members) chainOf.set(m, chain);
  }
  // 3. forms per window
  const out = new Map();
  windows.forEach((w, i) => {
    const j = judgments.get(w.time_point);
    if (!j) { out.set(w.time_point, null); return; }
    const tp = w.time_point;
    const names = [...new Set(j.characters || [])], props = [...new Set(j.props || [])], locs = [...new Set(j.locations || [])];
    const forms = { characters: names.map(name => ({ name, time_points: [tp] })), props: props.map(name => ({ name, time_points: [tp] })),
      locations: locs.map(name => ({ name, time_points: [tp] })), dialogue: [], continues: [], time_point: [] };
    for (const f of frags[i]) {
      const chain = chainOf.get(f);
      if (chain.first === f) {
        const e = { name: chain.name, time_points: chain.members.map(m => m.tp), key: chain.key };
        if (f.speaker !== undefined && names.includes(f.speaker)) e.speaker = f.speaker;
        forms.dialogue.push(e);
      } else forms.continues.push({ key: chain.key, time_point: tp, first_time_point: chain.first.tp, name: chain.name });
    }
    forms.time_point.push({ time_point: tp, cast: names, props, ...(locs.length === 1 ? { location: locs[0] } : {}), dialogue: frags[i].map(f => f.text) });
    out.set(tp, forms);
  });
  return out;
}

const EXACT_KINDS = ['characters', 'props', 'locations'];
const FLAG_MESSAGE = 'Stage 1 could not get a fully verbatim answer for this time point; it was written with what could be verified.';

/**
 * Ordered writer. Same pattern as local-extract applyInOrder, but names match EXACTLY (===) and dialogue only merges
 * through chain continuations. Runs while the stage is extract; a time point with no forms is submitted empty.
 * formsByTp: Map<tp, forms|null>; forms.flagged === true also raises an open flag on that time point.
 */
export async function applyGathered(store, project_id, formsByTp, { written_by = 'stage1' } = {}) {
  const applied = [], chains = new Map();   // chain key -> dialogue node id
  for (;;) {
    const cur = await currentJob(store, project_id);
    if (cur.stage !== 'extract') return { applied, done: true, waiting_for: null };
    const tp = cur.time_points[0];
    if (!formsByTp.has(tp)) return { applied, done: false, waiting_for: tp };   // not gathered yet: stop here; only an explicit null/flagged value is submitted empty
    const forms = formsByTp.get(tp) || null;
    const graph = await loadGraph(store, project_id);
    const entities = {};
    const mergeInto = (kind, e) => {
      const hit = EXACT_KINDS.includes(kind) ? [...graph.nodes.values()].find(n => n.kind === kind && n.name === e.name) : null;
      if (!hit) return { name: e.name, time_points: [tp] };
      return { node: hit.id, expected_version: hit.version, time_points: [...new Set([...(hit.time_points || []), tp])] };
    };
    for (const kind of EXACT_KINDS) if (forms?.[kind]?.length) entities[kind] = forms[kind].map(e => mergeInto(kind, e));
    const newDialogue = (forms?.dialogue || []).map(e => ({ name: e.name, time_points: [tp] }));
    const updates = [];
    for (const c of forms?.continues || []) {
      // a chain begun in an earlier call is found by its text + first time point
      const id = chains.get(c.key) || [...graph.nodes.values()].find(n => n.kind === 'dialogue' && n.name === c.name && (n.time_points || []).includes(c.first_time_point))?.id, node = id && graph.nodes.get(id);
      if (node) updates.push({ node: id, expected_version: node.version, time_points: [...new Set([...(node.time_points || []), tp])] });
    }
    if (newDialogue.length || updates.length) entities.dialogue = [...updates, ...newDialogue];
    const before = new Set(graph.nodes.keys());
    const r = await submitJob(store, { project_id, job: cur.job, forms: entities, written_by });
    if (!r.accepted) throw Object.assign(new Error('EXTRACT_SUBMIT_REFUSED'), { detail: r.problem });
    let written = r.written, rejected = r.rejected?.length || 0;

    const g2 = await loadGraph(store, project_id);
    const idOf = (kind, name) => [...g2.nodes.values()].find(n => n.kind === kind && n.name === name)?.id ?? null;
    // chain keys -> the node just created (new ids only, so equal texts elsewhere are never confused)
    const fresh = [...g2.nodes.values()].filter(n => !before.has(n.id) && n.kind === 'dialogue');
    const claimed = new Set(), links = [];
    for (const e of forms?.dialogue || []) {
      const n = fresh.find(x => x.name === e.name && !claimed.has(x.id));
      if (!n) continue;
      claimed.add(n.id); chains.set(e.key, n.id);
      const sp = e.speaker !== undefined ? idOf('characters', e.speaker) : null;
      if (sp) links.push({ node: n.id, expected_version: n.version, born_from: [...new Set([...(g2.parents.get(n.id) || []), sp])] });
    }
    if (links.length) { const c = await changeGraph(store, { project_id, forms: { dialogue: links }, written_by }); written += c.written; rejected += c.rejected.length; }

    for (const entry of forms?.time_point || []) {
      const pick = (kind, names) => (names || []).map(n => idOf(kind, n)).filter(Boolean);
      const e = { time_point: tp, cast: pick('characters', entry.cast), props: pick('props', entry.props), dialogue: entry.dialogue || [] };
      const loc = entry.location !== undefined ? idOf('locations', entry.location) : null;
      if (loc) e.location = loc;
      const c = await changeGraph(store, { project_id, forms: { time_point: [e] }, written_by });
      written += c.written; rejected += c.rejected.length;
    }
    if (forms?.flagged) await raiseFlag(store, { project_id, kind: 'other', node: tp, message: `stage1_unverbatim: ${FLAG_MESSAGE}` });
    applied.push({ time_point: tp, written, rejected, empty: !forms || !(forms.characters?.length || forms.props?.length || forms.locations?.length || forms.dialogue?.length || forms.continues?.length) });
  }
}
