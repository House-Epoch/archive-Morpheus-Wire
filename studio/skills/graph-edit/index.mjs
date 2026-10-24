// Skill: graph-edit. The chat changes the Story Atom graph directly: one operation per request, on nodes picked by name.
// Names resolve through story_atom_find (one exact match, or a question). Each op writes through story_atom_change, then reads the
// graph back; what the person is told comes only from that read. A refused entry comes back in `rejected` (the graph does not throw).
// Only the chat's open project is written (ctx.project), and nothing is written while a build of it runs.
import { sa } from '../../tool-helpers.mjs';

const OPS = ['rename', 'fold', 'nest', 'link', 'unlink', 'retire', 'move'];
const RELATIONS = ['refers_to', 'persona', 'owner', 'present_at'];
const REF_KINDS = ['characters', 'locations'];
// A moment's list of who or what is in it. A location is one value (the moment's location), not a list.
const LISTS = { characters: 'cast', props: 'props' };
const LIVE = new Set(['awaiting_approval', 'running']);
const MOMENT = /^time_point_\w+$/;

const idOf = n => n?.node ?? n?.id;
const norm = s => String(s ?? '').trim().toLowerCase();
const unique = xs => [...new Set(xs)];
// A proper name starts with a capital and no article ("Mr. Grant", "Julie"); "as an adult business owner" is descriptive.
const proper = name => { const s = String(name ?? '').trim(); return /^[A-Z]/.test(s) && !/^(A|An|The)\s/.test(s); };
const outcome = (done, not_done) => ({ done, not_done, tell: [...done, ...not_done].join(' ') });
const choose = names => (names.length <= 1 ? names.join('') : `${names.slice(0, -1).join(', ')} or ${names[names.length - 1]}`);

/** Plain words for why the graph refused a change. The refusal's own text is never shown. */
function refusal(entry) {
  const m = JSON.stringify(entry ?? {});
  if (/write_conflict|version changed/i.test(m)) return 'the story changed while I was working.';
  if (/Incoming references/i.test(m)) return 'other parts of the story still link to it.';
  if (/Linked media/i.test(m)) return 'it has pictures attached.';
  return 'the graph would not take that change.';
}

const readNode = async (ctx, project, id) => {
  const r = await sa(ctx, 'story_atom_node', { project_id: project, node: id });
  return r?.node ? { ...r.node, semantic_relations: r.semantic_relations ?? [] } : null;
};
/** A moment (time point) as the graph reads it: its cast, props and location. */
const readMoment = async (ctx, project, id) => (await sa(ctx, 'story_atom_node', { project_id: project, node: id }))?.time_points?.find(t => t.time_point === id) ?? null;
/** One batch through story_atom_change. Returns the first refused entry, or null. */
async function write(ctx, project, forms) {
  const res = await sa(ctx, 'story_atom_change', { project_id: project, forms });
  return (res?.rejected ?? [])[0] ?? null;
}
const findNamed = async (ctx, project, name) => {
  const res = await sa(ctx, 'story_atom_find', { project_id: project, query: name });
  return (Array.isArray(res?.nodes) ? res.nodes : []).filter(idOf);
};
/** True while the node is still listed by a search on its name. */
const listed = async (ctx, project, name, id) => (await findNamed(ctx, project, name)).some(n => idOf(n) === id);

const relationsOf = n => n?.semantic_relations ?? n?.fields?._semantic_relations ?? [];
const linked = (src, tgt) => relationsOf(src).some(r => r.relation === 'refers_to' && r.target === tgt.node);
const valueIn = (m, kind, id) => (m ? (kind === 'locations' ? m.location === id : (m[LISTS[kind]] ?? []).includes(id)) : false);
/** A moment's new value for one kind: a list (cast, props) or one place. `out` leaves it, `into` joins it. */
function revised(m, kind, { out = null, into = null }) {
  if (kind === 'locations') return { location: into ?? (m.location === out ? '' : (m.location ?? '')) };
  const cur = (m[LISTS[kind]] ?? []).filter(x => x !== out);
  return { [LISTS[kind]]: into && !cur.includes(into) ? [...cur, into] : cur };
}
const moment = v => {
  const t = String(v ?? '').trim();
  if (!MOMENT.test(t)) throw new Error('time_point_required');
  return t;
};
const relationOf = a => {
  if (!RELATIONS.includes(a.relation)) throw new Error('relation_required');
  return a.relation;
};

/** The node a name points to: one exact name match, or a question. Never a guess. */
async function pick(ctx, project, name) {
  const want = String(name ?? '').trim();
  if (!want) throw new Error('name_required');
  const found = await findNamed(ctx, project, want);
  const exact = found.filter(n => norm(n.name) === norm(want));
  if (exact.length === 1) {
    const full = await readNode(ctx, project, idOf(exact[0]));
    if (full) return { node: full };
  }
  if (exact.length || found.length) {
    const names = unique((exact.length ? exact : found).map(n => n.name)).slice(0, 5);
    return { stop: { ask: `Which one do you mean: ${choose(names)}?`, choices: names } };
  }
  return { stop: { ask: `I can't find ${want} in the story. Who do you mean?` } };
}

/** Two nodes: `node` and `target`. Either one may stop the op with a question. */
async function pair(ctx, project, a) {
  const x = await pick(ctx, project, a.node);
  if (x.stop) return x;
  const y = await pick(ctx, project, a.target);
  if (y.stop) return y;
  return { from: x.node, to: y.node };
}

async function rename(ctx, project, a) {
  const x = await pick(ctx, project, a.node);
  if (x.stop) return x.stop;
  const n = x.node;
  const to = String(a.name ?? '').trim();
  if (!to) throw new Error('name_required');
  const no = await write(ctx, project, { [n.kind]: [{ node: n.node, name: to }] });
  if (no) return outcome([], [`The name did not change: ${refusal(no)}`]);
  const now = await readNode(ctx, project, n.node);
  return now?.name === to ? outcome([`It is now called ${to}.`], []) : outcome([], [`The name did not change; it is still ${now?.name ?? n.name}.`]);
}

async function nest(ctx, project, a) {
  const p = await pair(ctx, project, a);
  if (p.stop) return p.stop;
  const { from: c, to: parent } = p;
  if (c.kind !== 'locations') return outcome([], [`${c.name} can't be placed inside another item yet.`]);
  if (parent.kind !== 'locations' || parent.node === c.node) return outcome([], [`${parent.name} can't hold ${c.name}.`]);
  if (c.fields?.parent === parent.node) return outcome([`${c.name} is already inside ${parent.name}.`], []);
  const no = await write(ctx, project, { locations: [{ node: c.node, parent: parent.node }] });
  if (no) return outcome([], [`${c.name} is not inside ${parent.name}: ${refusal(no)}`]);
  const now = await readNode(ctx, project, c.node);
  return now?.fields?.parent === parent.node ? outcome([`${c.name} is now inside ${parent.name}.`], []) : outcome([], [`${c.name} is not inside ${parent.name} yet.`]);
}

/** Moves one moment's presence of a node on or off (cast, props or location), and the node's own moment list with it. */
async function placeIn(ctx, project, c, tp, on) {
  if (!(c.kind === 'locations' || LISTS[c.kind])) return outcome([], [`${c.name} can't be placed in a part of the story.`]);
  const m = await readMoment(ctx, project, tp);
  if (!m) return outcome([], ["I can't find that part of the story."]);
  if (valueIn(m, c.kind, c.node) === on) {
    return on ? outcome([`${c.name} is already in that part of the story.`], []) : outcome([], [`${c.name} is not in that part of the story.`]);
  }
  const no = await write(ctx, project, {
    time_point: [{ time_point: tp, ...revised(m, c.kind, on ? { into: c.node } : { out: c.node }) }],
    [c.kind]: [{ node: c.node, time_points: on ? unique([...c.time_point_ids, tp]) : c.time_point_ids.filter(t => t !== tp) }],
  });
  if (no) return outcome([], [`That did not change: ${refusal(no)}`]);
  const m2 = await readMoment(ctx, project, tp);
  const now = m2 ? valueIn(m2, c.kind, c.node) : null;
  if (now !== on) return outcome([], [`${c.name} did not change in that part of the story.`]);
  return on ? outcome([`${c.name} is now in that part of the story.`], []) : outcome([`${c.name} is no longer in that part of the story.`], []);
}

async function link(ctx, project, a) {
  const rel = relationOf(a);
  const x = await pick(ctx, project, a.node);
  if (x.stop) return x.stop;
  const c = x.node;
  if (rel === 'present_at') return placeIn(ctx, project, c, moment(a.time_point), true);
  const y = await pick(ctx, project, a.target);
  if (y.stop) return y.stop;
  const t = y.node;
  if (rel === 'owner') {
    if (c.kind !== 'props') return outcome([], [`${c.name} can't have an owner.`]);
    if (t.kind !== 'characters') return outcome([], [`Only a character can own ${c.name}.`]);
    if (c.fields?.owner === t.node) return outcome([`${t.name} already owns ${c.name}.`], []);
    const no = await write(ctx, project, { props: [{ node: c.node, owner: t.node }] });
    if (no) return outcome([], [`${t.name} does not own ${c.name}: ${refusal(no)}`]);
    const now = await readNode(ctx, project, c.node);
    return now?.fields?.owner === t.node ? outcome([`${t.name} now owns ${c.name}.`], []) : outcome([], [`${t.name} does not own ${c.name} yet.`]);
  }
  // refers_to; persona is refers_to between two characters
  if (!REF_KINDS.includes(c.kind) || !REF_KINDS.includes(t.kind)) return outcome([], [`${c.name} and ${t.name} can't be linked that way.`]);
  if (!c.time_point_ids.length) return outcome([], [`${c.name} has no part of the story to tie the link to yet.`]);
  if (linked(c, t)) return outcome([`${c.name} is already linked to ${t.name}.`], []);
  const no = await write(ctx, project, { semantic_relation: [{ node: c.node, operation: 'add', relation: 'refers_to', target: t.node, time_points: c.time_point_ids }] });
  if (no) return outcome([], [`${c.name} is not linked to ${t.name}: ${refusal(no)}`]);
  const now = await readNode(ctx, project, c.node);
  return linked(now, t) ? outcome([`${c.name} is now linked to ${t.name}.`], []) : outcome([], [`${c.name} is not linked to ${t.name} yet.`]);
}

async function unlink(ctx, project, a) {
  const rel = relationOf(a);
  const x = await pick(ctx, project, a.node);
  if (x.stop) return x.stop;
  const c = x.node;
  if (rel === 'present_at') return placeIn(ctx, project, c, moment(a.time_point), false);
  const y = await pick(ctx, project, a.target);
  if (y.stop) return y.stop;
  const t = y.node;
  if (rel === 'owner') {
    if (c.kind !== 'props' || c.fields?.owner !== t.node) return outcome([], [`${t.name} does not own ${c.name}.`]);
    const no = await write(ctx, project, { props: [{ node: c.node, owner: '' }] });
    if (no) return outcome([], [`${c.name} still has an owner: ${refusal(no)}`]);
    const now = await readNode(ctx, project, c.node);
    return now?.fields?.owner ? outcome([], [`${c.name} still has an owner.`]) : outcome([`${c.name} has no owner now.`], []);
  }
  if (!linked(c, t)) return outcome([], [`${c.name} is not linked to ${t.name}.`]);
  const no = await write(ctx, project, { semantic_relation: [{ node: c.node, operation: 'remove', relation: 'refers_to', target: t.node, time_points: c.time_point_ids }] });
  if (no) return outcome([], [`${c.name} is still linked to ${t.name}: ${refusal(no)}`]);
  const now = await readNode(ctx, project, c.node);
  return linked(now, t) ? outcome([], [`${c.name} is still linked to ${t.name}.`]) : outcome([`${c.name} is no longer linked to ${t.name}.`], []);
}

async function retire(ctx, project, a) {
  const x = await pick(ctx, project, a.node);
  if (x.stop) return x.stop;
  const n = x.node;
  if (a.confirm !== true) return { plan: `I will retire ${n.name}. It drops out of the story and cannot be brought back from here.`, ask: 'Shall I do that?' };
  const reason = String(a.reason ?? '').trim() || 'retired at the person\'s request';
  const no = await write(ctx, project, { node_retire: [{ node: n.node, expected_version: n.version, reason, time_points: n.time_point_ids }] });
  if (no) return outcome([], [`I couldn't retire ${n.name}: ${refusal(no)}`]);
  const now = await readNode(ctx, project, n.node);
  return now?.retired === true && !(await listed(ctx, project, n.name, n.node))
    ? outcome([`${n.name} is retired. It no longer shows in the story.`], [])
    : outcome([], [`${n.name} is still in the story.`]);
}

/** Fold: the moments and the list of the loser move to the winner, then the loser retires with the winner as its replacement. */
async function foldApply(ctx, project, W, L) {
  const moments = [];
  for (const t of L.time_point_ids) {
    const m = await readMoment(ctx, project, t);
    if (valueIn(m, L.kind, L.node)) moments.push({ time_point: t, ...revised(m, L.kind, { out: L.node, into: W.node }) });
  }
  const joined = unique([...W.time_point_ids, ...L.time_point_ids]);
  const moves = moments.length > 0 || joined.length !== W.time_point_ids.length;
  if (moves) {
    const forms = { ...(moments.length ? { time_point: moments } : {}), [W.kind]: [{ node: W.node, time_points: joined }] };
    const no = await write(ctx, project, forms);
    if (no) return outcome([], [`I couldn't fold ${L.name} into ${W.name}: ${refusal(no)}`]);
    const w2 = await readNode(ctx, project, W.node);
    if (!L.time_point_ids.every(t => (w2?.time_point_ids ?? []).includes(t))) {
      return outcome([], [`The moments of ${L.name} did not move to ${W.name}, so ${L.name} is still in the story.`]);
    }
  }
  const done = [`The moments of ${L.name} are now with ${W.name}.`];
  const l2 = await readNode(ctx, project, L.node);
  const no = await write(ctx, project, { node_retire: [{ node: l2.node, expected_version: l2.version, reason: `folded into ${W.name}`, time_points: l2.time_point_ids, replacement: W.node }] });
  if (no) return outcome(done, [`${L.name} is still in the story: ${refusal(no)}`]);
  const l3 = await readNode(ctx, project, L.node);
  return l3?.retired === true && !(await listed(ctx, project, L.name, L.node))
    ? outcome([...done, `${L.name} is folded into ${W.name} and no longer shows in the story.`], [])
    : outcome(done, [`${L.name} is still in the story.`]);
}

async function fold(ctx, project, a) {
  const p = await pair(ctx, project, a);
  if (p.stop) return p.stop;
  const { from: A, to: B } = p;
  if (A.node === B.node || A.kind !== B.kind) return outcome([], [`${A.name} and ${B.name} can't be joined.`]);
  // The name decides the winner, whichever way the person put it. Two of the same kind of name: ask which stays.
  if (proper(A.name) === proper(B.name)) return { ask: `Which one stays: ${choose([A.name, B.name])}?`, choices: [A.name, B.name] };
  const [W, L] = proper(A.name) ? [A, B] : [B, A];
  if (a.confirm !== true) {
    return { plan: `${L.name} will be folded into ${W.name}: its moments and links move to ${W.name}, and ${L.name} drops out of the story. This cannot be undone.`, ask: 'Shall I do that?' };
  }
  return foldApply(ctx, project, W, L);
}

async function move(ctx, project, a) {
  const p = await pair(ctx, project, a);
  if (p.stop) return p.stop;
  const { from: A, to: B } = p;
  const tp = moment(a.time_point);
  if (A.kind !== B.kind || A.node === B.node || !(A.kind === 'locations' || LISTS[A.kind])) {
    return outcome([], [`A part of the story can't move from ${A.name} to ${B.name}.`]);
  }
  if (!A.time_point_ids.includes(tp)) return outcome([], [`${A.name} is not in that part of the story.`]);
  const m = await readMoment(ctx, project, tp);
  if (!m) return outcome([], ["I can't find that part of the story."]);
  const no = await write(ctx, project, {
    time_point: [{ time_point: tp, ...revised(m, A.kind, { out: A.node, into: B.node }) }],
    [A.kind]: [
      { node: A.node, time_points: A.time_point_ids.filter(t => t !== tp) },
      { node: B.node, time_points: unique([...B.time_point_ids, tp]) },
    ],
  });
  if (no) return outcome([], [`The part of the story did not move: ${refusal(no)}`]);
  const a2 = await readNode(ctx, project, A.node);
  const b2 = await readNode(ctx, project, B.node);
  const m2 = await readMoment(ctx, project, tp);
  const ok = !(a2?.time_point_ids ?? []).includes(tp) && (b2?.time_point_ids ?? []).includes(tp) && valueIn(m2, A.kind, B.node) && !valueIn(m2, A.kind, A.node);
  return ok ? outcome([`That part of the story is now with ${B.name}, not ${A.name}.`], []) : outcome([], [`The part of the story did not move from ${A.name} to ${B.name}.`]);
}

const RUN = { rename, fold, nest, link, unlink, retire, move };

/** Whether a build of this project is waiting for approval or running: then nothing is written. */
async function building(ctx, project) {
  const b = (await ctx.activeBuild?.()) ?? null;
  return Boolean(b && b.project === project && LIVE.has(b.status));
}

/**
 * Runs one graph operation for the chat. input: { op, node, target?, name?, relation?, time_point?, confirm?, reason? }.
 * Returns { done, not_done, tell } after the read-back, { ask, choices? } when a name is unclear, { plan, ask } before a retire or fold.
 */
export async function graphEdit(input = {}) {
  const { ctx } = input;
  if (!OPS.includes(input.op)) throw new Error('unknown_op');
  const project = ctx?.project;
  if (!project) throw new Error('no_project');
  if (await building(ctx, project)) return { held: true, done: [], not_done: [], tell: "I'll make that change once the story is built." };
  return RUN[input.op](ctx, project, input);
}
