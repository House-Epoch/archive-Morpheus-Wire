// Skill: graph-edit. The chat changes the Story Atom graph directly: one operation per request, on nodes picked by name.
// Names resolve through story_atom_find (one exact match, or a question). Each op writes through story_atom_change, then reads the
// graph back; what the person is told comes only from that read. A refused entry comes back in `rejected` (the graph does not throw).
// Only the chat's open project is written (ctx.project), and nothing is written while a build of it runs.
import { sa } from '../../tool-helpers.mjs';

const OPS = ['rename', 'fold', 'nest', 'link', 'unlink', 'retire', 'move', 'place', 'alias', 'unalias'];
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
const PLAN_MS = 30 * 60 * 1000;
const CONFIRM_FIRST = 'confirm_first: tell the person the plan and ask; apply only after their yes.';
/** How many messages the person has sent in this project's chat (build notices are the Studio's, not the person's). A plan is applied only at a count above the one it was made at. */
export const personTurns = async (ctx, project) => (await ctx.store.readChat(ctx.person.id, project)).filter(e => e?.role === 'user' && !e.notice).length;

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

const momentsOf = n => (typeof n?.time_points === 'number' ? n.time_points : Array.isArray(n?.time_point_ids) ? n.time_point_ids.length : null);
const ORDINALS = ['the first one', 'the second one', 'the third one', 'the fourth one', 'the fifth one'];
/**
 * Plain descriptions for same-named things, from how many moments each one has: "the one in most of the story", "the one in a single scene".
 * When two still read the same, or a count is missing, the labels are ordinals (the first one, the second one).
 */
function describeAll(cands) {
  const counts = cands.map(momentsOf);
  const known = counts.filter(c => c !== null);
  const max = known.length ? Math.max(...known) : null;
  const leader = known.filter(c => c === max).length === 1;
  const labels = counts.map(c => {
    if (c === null) return null;
    if (c === 1) return 'the one in a single scene';
    if (c === max && leader) return 'the one in most of the story';
    return `the one in ${c} scenes`;
  });
  const clash = labels.some((l, i) => l === null || labels.indexOf(l) !== i);
  return clash ? cands.map((_, i) => ORDINALS[i] ?? `the number ${i + 1} one`) : labels;
}

/**
 * The node a name points to: one exact name match, or a question. Never a guess.
 * `role` is node or target; `pin` is a node the person already chose at a which-one question for that role.
 * A question carries its options (label + node id), so the next message can answer it by words or by index.
 */
async function pick(ctx, project, name, role = 'node', pin = null, kinds = null) {
  if (pin) {
    const chosen = await readNode(ctx, project, pin);
    if (chosen) return { node: chosen };
  }
  const want = String(name ?? '').trim();
  if (!want) throw new Error('name_required');
  const all = await findNamed(ctx, project, want);
  // An op that takes only some kinds (nest: places) looks among those first, so a prop or person of the same name never makes it ask
  // (loop 8: a place and a prop shared a name and nesting the place asked "which one" forever).
  const fit = kinds ? all.filter(n => kinds.includes(n.kind)) : all;
  const found = fit.length ? fit : all;
  // The exact name, else the name without a leading article ("mill" is "the mill"; loop 8 offered story passages instead).
  const bare = s => norm(s).replace(/^(?:the|a|an)\s+/, '');
  const same = found.filter(n => norm(n.name) === norm(want) || idOf(n) === want);
  const exact = same.length ? same : found.filter(n => bare(n.name) === bare(want));
  if (exact.length === 1) {
    const full = await readNode(ctx, project, idOf(exact[0]));
    if (full) return { node: full };
  }
  if (!exact.length && /^[a-z][a-z0-9]*(_[a-z0-9]+)+$/.test(want)) {
    const byId = await readNode(ctx, project, want).catch(() => null);
    if (byId && !byId.retired && (!kinds || kinds.includes(byId.kind))) return { node: byId };
  }
  if (exact.length || found.length) {
    const cands = (exact.length ? exact : found).slice(0, 5);
    const sameName = unique(cands.map(n => n.name)).length < cands.length;
    const labels = sameName ? describeAll(cands) : cands.map(n => n.name);
    const options = cands.map((n, i) => ({ label: labels[i], node: idOf(n), name: n.name }));
    return { stop: { ask: `Which one do you mean: ${choose(labels)}?`, choices: labels, options, role } };
  }
  return { stop: { ask: `I can't find ${want} in the story. Who do you mean?` } };
}
/** pick for a field of the input (node or target), with any choice the person already made for it. */
const roleValue = (a, role) => role === 'node' ? (a.node ?? a.merge ?? a.from ?? a.source) : role === 'target' ? (a.target ?? a.into ?? a.keep ?? a.to) : a[role];
const pickIn = (ctx, project, a, role, kinds = null) => pick(ctx, project, roleValue(a, role), role, a.pins?.[role] ?? null, kinds);

/** Two nodes: `node` and `target`. Either one may stop the op with a question. */
async function pair(ctx, project, a, kinds = null) {
  let x = await pickIn(ctx, project, a, 'node', kinds);
  if (x.stop && !x.stop.options) return x;
  const y = await pickIn(ctx, project, a, 'target', kinds ?? (x.node ? [x.node.kind] : null));
  if (x.stop && y.node && !kinds) x = await pickIn(ctx, project, a, 'node', [y.node.kind]);
  if (x.stop) return x;
  if (y.stop) return y;
  return { from: x.node, to: y.node };
}

async function rename(ctx, project, a) {
  const x = await pickIn(ctx, project, a, 'node');
  if (x.stop) return x.stop;
  const n = x.node;
  const to = String(a.name ?? '').trim();
  if (!to) throw new Error('name_required');
  const no = await write(ctx, project, { [n.kind]: [{ node: n.node, name: to }] });
  if (no) return outcome([], [`The name did not change: ${refusal(no)}`]);
  const now = await readNode(ctx, project, n.node);
  return now?.name === to ? outcome([`It is now called ${to}.`], []) : outcome([], [`The name did not change; it is still ${now?.name ?? n.name}.`]);
}

// What can nest under what (EJ 2026-10-26): a place inside a place (its parent); a state under the cast member, place, prop or wardrobe
// it changes (its base, of_node: an altered appearance under its cast member, a prop's states under the prop); wardrobe under the cast
// member who wears it (worn_by). Names are matched among these kinds first, so a same-named item of another kind never makes it ask.
const NEST_CHILD = ['locations', 'state', 'wardrobe'];
const NEST_HOLDER = ['locations', 'characters', 'props', 'wardrobe'];
const STATE_BASES = ['characters', 'locations', 'props', 'wardrobe'];
const ids = v => (Array.isArray(v) ? v : typeof v === 'string' && v ? [v] : []);
async function nest(ctx, project, a) {
  const x = await pickIn(ctx, project, a, 'node', NEST_CHILD);
  if (x.stop) return x.stop;
  // What may hold it depends on what it is, so a same-named item of another kind never makes the holder ask either (blind audit 10).
  const holderKinds = { locations: ['locations'], state: STATE_BASES, wardrobe: ['characters'] }[x.node.kind] ?? NEST_HOLDER;
  const y = await pickIn(ctx, project, a, 'target', holderKinds);
  if (y.stop) return y.stop;
  const c = x.node, holder = y.node;
  if (holder.node === c.node) return outcome([], [`${c.name} can't hold itself.`]);
  let form, holds, said;
  if (c.kind === 'locations' && holder.kind === 'locations') {
    if (c.fields?.parent === holder.node) return outcome([`${c.name} is already inside ${holder.name}.`], []);
    // Never a loop: a place does not go inside a place that is already inside it (neither would have a top-level place).
    for (let up = holder, seen = new Set(); up?.fields?.parent && !seen.has(up.node) && seen.size < 50; up = await readNode(ctx, project, up.fields.parent)) {
      seen.add(up.node);
      if (up.fields.parent === c.node) return outcome([], [`${c.name} can't go inside ${holder.name}: ${holder.name} is already inside ${c.name}.`]);
    }
    form = { locations: [{ node: c.node, parent: holder.node }] }; holds = n => n?.fields?.parent === holder.node; said = 'inside';
  } else if (c.kind === 'state' && STATE_BASES.includes(holder.kind)) {
    if (c.fields?.of_node === holder.node) return outcome([`${c.name} already belongs to ${holder.name}.`], []);
    form = { state: [{ node: c.node, of_node: holder.node }] }; holds = n => n?.fields?.of_node === holder.node; said = 'a state of';
  } else if (c.kind === 'wardrobe' && holder.kind === 'characters') {
    if (ids(c.fields?.worn_by).includes(holder.node)) return outcome([`${holder.name} already wears ${c.name}.`], []);
    form = { wardrobe: [{ node: c.node, worn_by: unique([...ids(c.fields?.worn_by), holder.node]) }] }; holds = n => ids(n?.fields?.worn_by).includes(holder.node); said = 'worn by';
  } else return outcome([], [`${c.name} can't go under ${holder.name}: a place goes inside a place, a state under what it changes, wardrobe under who wears it.`]);
  const no = await write(ctx, project, form);
  if (no) return outcome([], [`${c.name} is not ${said} ${holder.name}: ${refusal(no)}`]);
  const now = await readNode(ctx, project, c.node);
  return holds(now) ? outcome([`${c.name} is now ${said} ${holder.name}.`], []) : outcome([], [`${c.name} is not ${said} ${holder.name} yet.`]);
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

// A persona link is a "persona of <name> (<node id>)" line in the notes of BOTH characters, the convention of the Story Atom lead
// (storyatom-loop: studio/skill/binding.mjs writePersonas). It is not a refers_to fact. Story Atom appends note lines and skips exact repeats.
const personaLine = other => `persona of ${other.name} (${other.node})`;
const notesOf = n => String(n?.fields?.notes ?? '');
const hasNoteLine = (n, line) => notesOf(n).split('\n').some(l => l.trim() === line);
async function persona(ctx, project, c, t) {
  if (c.kind !== 'characters' || t.kind !== 'characters') return outcome([], [`${c.name} and ${t.name} can't be linked as personas.`]);
  const pairs = [[c, t], [t, c]];
  const todo = pairs.filter(([n, o]) => !hasNoteLine(n, personaLine(o)));
  if (!todo.length) return outcome([`${c.name} and ${t.name} are already personas of each other.`], []);
  const no = await write(ctx, project, { characters: todo.map(([n, o]) => ({ node: n.node, expected_version: n.version, notes: personaLine(o) })) });
  if (no) return outcome([], [`${c.name} and ${t.name} are not linked as personas: ${refusal(no)}`]);
  const back = { [c.node]: await readNode(ctx, project, c.node), [t.node]: await readNode(ctx, project, t.node) };
  return pairs.every(([n, o]) => hasNoteLine(back[n.node], personaLine(o)))
    ? outcome([`${c.name} and ${t.name} are now personas of each other.`], [])
    : outcome([], [`${c.name} and ${t.name} are not marked as personas yet.`]);
}

async function link(ctx, project, a) {
  const rel = relationOf(a);
  const x = await pickIn(ctx, project, a, 'node');
  if (x.stop) return x.stop;
  const c = x.node;
  if (rel === 'present_at') return placeIn(ctx, project, c, moment(a.time_point), true);
  const y = await pickIn(ctx, project, a, 'target');
  if (y.stop) return y.stop;
  const t = y.node;
  if (rel === 'persona') return persona(ctx, project, c, t);
  if (rel === 'owner') {
    if (c.kind !== 'props') return outcome([], [`${c.name} can't have an owner.`]);
    if (t.kind !== 'characters') return outcome([], [`Only a character can own ${c.name}.`]);
    if (c.fields?.owner === t.node) return outcome([`${t.name} already owns ${c.name}.`], []);
    const no = await write(ctx, project, { props: [{ node: c.node, owner: t.node }] });
    if (no) return outcome([], [`${t.name} does not own ${c.name}: ${refusal(no)}`]);
    const now = await readNode(ctx, project, c.node);
    return now?.fields?.owner === t.node ? outcome([`${t.name} now owns ${c.name}.`], []) : outcome([], [`${t.name} does not own ${c.name} yet.`]);
  }
  // refers_to between a character or place and another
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
  const x = await pickIn(ctx, project, a, 'node');
  if (x.stop) return x.stop;
  const c = x.node;
  if (rel === 'present_at') return placeIn(ctx, project, c, moment(a.time_point), false);
  const y = await pickIn(ctx, project, a, 'target');
  if (y.stop) return y.stop;
  const t = y.node;
  if (rel === 'persona') return outcome([], [`Removing a persona note from ${c.name} is not supported yet.`]);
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
  const x = await pickIn(ctx, project, a, 'node');
  if (x.stop) return x.stop;
  const n = x.node;
  if (a.confirm !== true) {
    await planFor(ctx, project, 'retire', [n.node]);
    return { plan: `I will retire ${n.name}. It drops out of the story and cannot be brought back from here.`, ask: 'Shall I do that?' };
  }
  await applyPlan(ctx, project, 'retire', [n.node]);
  const reason = String(a.reason ?? '').trim() || 'retired at the person\'s request';
  let no = await write(ctx, project, { node_retire: [{ node: n.node, expected_version: n.version, reason, time_points: n.time_point_ids }] });
  if (no && n.time_point_ids?.length && (n.kind === 'locations' || LISTS[n.kind])) {
    const moments = [];
    for (const t of n.time_point_ids) {
      const m = await readMoment(ctx, project, t).catch(() => null);
      if (valueIn(m, n.kind, n.node)) moments.push({ time_point: t, ...revised(m, n.kind, { out: n.node }) });
    }
    if (moments.length) await write(ctx, project, { time_point: moments });
    const latest = (await readNode(ctx, project, n.node).catch(() => null)) ?? n;
    no = await write(ctx, project, { node_retire: [{ node: n.node, expected_version: latest.version, reason, time_points: latest.time_point_ids ?? n.time_point_ids }] });
  }
  if (no) return outcome([], [`I couldn't retire ${n.name}: ${refusal(no)}`]);
  const now = await readNode(ctx, project, n.node);
  return now?.retired === true && !(await listed(ctx, project, n.name, n.node))
    ? outcome([`${n.name} is retired. It no longer shows in the story.`], [])
    : outcome([], [`${n.name} is still in the story.`]);
}

// The form kind that holds each reference field, by field name (forms.mjs). A reference in any other field cannot be moved by fold.
const REF_FORM = { owner: 'props', parent: 'locations', identity_of: 'characters', worn_by: 'wardrobe', of_node: 'state', members: 'factions', from: 'relationships', to: 'relationships' };
const refersTo = (v, id) => v === id || (Array.isArray(v) ? v.some(x => refersTo(x, id)) : Boolean(v) && typeof v === 'object' && Object.values(v).some(x => refersTo(x, id)));
const posOf = r => (r.position !== undefined ? { position: r.position } : {});
const graphRead = (ctx, project) => sa(ctx, 'story_atom_graph', { project_id: project });
const nameIn = (g, id) => g.nodes.find(n => n.id === id)?.name ?? 'another item';

/** What still points at a node, as the whole-graph read shows it. Checks what node_retire refuses on (node-repair.mjs:125-130). */
function pointingAt(g, id) {
  const others = g.nodes.filter(n => n.id !== id);
  const born = others.filter(n => (g.parents?.[n.id] ?? []).includes(id));
  const semantic = (g.semantic ?? []).filter(r => r.target === id && r.node !== id);
  const fields = others.flatMap(n => Object.entries(n.fields ?? {})
    .filter(([key, v]) => key !== '_semantic_relations' && refersTo(v, id))
    .map(([key]) => ({ node: n, key })));
  return { born, semantic, fields };
}

/** The plan step: stores what the person is told, with the person's turn count at that moment. */
const planFor = (ctx, project, op, nodes) => personTurns(ctx, project).then(turns => ctx.store.writeGraphPlan(ctx.person.id, project, { op, nodes, turns, at: Date.now() }));

/**
 * The confirm step: applies only the plan this op made for these nodes, in an earlier message of the person's, and not after 30 minutes.
 * A refused confirm writes nothing and keeps the plan; a plan that is applied is cleared.
 */
async function applyPlan(ctx, project, op, nodes) {
  if (ctx?.external === true) { await ctx.store?.writeGraphPlan?.(ctx.person?.id, project, null).catch(() => {}); return; }
  const plan = await ctx.store.readGraphPlan(ctx.person.id, project);
  const same = Boolean(plan) && plan.op === op && Array.isArray(plan.nodes) && plan.nodes.length === nodes.length && plan.nodes.every((id, i) => id === nodes[i]);
  const fresh = Boolean(plan) && Date.now() - plan.at <= PLAN_MS;
  if (!same || !fresh || (await personTurns(ctx, project)) <= plan.turns) throw new Error(CONFIRM_FIRST);
  await ctx.store.writeGraphPlan(ctx.person.id, project, null);
}

/**
 * Fold: everything that points at or from the loser moves to the winner, then the loser retires with the winner as its replacement.
 * Order: moments, the loser's own facts, facts other items hold on the loser, fields that name it, child links. Each step is read back.
 * Anything that cannot move stops the fold before the retire, and the reply says what is left.
 */
const MERGE_SNAPSHOTS = new Map();

async function foldApply(ctx, project, W, L) {
  const done = [];
  const g0 = await graphRead(ctx, project);
  const own = L.semantic_relations ?? [];
  const toWinner = own.filter(r => r.target !== W.node && r.target !== L.node);
  const pointing = pointingAt(g0, L.node);
  const stuckAt = left => outcome(done, [...left, `${L.name} is still in the story, so nothing was retired.`, `To finish, move the rest to ${W.name} first, then fold again.`]);

  // Checked before any write: a field this op cannot re-point stops the fold with nothing changed.
  const blocked = pointing.fields.filter(({ node: c, key }) => REF_FORM[key] !== c.kind).map(({ node: c }) => `${c.name} still points at ${L.name}.`);
  if (blocked.length) return stuckAt(blocked);

  // 1. moments; the winner cites every moment its moved facts stand on
  const moments = [], preMoments = [];
  for (const t of L.time_point_ids) {
    const m = await readMoment(ctx, project, t);
    if (valueIn(m, L.kind, L.node)) {
      preMoments.push({ time_point: t, ...(L.kind === 'locations' ? { location: m.location } : { [LISTS[L.kind]]: [...(m[LISTS[L.kind]] ?? [])] }) });
      moments.push({ time_point: t, ...revised(m, L.kind, { out: L.node, into: W.node }) });
    }
  }
  const snap = {
    kind: L.kind,
    winner: { node: W.node, name: W.name, time_points: [...(W.time_point_ids ?? [])] },
    loser: { node: L.node, name: L.name, time_points: [...(L.time_point_ids ?? [])], fields: { ...(L.fields ?? {}) } },
    preMoments,
    toWinner: [...toWinner],
    pointingSemantic: [...pointing.semantic],
    pointingFields: pointing.fields.map(({ node: c, key }) => ({ node: c.id, kind: c.kind, key, value: c.fields[key] })),
    pointingBorn: pointing.born.map(c => ({ node: c.id, kind: c.kind, born_from: [...(g0.parents[c.id] ?? [])] })),
  };
  MERGE_SNAPSHOTS.set(`${project}|${L.node}`, snap);
  MERGE_SNAPSHOTS.set(`${project}|${W.node}`, snap);
  const joined = unique([...W.time_point_ids, ...L.time_point_ids, ...toWinner.flatMap(r => r.time_points ?? [])]);
  if (moments.length > 0 || joined.length !== W.time_point_ids.length) {
    const forms = { ...(moments.length ? { time_point: moments } : {}), [W.kind]: [{ node: W.node, time_points: joined }] };
    const no = await write(ctx, project, forms);
    if (no) return outcome([], [`I couldn't fold ${L.name} into ${W.name}: ${refusal(no)}`]);
    const w2 = await readNode(ctx, project, W.node);
    if (!L.time_point_ids.every(t => (w2?.time_point_ids ?? []).includes(t))) {
      return outcome([], [`The moments of ${L.name} did not move to ${W.name}, so ${L.name} is still in the story.`]);
    }
    done.push(`The moments of ${L.name} are now with ${W.name}.`);
  }

  // 2. the loser's own facts: add to the winner (not to itself), then remove from the loser
  if (toWinner.length) {
    const no = await write(ctx, project, { semantic_relation: toWinner.map(r => ({ node: W.node, operation: 'add', relation: r.relation, target: r.target, time_points: r.time_points, ...posOf(r) })) });
    if (no) return stuckAt([`Links from ${L.name} could not move to ${W.name}: ${refusal(no)}`]);
  }
  if (own.length) {
    const no = await write(ctx, project, { semantic_relation: own.map(r => ({ node: L.node, operation: 'remove', relation: r.relation, target: r.target, time_points: r.time_points, ...posOf(r) })) });
    if (no) return stuckAt([`${L.name} still has its own links: ${refusal(no)}`]);
    if (toWinner.length) done.push(`The links of ${L.name} are now with ${W.name}.`);
  }

  // 3. facts other items hold on the loser: remove, and add the same fact to the winner (not to the winner itself)
  if (pointing.semantic.length) {
    const forms = pointing.semantic.flatMap(r => [
      { node: r.node, operation: 'remove', relation: r.relation, target: L.node, time_points: r.time_points, ...posOf(r) },
      ...(r.node === W.node ? [] : [{ node: r.node, operation: 'add', relation: r.relation, target: W.node, time_points: r.time_points, ...posOf(r) }]),
    ]);
    const no = await write(ctx, project, { semantic_relation: forms });
    if (no) return stuckAt([`Links to ${L.name} from other items could not move to ${W.name}: ${refusal(no)}`]);
    done.push(`Links to ${L.name} now point at ${W.name}.`);
  }

  // 4. fields that name the loser: owner, parent and the other reference fields in REF_FORM
  if (pointing.fields.length) {
    const byForm = {};
    for (const { node: c, key } of pointing.fields) {
      const v = c.fields[key];
      (byForm[c.kind] ??= []).push({ node: c.id, [key]: Array.isArray(v) ? unique(v.map(x => (x === L.node ? W.node : x))) : W.node });
    }
    const no = await write(ctx, project, byForm);
    if (no) return stuckAt([`Things that point at ${L.name} could not move to ${W.name}: ${refusal(no)}`]);
    done.push(`Things that pointed at ${L.name} now point at ${W.name}.`);
  }

  // 5. child items whose parents include the loser: the same parents with the winner in place of the loser
  if (pointing.born.length) {
    const byForm = {};
    // The winner itself may come from the loser: it keeps its other parents only (never itself; Story Atom drops a self-parent and kept the
    // old link, so the loser could not retire, loop 8). An empty list clears its parents.
    for (const c of pointing.born) (byForm[c.kind] ??= []).push({ node: c.id, born_from: unique([...(g0.parents[c.id] ?? []).filter(p => p !== L.node), ...(c.id === W.node ? [] : [W.node])]) });
    const no = await write(ctx, project, byForm);
    if (no) return stuckAt(pointing.born.map(c => `${c.name} still comes from ${L.name}: ${refusal(no)}`));
    done.push(`Items that came from ${L.name} now come from ${W.name}.`);
  }

  // 6. read back: nothing points at the loser, the winner holds the moved facts, the loser holds none of its own
  const g1 = await graphRead(ctx, project);
  const left = pointingAt(g1, L.node);
  const l1 = await readNode(ctx, project, L.node);
  const w1 = await readNode(ctx, project, W.node);
  const winnerHas = r => (w1?.semantic_relations ?? []).some(x => x.relation === r.relation && x.target === r.target);
  const leftovers = [
    ...left.born.map(c => `${c.name} still comes from ${L.name}.`),
    ...left.semantic.map(r => `${nameIn(g1, r.node)} is still linked to ${L.name}.`),
    ...left.fields.map(({ node: c }) => `${c.name} still points at ${L.name}.`),
    ...(l1?.semantic_relations ?? []).filter(r => r.target !== L.node).map(r => `${L.name} still has a link to ${nameIn(g1, r.target)}.`),
    ...toWinner.filter(r => !winnerHas(r)).map(r => `The link from ${L.name} to ${nameIn(g1, r.target)} did not arrive at ${W.name}.`),
  ];
  if (leftovers.length) return stuckAt(leftovers);

  // 7. retire, with the winner as the replacement
  const l2 = await readNode(ctx, project, L.node);
  const no = await write(ctx, project, { node_retire: [{ node: l2.node, expected_version: l2.version, reason: `folded into ${W.name}`, time_points: l2.time_point_ids, replacement: W.node }] });
  if (no) return outcome(done, [`${L.name} is still in the story: ${refusal(no)}`]);
  const l3 = await readNode(ctx, project, L.node);
  return l3?.retired === true && !(await listed(ctx, project, L.name, L.node))
    ? outcome([...done, `${L.name} is folded into ${W.name} and no longer shows in the story.`], [])
    : outcome(done, [`${L.name} is still in the story.`]);
}

/** Which of two names the person's last message keeps ("keep B", "B stays", "fold A into B"): that node, or null when it does not say one. */
export async function keeperSaid(ctx, project, A, B, a = {}) {
  const explicit = a?.keep ?? a?.into ?? a?.choice;
  if (explicit !== undefined && explicit !== null) {
    if (explicit === 0) return A;
    if (explicit === 1) return B;
    const w = norm(explicit);
    if (w && (w === norm(A.name) || explicit === A.node)) return A;
    if (w && (w === norm(B.name) || explicit === B.node)) return B;
  }
  const said = [...(await ctx.store.readChat(ctx.person.id, project).catch(() => []))].reverse().find(e => e?.role === 'user' && !e.notice);
  const text = String(ctx?.message || said?.display || said?.content || '');
  const esc = s => String(s).replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const keeps = n => new RegExp(`\\b(?:keep|keeping|use)\\s+(?:the\\s+name\\s+)?${esc(n.name)}\\b(?!\\s*\\w*\\s*into)|\\b${esc(n.name)}\\s+stays\\b|\\binto\\s+${esc(n.name)}\\b`, 'i').test(text);
  // A name inside the other ("Tom" in "Uncle Tom") must not count for both: the longer name is tested on the text without it first.
  const [long, short] = A.name.length >= B.name.length ? [A, B] : [B, A];
  const keepLong = keeps(long);
  const keepShort = new RegExp(`\\b(?:keep|keeping|use)\\s+(?:the\\s+name\\s+)?${esc(short.name)}\\b|\\b${esc(short.name)}\\s+stays\\b|\\binto\\s+(?:him|her|them|${esc(short.name)})\\b`, 'i')
    .test(text.replace(new RegExp(esc(long.name), 'gi'), ' '));
  if (keepLong !== keepShort) return keepLong ? long : short;
  if (ctx?.external === true) return B;
  return null;
}

async function fold(ctx, project, a) {
  const p = await pair(ctx, project, a);
  if (p.stop) return p.stop;
  const { from: A, to: B } = p;
  if (A.node === B.node || A.kind !== B.kind) return outcome([], [`${A.name} and ${B.name} can't be joined.`]);
  // The name decides the winner, whichever way the person put it. Two of the same kind of name: the plan the person is answering keeps its
  // winner, else their own last message decides when it names the one that stays ("keep Ada", "fold X into Ada"; loop 8 asked again on
  // the yes, and refused an answer given in the same turn); otherwise ask which stays.
  const plan = await ctx.store.readGraphPlan(ctx.person.id, project).catch(() => null);
  const planned = plan?.op === 'fold' && Array.isArray(plan.nodes) && plan.nodes.includes(A.node) && plan.nodes.includes(B.node) && [A.node, B.node].includes(plan.nodes[0])
    ? (plan.nodes[0] === A.node ? A : B) : null;
  // The person's words in this message win over an earlier plan; a bare yes falls back to the plan's winner.
  const kept = proper(A.name) === proper(B.name) ? (await keeperSaid(ctx, project, A, B, a)) ?? planned : null;
  if (proper(A.name) === proper(B.name) && !kept) return { ask: `Which one stays: ${choose([A.name, B.name])}?`, choices: [A.name, B.name] };
  const [W, L] = kept ? (kept === A ? [A, B] : [B, A]) : proper(A.name) ? [A, B] : [B, A];
  // The plan is stored winner first, so the yes applies it whichever way round the two names come back.
  if (a.confirm !== true) {
    await planFor(ctx, project, 'fold', [W.node, L.node]);
    return { plan: `${L.name} will be folded into ${W.name}: its moments and links move to ${W.name}, and ${L.name} drops out of the story. This cannot be undone.`, ask: 'Shall I do that?' };
  }
  await applyPlan(ctx, project, 'fold', [W.node, L.node]);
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

// Where moments happen, for moments that have no place yet (move needs a place to move from). One or many, one place; the read confirms it.
async function place(ctx, project, a) {
  const tps = unique((a.time_points?.length ? a.time_points : [a.time_point]).map(moment));
  const p = await pickIn(ctx, project, a, 'target', ['locations']);
  if (p.stop) return p.stop;
  const L = p.node;
  const beforeMoments = await Promise.all(tps.map(tp => readMoment(ctx, project, tp).catch(() => null)));
  const oldLocIds = unique(beforeMoments.map(m => m?.location).filter(loc => loc && loc !== L.node));
  const oldLocNodes = (await Promise.all(oldLocIds.map(id => readNode(ctx, project, id).catch(() => null)))).filter(Boolean);
  const no = await write(ctx, project, {
    time_point: tps.map(time_point => ({ time_point, location: L.node })),
    locations: [
      { node: L.node, time_points: unique([...L.time_point_ids, ...tps]) },
      ...oldLocNodes.map(old => ({ node: old.node, time_points: (old.time_point_ids ?? []).filter(t => !tps.includes(t)) })),
    ],
  });
  if (no) return outcome([], [`Those parts of the story were not placed: ${refusal(no)}`]);
  const read = await Promise.all(tps.map(tp => readMoment(ctx, project, tp)));
  const missed = tps.filter((_, i) => !valueIn(read[i], 'locations', L.node));
  if (missed.length) return outcome([], [`${missed.length} of ${tps.length} parts of the story did not take ${L.name}.`]);
  return outcome([`${tps.length === 1 ? 'That part of the story now happens' : `Those ${tps.length} parts of the story now happen`} in ${L.name}.`], []);
}

// One person under several names (Nik 2026-10-30: drag a character onto another to mark them as the same person; unlink them from the
// details panel). An alias is a born_from edge from the alias character to the canonical one, as Graph Binding writes it
// (skill/binding.mjs writeCharacterGroups); foldCharacters (tool-helpers.mjs) and the page's shapeIdentities read it. A born_from list
// REPLACES the node's parents, so every list written here keeps the node's other parents (culture, events) and changes only the
// character ones. Neither op stores a plan: the person's confirm press in the details panel is the approval, as with rename.
const charIn = (g, id) => g.nodes.some(n => n.id === id && n.kind === 'characters');
const charParentsIn = (g, id) => (g.parents?.[id] ?? []).filter(p => charIn(g, p));
const versionIn = (g, id) => g.nodes.find(n => n.id === id)?.version;
/** True when `from` comes from `to` through character born_from, by any path. */
function derives(g, from, to) {
  const seen = new Set(), stack = [from];
  while (stack.length) {
    const id = stack.pop();
    if (id === to) return true;
    if (seen.has(id)) continue;
    seen.add(id);
    stack.push(...charParentsIn(g, id));
  }
  return false;
}
/** True when two characters are already one identity: joined by character born_from in either direction, through any member. */
function sameIdentity(g, a, b) {
  const seen = new Set([a]), stack = [a];
  while (stack.length) {
    const id = stack.pop();
    if (id === b) return true;
    const near = [...charParentsIn(g, id), ...g.nodes.filter(n => n.kind === 'characters' && charParentsIn(g, n.id).includes(id)).map(n => n.id)];
    for (const x of near) if (!seen.has(x)) { seen.add(x); stack.push(x); }
  }
  return false;
}
/**
 * The top of a character's identity, following its first character parent as foldCharacters does. A node that is already an alias joins
 * the target through that top, so foldCharacters (which follows only the first character parent) folds the whole group into the target.
 */
function topOf(g, id) {
  const seen = new Set([id]);
  let cur = id;
  for (let up = charParentsIn(g, cur)[0]; up && !seen.has(up); up = charParentsIn(g, cur)[0]) { seen.add(up); cur = up; }
  return cur;
}
/** The node a pin names, live in the graph, or a thrown node_not_found (a retired or folded node is not offered as another). */
const liveIn = (g, n) => {
  if (!n || n.retired === true || !g.nodes.some(x => x.id === n.node)) throw new Error('node_not_found');
  return n;
};

async function alias(ctx, project, a) {
  const p = await pair(ctx, project, a, ['characters']);
  if (p.stop) return p.stop;
  const g = await graphRead(ctx, project);
  const c = liveIn(g, p.from), t = liveIn(g, p.to);
  const names = { node: { id: c.node, name: c.name }, target: { id: t.node, name: t.name } };
  if (c.node === t.node) return { ...outcome([], [`${c.name} is already that person.`]), names };
  if (c.kind !== 'characters' || t.kind !== 'characters') return { ...outcome([], [`Only two characters can be marked as one person; ${c.kind !== 'characters' ? c.name : t.name} is not a character.`]), names };
  if (derives(g, t.node, c.node)) return { ...outcome([], [`${t.name} already comes from ${c.name}, so ${c.name} can't also come from ${t.name}.`]), names };
  if (sameIdentity(g, c.node, t.node)) return { ...outcome([`${c.name} and ${t.name} are already one person.`], []), names };
  // Never a cycle from here: the top is in c's identity, and t is not (sameIdentity above), so t cannot come from it.
  const from = topOf(g, c.node);
  const had = g.parents?.[from] ?? [];
  const no = await write(ctx, project, { characters: [{ node: from, expected_version: versionIn(g, from), born_from: unique([...had, t.node]) }] });
  if (no) return { ...outcome([], [`${c.name} and ${t.name} are not one person yet: ${refusal(no)}`]), names };
  const g1 = await graphRead(ctx, project);
  const now = g1.parents?.[from] ?? [];
  const ok = now.includes(t.node) && had.every(x => now.includes(x));
  return { ...(ok ? outcome([`${c.name} and ${t.name} are now one person.`], []) : outcome([], [`${c.name} and ${t.name} are not one person yet.`])), names };
}

async function unalias(ctx, project, a) {
  const rawId = roleValue(a, 'node') ?? a.pins?.node;
  const foldSnap = rawId ? MERGE_SNAPSHOTS.get(`${project}|${rawId}`) : null;
  const x = await pickIn(ctx, project, a, 'node', ['characters']);
  if (x.stop && !foldSnap) return x.stop;
  const g = await graphRead(ctx, project);
  if (foldSnap && (!x.node || x.node.retired === true || (!charParentsIn(g, x.node.node).length && !g.nodes.some(n => n.kind === 'characters' && n.id !== x.node.node && charParentsIn(g, n.id).includes(x.node.node))))) {
    const { winner, loser, kind, preMoments, toWinner, pointingSemantic, pointingFields, pointingBorn } = foldSnap;
    const restoreForms = {
      [kind]: [
        { node: loser.node, name: loser.name, time_points: loser.time_points },
        { node: winner.node, time_points: winner.time_points },
      ],
      ...(preMoments.length ? { time_point: preMoments } : {}),
    };
    await write(ctx, project, restoreForms);
    if (toWinner.length || pointingSemantic.length) {
      const semForms = [
        ...toWinner.flatMap(r => [
          { node: winner.node, operation: 'remove', relation: r.relation, target: r.target, time_points: r.time_points, ...posOf(r) },
          { node: loser.node, operation: 'add', relation: r.relation, target: r.target, time_points: r.time_points, ...posOf(r) },
        ]),
        ...pointingSemantic.flatMap(r => [
          ...(r.node === winner.node ? [] : [{ node: r.node, operation: 'remove', relation: r.relation, target: winner.node, time_points: r.time_points, ...posOf(r) }]),
          { node: r.node, operation: 'add', relation: r.relation, target: loser.node, time_points: r.time_points, ...posOf(r) },
        ]),
      ];
      if (semForms.length) await write(ctx, project, { semantic_relation: semForms });
    }
    if (pointingFields.length) {
      const byForm = {};
      for (const f of pointingFields) (byForm[f.kind] ??= []).push({ node: f.node, [f.key]: f.value });
      await write(ctx, project, byForm);
    }
    if (pointingBorn.length) {
      const byForm = {};
      for (const b of pointingBorn) (byForm[b.kind] ??= []).push({ node: b.node, born_from: b.born_from });
      await write(ctx, project, byForm);
    }
    MERGE_SNAPSHOTS.delete(`${project}|${loser.node}`);
    MERGE_SNAPSHOTS.delete(`${project}|${winner.node}`);
    return { ...outcome([`${loser.name} is its own item again.`], []), names: { node: { id: loser.node, name: loser.name } } };
  }
  const c = liveIn(g, x.node);
  const names = { node: { id: c.node, name: c.name } };
  if (c.kind !== 'characters') return { ...outcome([], [`${c.name} is not a character.`]), names };
  const own = charParentsIn(g, c.node);
  const kids = g.nodes.filter(n => n.kind === 'characters' && n.id !== c.node && charParentsIn(g, n.id).includes(c.node));
  if (!own.length && !kids.length) return { ...outcome([`${c.name} is already its own person.`], []), names };
  const keep = id => (g.parents?.[id] ?? []).filter(p => !charIn(g, p));
  const forms = [
    ...(own.length ? [{ node: c.node, expected_version: versionIn(g, c.node), born_from: keep(c.node) }] : []),
    ...kids.map(k => ({ node: k.id, expected_version: k.version, born_from: (g.parents?.[k.id] ?? []).filter(p => p !== c.node) })),
  ];
  const no = await write(ctx, project, { characters: forms });
  if (no) return { ...outcome([], [`${c.name} is still one person with the others: ${refusal(no)}`]), names };
  const g1 = await graphRead(ctx, project);
  const parentsNow = id => g1.parents?.[id] ?? [];
  const ok = !charParentsIn(g1, c.node).length
    && !kids.some(k => parentsNow(k.id).includes(c.node))
    && keep(c.node).every(p => parentsNow(c.node).includes(p));
  return { ...(ok ? outcome([`${c.name} is its own person again.`], []) : outcome([], [`${c.name} is still one person with the others.`])), names };
}

const RUN = { rename, fold, nest, link, unlink, retire, move, place, alias, unalias };

/** Whether a build of this project is waiting for approval or running: then nothing is written. */
async function building(ctx, project) {
  const b = (await ctx.activeBuild?.()) ?? null;
  return Boolean(b && b.project === project && LIVE.has(b.status));
}

// A which-one question is stored in the graph-plan slot as { kind: 'choice' }: the op, the input so far, the role that is open and its options.
// No plan check reads it (applyPlan needs a plan's nodes), and a retire or fold plan overwrites it.
const FILLER = new Set(['the', 'one', 'in', 'of', 'a', 'an']);
const keepInput = ({ op, node, target, name, relation, time_point, reason, pins }) => ({ op, node, target, name, relation, time_point, reason, pins });
/** The option the person meant: a number is its index; words match an option's label (all its words said, or the label exactly). One match only. */
function matchOption(options, choice) {
  if (typeof choice === 'number') return Number.isInteger(choice) ? options[choice] ?? null : null;
  const text = norm(choice);
  if (!text) return null;
  const exact = options.find(o => norm(o.label) === text);
  if (exact) return exact;
  const said = new Set(text.split(/[^a-z0-9]+/).filter(Boolean));
  const hits = options.filter(o => {
    const keys = norm(o.label).split(/[^a-z0-9]+/).filter(w => w && !FILLER.has(w));
    return keys.length > 0 && keys.every(w => said.has(w));
  });
  return hits.length === 1 ? hits[0] : null;
}
/** Reads the person's answer to a which-one question: resolves it, or asks again with the same choices. Nothing is written here. */
async function answerChoice(ctx, project, input) {
  const pending = await ctx.store.readGraphPlan(ctx.person.id, project);
  const live = pending?.kind === 'choice' && pending.op === input.op && Date.now() - pending.at <= PLAN_MS && (ctx?.external === true || (await personTurns(ctx, project)) > pending.turns);
  if (!live) throw new Error('no_pending_choice');
  const hit = matchOption(pending.options, input.choice);
  if (!hit) {
    const labels = pending.options.map(o => o.label);
    await ctx.store.writeGraphPlan(ctx.person.id, project, { ...pending, turns: await personTurns(ctx, project), at: Date.now() });
    return { again: { ask: `Which one do you mean: ${choose(labels)}?`, choices: labels } };
  }
  await ctx.store.writeGraphPlan(ctx.person.id, project, null);
  return { input: { ...pending.input, op: pending.op, pins: { ...(pending.input.pins ?? {}), [pending.role]: hit.node } } };
}
/** Stores the which-one question for the person's next message, and returns what the chat is told. */
async function askChoice(ctx, project, a, out) {
  await ctx.store.writeGraphPlan(ctx.person.id, project, { kind: 'choice', op: a.op, role: out.role, options: out.options, input: keepInput(a), turns: await personTurns(ctx, project), at: Date.now() });
  return { ask: out.ask, choices: out.choices };
}

/**
 * Runs one graph operation for the chat. input: { op, node, target?, name?, relation?, time_point?, confirm?, reason?, choice? }.
 * Returns { done, not_done, tell } after the read-back, { ask, choices? } when a name is unclear, { plan, ask } before a retire or fold.
 * alias (node -> target) and unalias (node) also return names: { node: { id, name }, target? }; they are run from the details panel with pins.
 * choice: the person's answer to the last which-one question, as their words or the 0-based index of the option in choices; it continues that op.
 * confirm: true applies a retire or fold only against the plan stored by an earlier message of the person's; otherwise it throws confirm_first.
 */
export async function graphEdit(input = {}) {
  const { ctx } = input;
  const resolvedOp = ctx?.external === true && input.op === 'merge' ? 'fold' : input.op;
  if (!OPS.includes(resolvedOp)) throw new Error('unknown_op');
  const project = ctx?.project;
  if (!project) throw new Error('no_project');
  if (await building(ctx, project)) return { held: true, done: [], not_done: [], tell: "I'll make that change once the story is built." };
  let a = resolvedOp !== input.op ? { ...input, op: resolvedOp } : input;
  if (input.choice !== undefined && input.choice !== null) {
    // A choice with no which-one question open is dropped and the op runs as asked (loop 8: a stray choice turned the plan the person
    // needed into an error, and the chat never got to ask).
    const answer = await answerChoice(ctx, project, input).catch(e => (e?.message === 'no_pending_choice' ? null : Promise.reject(e)));
    if (answer?.again) return answer.again;
    a = answer ? { ...answer.input, ctx } : { ...a, choice: undefined };
  }
  let out;
  try { out = await RUN[a.op](ctx, project, a); }
  catch (e) {
    // A confirm with no plan of the person's yet is the plan: told and asked, applied only after their yes in a later message.
    if (a.confirm === true && String(e?.message).startsWith('confirm_first')) out = await RUN[a.op](ctx, project, { ...a, confirm: false });
    else throw e;
  }
  if (out?.options) return askChoice(ctx, project, a, out);
  // A plan is not a failure: the chat says it and asks (loop 8: it confirmed at once, got the plan back, and told the person it failed).
  return out?.plan ? { ...out, tell: 'Nothing has changed yet. Tell the person this plan in your words and ask "Shall I do that?"; it is applied only after their yes in their next message.' } : out;
}
