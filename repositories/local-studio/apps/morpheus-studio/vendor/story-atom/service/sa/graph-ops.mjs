// High-level authoritative graph operations (rename, fold, nest, link, unlink, retire, move, place, alias, unalias)
// owned natively by Story Atom and executed via story_atom_change.
import { find, readNode, readGraph } from './reads.mjs';
import { changeGraph } from './pass.mjs';
import { sameAsCanon } from './same-as.mjs';
import { PERSONA_PHYSICAL } from './semantics.mjs';

export const GRAPH_OPS = Object.freeze(['rename', 'fold', 'nest', 'link', 'unlink', 'retire', 'move', 'place', 'alias', 'unalias', 'persona', 'unpersona']);
const RELATIONS = ['refers_to', 'persona', 'owner', 'present_at', 'worn_by', 'wears'];
const REF_KINDS = ['characters', 'locations'];
const LISTS = { characters: 'cast', props: 'props' };
const MOMENT = /^time_point_\w+$/;
const NEST_CHILD = ['locations', 'state', 'wardrobe'];
const NEST_HOLDER = ['locations', 'characters', 'props', 'wardrobe'];
const STATE_BASES = ['characters', 'locations', 'props', 'wardrobe'];
const REF_FORM = { owner: 'props', parent: 'locations', identity_of: 'characters', worn_by: 'wardrobe', of_node: 'state', members: 'factions', from: 'relationships', to: 'relationships' };

const idOf = n => n?.node ?? n?.id;
const norm = s => String(s ?? '').trim().toLowerCase();
const unique = xs => [...new Set(xs)];
const ids = v => (Array.isArray(v) ? v : typeof v === 'string' && v ? [v] : []);
const proper = name => { const s = String(name ?? '').trim(); return /^[A-Z]/.test(s) && !/^(A|An|The)\s/.test(s); };
const outcome = (done, not_done) => ({ done, not_done, tell: [...done, ...not_done].join(' ') });
const choose = names => (names.length <= 1 ? names.join('') : `${names.slice(0, -1).join(', ')} or ${names[names.length - 1]}`);

function refusal(entry) {
  const m = JSON.stringify(entry ?? {});
  if (/write_conflict|version changed/i.test(m)) return 'the story changed while working.';
  if (/Incoming references/i.test(m)) return 'other parts of the story still link to it.';
  if (/Linked media/i.test(m)) return 'it has pictures attached.';
  return 'the graph would not take that change.';
}

async function getNode(store, project, id) {
  const r = await readNode(store, project, id).catch(() => null);
  return r?.node ? { ...r.node, semantic_relations: r.semantic_relations ?? [] } : null;
}

async function getMoment(store, project, id) {
  const r = await readNode(store, project, id).catch(() => null);
  return r?.time_points?.find(t => t.time_point === id) ?? null;
}

async function writeForms(store, project, forms, written_by = 'system') {
  const res = await changeGraph(store, { project_id: project, forms, written_by });
  return (res?.rejected ?? [])[0] ?? null;
}

async function findNamed(store, project, name) {
  const res = await find(store, project, { query: name }).catch(() => null);
  return (Array.isArray(res?.nodes) ? res.nodes : []).filter(idOf);
}

const listed = async (store, project, name, id) => (await findNamed(store, project, name)).some(n => idOf(n) === id);
const relationsOf = n => n?.semantic_relations ?? n?.fields?._semantic_relations ?? [];
const linked = (src, tgt) => relationsOf(src).some(r => r.relation === 'refers_to' && r.target === tgt.node);
const valueIn = (m, kind, id) => (m ? (kind === 'locations' ? m.location === id : (m[LISTS[kind]] ?? []).includes(id)) : false);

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

async function pick(store, project, name, role = 'node', pin = null, kinds = null) {
  if (pin) {
    const chosen = await getNode(store, project, pin);
    if (chosen) return { node: chosen };
  }
  const want = String(name ?? '').trim();
  if (!want) throw new Error('name_required');
  const all = await findNamed(store, project, want);
  const fit = kinds ? all.filter(n => kinds.includes(n.kind)) : all;
  const found = fit.length ? fit : all;
  const bare = s => norm(s).replace(/^(?:the|a|an)\s+/, '');
  const same = found.filter(n => norm(n.name) === norm(want) || idOf(n) === want);
  const exact = same.length ? same : found.filter(n => bare(n.name) === bare(want));
  if (exact.length === 1) {
    const full = await getNode(store, project, idOf(exact[0]));
    if (full) return { node: full };
  }
  if (!exact.length && /^[a-z][a-z0-9]*(_[a-z0-9]+)+$/.test(want)) {
    const byId = await getNode(store, project, want);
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

const roleValue = (a, role) => role === 'node' ? (a.node ?? a.merge ?? a.from ?? a.source) : role === 'target' ? (a.target ?? a.into ?? a.keep ?? a.to) : a[role];
const pickIn = (store, project, a, role, kinds = null) => pick(store, project, roleValue(a, role), role, a.pins?.[role] ?? null, kinds);

async function pair(store, project, a, kinds = null) {
  let x = await pickIn(store, project, a, 'node', kinds);
  if (x.stop && !x.stop.options) return x;
  const y = await pickIn(store, project, a, 'target', kinds ?? (x.node ? [x.node.kind] : null));
  if (x.stop && y.node && !kinds) x = await pickIn(store, project, a, 'node', [y.node.kind]);
  if (x.stop) return x;
  if (y.stop) return y;
  return { from: x.node, to: y.node };
}

async function rename(store, project, a, written_by) {
  const x = await pickIn(store, project, a, 'node');
  if (x.stop) return x.stop;
  const n = x.node;
  const to = String(a.name ?? '').trim();
  if (!to) throw new Error('name_required');
  const no = await writeForms(store, project, { [n.kind]: [{ node: n.node, name: to }] }, written_by);
  if (no) return outcome([], [`The name did not change: ${refusal(no)}`]);
  const now = await getNode(store, project, n.node);
  return now?.name === to ? outcome([`It is now called ${to}.`], []) : outcome([], [`The name did not change; it is still ${now?.name ?? n.name}.`]);
}

async function nest(store, project, a, written_by) {
  const x = await pickIn(store, project, a, 'node', NEST_CHILD);
  if (x.stop) return x.stop;
  const holderKinds = { locations: ['locations'], state: STATE_BASES, wardrobe: ['characters'] }[x.node.kind] ?? NEST_HOLDER;
  const y = await pickIn(store, project, a, 'target', holderKinds);
  if (y.stop) return y.stop;
  const c = x.node, holder = y.node;
  if (holder.node === c.node) return outcome([], [`${c.name} can't hold itself.`]);
  let form, holds, said;
  if (c.kind === 'locations' && holder.kind === 'locations') {
    if (c.fields?.parent === holder.node) return outcome([`${c.name} is already inside ${holder.name}.`], []);
    for (let up = holder, seen = new Set(); up?.fields?.parent && !seen.has(up.node) && seen.size < 50; up = await getNode(store, project, up.fields.parent)) {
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
  const no = await writeForms(store, project, form, written_by);
  if (no) return outcome([], [`${c.name} is not ${said} ${holder.name}: ${refusal(no)}`]);
  const now = await getNode(store, project, c.node);
  return holds(now) ? outcome([`${c.name} is now ${said} ${holder.name}.`], []) : outcome([], [`${c.name} is not ${said} ${holder.name} yet.`]);
}

async function placeIn(store, project, c, tpOrTps, on, written_by) {
  const tps = Array.isArray(tpOrTps) ? unique(tpOrTps.map(moment)) : [moment(tpOrTps)];
  const tp = tps[0];
  if (c.kind === 'wardrobe' || c.kind === 'state') {
    for (const t of tps) {
      const m = await getMoment(store, project, t);
      if (!m) return outcome([], ["I can't find that part of the story."]);
    }
    const curTps = c.time_point_ids ?? [];
    if (tps.length === 1 && curTps.includes(tp) === on) {
      return on ? outcome([`${c.name} is already in that part of the story.`], []) : outcome([], [`${c.name} is not in that part of the story.`]);
    }
    const nextTps = on ? unique([...curTps, ...tps]) : curTps.filter(t => !tps.includes(t));
    const no = await writeForms(store, project, { [c.kind]: [{ node: c.node, time_points: nextTps }] }, written_by);
    if (no) return outcome([], [`That did not change: ${refusal(no)}`]);
    const nowNode = await getNode(store, project, c.node);
    const nowHas = tps.every(t => (nowNode?.time_point_ids ?? []).includes(t));
    if ((on && !nowHas) || (!on && tps.some(t => (nowNode?.time_point_ids ?? []).includes(t)))) {
      return outcome([], [`${c.name} did not change in that part of the story.`]);
    }
    return on ? outcome([`${c.name} is now in that part of the story.`], []) : outcome([`${c.name} is no longer in that part of the story.`], []);
  }
  if (!(c.kind === 'locations' || LISTS[c.kind])) return outcome([], [`${c.name} can't be placed in a part of the story.`]);
  const m = await getMoment(store, project, tp);
  if (!m) return outcome([], ["I can't find that part of the story."]);
  if (valueIn(m, c.kind, c.node) === on) {
    return on ? outcome([`${c.name} is already in that part of the story.`], []) : outcome([], [`${c.name} is not in that part of the story.`]);
  }
  const no = await writeForms(store, project, {
    time_point: [{ time_point: tp, ...revised(m, c.kind, on ? { into: c.node } : { out: c.node }) }],
    [c.kind]: [{ node: c.node, time_points: on ? unique([...c.time_point_ids, tp]) : c.time_point_ids.filter(t => t !== tp) }],
  }, written_by);
  if (no) return outcome([], [`That did not change: ${refusal(no)}`]);
  const m2 = await getMoment(store, project, tp);
  const now = m2 ? valueIn(m2, c.kind, c.node) : null;
  if (now !== on) return outcome([], [`${c.name} did not change in that part of the story.`]);
  return on ? outcome([`${c.name} is now in that part of the story.`], []) : outcome([`${c.name} is no longer in that part of the story.`], []);
}

// PERSONA (WP1): an on-screen identity and the performer behind it stay two character nodes. The link is stored twice, both visible:
// the persona_of semantic relation on the persona (physical, revealed_at, the persona's time points) and fields.persona_of.
const personaRel = n => relationsOf(n).find(r => r.relation === 'persona_of') ?? null;
async function personaApply(store, project, c, t, a, written_by) {
  if (c.kind !== 'characters' || t.kind !== 'characters') return outcome([], [`${c.name} and ${t.name} can't be linked as persona and performer.`]);
  if (c.node === t.node) return outcome([], [`${c.name} can't be its own performer.`]);
  const physical = a.physical === undefined ? undefined : PERSONA_PHYSICAL.includes(a.physical) ? a.physical : null;
  if (physical === null) return outcome([], ['physical is same_body or transformed.']);
  const revealed_at = a.revealed_at === undefined ? undefined : (a.revealed_at === null || a.revealed_at === '' ? null : moment(a.revealed_at));
  const tps = a.time_points?.length ? unique(a.time_points.map(moment)) : (c.time_point_ids ?? []);
  const had = personaRel(c);
  const rels = [];
  if (had && had.target !== t.node) rels.push({ node: c.node, operation: 'remove', relation: 'persona_of', target: had.target, time_points: had.time_points ?? [] });
  rels.push({ node: c.node, operation: 'add', relation: 'persona_of', target: t.node, time_points: tps,
    ...(physical ? { physical } : {}), ...(revealed_at !== undefined ? { revealed_at } : {}) });
  let no = await writeForms(store, project, { characters: [{ node: c.node, persona_of: t.node }] }, written_by);
  if (!no) no = await writeForms(store, project, { semantic_relation: rels }, written_by);
  if (no) return outcome([], [`${c.name} is not linked to ${t.name}: ${refusal(no)}`]);
  const now = await getNode(store, project, c.node);
  const r = personaRel(now);
  return r?.target === t.node && now?.fields?.persona_of === t.node
    ? outcome([`${c.name} is now a persona of ${t.name}${r.physical ? ` (${r.physical === 'same_body' ? 'same body, different look' : 'a different face and body on screen'})` : ''}${r.revealed_at ? `, revealed at ${r.revealed_at}` : ''}.`], [])
    : outcome([], [`${c.name} is not marked as a persona of ${t.name} yet.`]);
}
async function personaOp(store, project, a, written_by) {
  const x = await pickIn(store, project, a, 'node', ['characters']);
  if (x.stop) return x.stop;
  const y = await pickIn(store, project, a, 'target', ['characters']);
  if (y.stop) return y.stop;
  return personaApply(store, project, x.node, y.node, a, written_by);
}
async function unpersonaOp(store, project, a, written_by) {
  const x = await pickIn(store, project, a, 'node', ['characters']);
  if (x.stop) return x.stop;
  const c = x.node, r = personaRel(c);
  if (!r && !c.fields?.persona_of) return outcome([`${c.name} is not a persona of anyone.`], []);
  if (r) {
    const no = await writeForms(store, project, { semantic_relation: [{ node: c.node, operation: 'remove', relation: 'persona_of', target: r.target, time_points: r.time_points ?? [] }] }, written_by);
    if (no) return outcome([], [`${c.name} is still a persona: ${refusal(no)}`]);
  }
  if (c.fields?.persona_of) {
    const no = await writeForms(store, project, { characters: [{ node: c.node, persona_of: '' }] }, written_by);
    if (no) return outcome([], [`${c.name} is still a persona: ${refusal(no)}`]);
  }
  const now = await getNode(store, project, c.node);
  return !personaRel(now) && !now?.fields?.persona_of ? outcome([`${c.name} is no longer a persona of anyone.`], []) : outcome([], [`${c.name} is still a persona.`]);
}

async function link(store, project, a, written_by) {
  const rel = relationOf(a);
  const x = await pickIn(store, project, a, 'node');
  if (x.stop) return x.stop;
  const c = x.node;
  if (rel === 'present_at') return placeIn(store, project, c, a.time_points?.length ? a.time_points : a.time_point, true, written_by);
  const y = await pickIn(store, project, a, 'target');
  if (y.stop) return y.stop;
  const t = y.node;
  if (rel === 'persona') return personaApply(store, project, c, t, a, written_by);
  if (rel === 'worn_by' || rel === 'wears') {
    const w = c.kind === 'wardrobe' ? c : t.kind === 'wardrobe' ? t : null;
    const ch = c.kind === 'characters' ? c : t.kind === 'characters' ? t : null;
    if (!w || !ch) return outcome([], [`${c.name} and ${t.name} can't be linked as wardrobe and character.`]);
    const extraTps = a.time_points?.length ? unique(a.time_points.map(moment)) : a.time_point ? [moment(a.time_point)] : [];
    const nextWornBy = unique([...ids(w.fields?.worn_by), ch.node]);
    const nextTps = extraTps.length ? unique([...(w.time_point_ids ?? []), ...extraTps]) : undefined;
    if (ids(w.fields?.worn_by).includes(ch.node) && (!nextTps || nextTps.length === (w.time_point_ids ?? []).length)) {
      return outcome([`${ch.name} already wears ${w.name}.`], []);
    }
    const no = await writeForms(store, project, {
      wardrobe: [{ node: w.node, worn_by: nextWornBy, ...(nextTps ? { time_points: nextTps } : {}) }],
    }, written_by);
    if (no) return outcome([], [`${ch.name} does not wear ${w.name}: ${refusal(no)}`]);
    const now = await getNode(store, project, w.node);
    return ids(now?.fields?.worn_by).includes(ch.node) ? outcome([`${ch.name} now wears ${w.name}.`], []) : outcome([], [`${ch.name} does not wear ${w.name} yet.`]);
  }
  if (rel === 'owner') {
    if (c.kind !== 'props') return outcome([], [`${c.name} can't have an owner.`]);
    if (t.kind !== 'characters') return outcome([], [`Only a character can own ${c.name}.`]);
    if (c.fields?.owner === t.node) return outcome([`${t.name} already owns ${c.name}.`], []);
    const no = await writeForms(store, project, { props: [{ node: c.node, owner: t.node }] }, written_by);
    if (no) return outcome([], [`${t.name} does not own ${c.name}: ${refusal(no)}`]);
    const now = await getNode(store, project, c.node);
    return now?.fields?.owner === t.node ? outcome([`${t.name} now owns ${c.name}.`], []) : outcome([], [`${t.name} does not own ${c.name} yet.`]);
  }
  if (!REF_KINDS.includes(c.kind) || !REF_KINDS.includes(t.kind)) return outcome([], [`${c.name} and ${t.name} can't be linked that way.`]);
  if (!c.time_point_ids.length) return outcome([], [`${c.name} has no part of the story to tie the link to yet.`]);
  if (linked(c, t)) return outcome([`${c.name} is already linked to ${t.name}.`], []);
  const no = await writeForms(store, project, { semantic_relation: [{ node: c.node, operation: 'add', relation: 'refers_to', target: t.node, time_points: c.time_point_ids }] }, written_by);
  if (no) return outcome([], [`${c.name} is not linked to ${t.name}: ${refusal(no)}`]);
  const now = await getNode(store, project, c.node);
  return linked(now, t) ? outcome([`${c.name} is now linked to ${t.name}.`], []) : outcome([], [`${c.name} is not linked to ${t.name} yet.`]);
}

async function unlink(store, project, a, written_by) {
  const rel = relationOf(a);
  const x = await pickIn(store, project, a, 'node');
  if (x.stop) return x.stop;
  const c = x.node;
  if (rel === 'present_at') return placeIn(store, project, c, a.time_points?.length ? a.time_points : a.time_point, false, written_by);
  const y = await pickIn(store, project, a, 'target');
  if (y.stop) return y.stop;
  const t = y.node;
  if (rel === 'persona') return unpersonaOp(store, project, { ...a, pins: { node: c.node } }, written_by);
  if (rel === 'worn_by' || rel === 'wears') {
    const w = c.kind === 'wardrobe' ? c : t.kind === 'wardrobe' ? t : null;
    const ch = c.kind === 'characters' ? c : t.kind === 'characters' ? t : null;
    if (!w || !ch || !ids(w.fields?.worn_by).includes(ch.node)) return outcome([], [`${ch?.name ?? t.name} does not wear ${w?.name ?? c.name}.`]);
    const nextWornBy = ids(w.fields?.worn_by).filter(id => id !== ch.node);
    const no = await writeForms(store, project, { wardrobe: [{ node: w.node, worn_by: nextWornBy }] }, written_by);
    if (no) return outcome([], [`${ch.name} still wears ${w.name}: ${refusal(no)}`]);
    const now = await getNode(store, project, w.node);
    return ids(now?.fields?.worn_by).includes(ch.node) ? outcome([], [`${ch.name} still wears ${w.name}.`]) : outcome([`${ch.name} no longer wears ${w.name}.`], []);
  }
  if (rel === 'owner') {
    if (c.kind !== 'props' || c.fields?.owner !== t.node) return outcome([], [`${t.name} does not own ${c.name}.`]);
    const no = await writeForms(store, project, { props: [{ node: c.node, owner: '' }] }, written_by);
    if (no) return outcome([], [`${c.name} still has an owner: ${refusal(no)}`]);
    const now = await getNode(store, project, c.node);
    return now?.fields?.owner ? outcome([], [`${c.name} still has an owner.`]) : outcome([`${c.name} has no owner now.`], []);
  }
  if (!linked(c, t)) return outcome([], [`${c.name} is not linked to ${t.name}.`]);
  const no = await writeForms(store, project, { semantic_relation: [{ node: c.node, operation: 'remove', relation: 'refers_to', target: t.node, time_points: c.time_point_ids }] }, written_by);
  if (no) return outcome([], [`${c.name} is still linked to ${t.name}: ${refusal(no)}`]);
  const now = await getNode(store, project, c.node);
  return linked(now, t) ? outcome([], [`${c.name} is still linked to ${t.name}.`]) : outcome([`${c.name} is no longer linked to ${t.name}.`], []);
}

async function retire(store, project, a, written_by) {
  const x = await pickIn(store, project, a, 'node');
  if (x.stop) return x.stop;
  const n = x.node;
  if (a.confirm === false) {
    return { plan: `I will retire ${n.name}. It drops out of the story and cannot be brought back from here.`, ask: 'Shall I do that?' };
  }
  const reason = String(a.reason ?? '').trim() || "retired at the person's request";
  let no = await writeForms(store, project, { node_retire: [{ node: n.node, expected_version: n.version, reason, time_points: n.time_point_ids }] }, written_by);
  if (no && n.time_point_ids?.length && (n.kind === 'locations' || LISTS[n.kind])) {
    const moments = [];
    for (const t of n.time_point_ids) {
      const m = await getMoment(store, project, t);
      if (valueIn(m, n.kind, n.node)) moments.push({ time_point: t, ...revised(m, n.kind, { out: n.node }) });
    }
    if (moments.length) await writeForms(store, project, { time_point: moments }, written_by);
    const latest = (await getNode(store, project, n.node)) ?? n;
    no = await writeForms(store, project, { node_retire: [{ node: n.node, expected_version: latest.version, reason, time_points: latest.time_point_ids ?? n.time_point_ids }] }, written_by);
  }
  if (no) return outcome([], [`I couldn't retire ${n.name}: ${refusal(no)}`]);
  const now = await getNode(store, project, n.node);
  return now?.retired === true && !(await listed(store, project, n.name, n.node))
    ? outcome([`${n.name} is retired. It no longer shows in the story.`], [])
    : outcome([], [`${n.name} is still in the story.`]);
}

const refersTo = (v, id) => v === id || (Array.isArray(v) ? v.some(x => refersTo(x, id)) : Boolean(v) && typeof v === 'object' && Object.values(v).some(x => refersTo(x, id)));
const posOf = r => (r.position !== undefined ? { position: r.position } : {});
const nameIn = (g, id) => g.nodes.find(n => n.id === id)?.name ?? 'another item';

function pointingAt(g, id) {
  const others = g.nodes.filter(n => n.id !== id);
  const born = others.filter(n => (g.parents?.[n.id] ?? []).includes(id));
  const semantic = (g.semantic ?? []).filter(r => r.target === id && r.node !== id);
  const fields = others.flatMap(n => Object.entries(n.fields ?? {})
    .filter(([key, v]) => key !== '_semantic_relations' && refersTo(v, id))
    .map(([key]) => ({ node: n, key })));
  return { born, semantic, fields };
}

export const MERGE_SNAPSHOTS = new Map();

async function foldApply(store, project, W, L, written_by) {
  const done = [];
  const g0 = await readGraph(store, project);
  const own = L.semantic_relations ?? [];
  const toWinner = own.filter(r => r.target !== W.node && r.target !== L.node);
  const pointing = pointingAt(g0, L.node);
  const stuckAt = left => outcome(done, [...left, `${L.name} is still in the story, so nothing was retired.`, `To finish, move the rest to ${W.name} first, then fold again.`]);

  const blocked = pointing.fields.filter(({ node: c, key }) => REF_FORM[key] !== c.kind).map(({ node: c }) => `${c.name} still points at ${L.name}.`);
  if (blocked.length) return stuckAt(blocked);

  const moments = [], preMoments = [];
  for (const t of L.time_point_ids) {
    const m = await getMoment(store, project, t);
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
  const inheritedFields = {};
  for (const [k, v] of Object.entries(L.fields ?? {})) {
    if (!k.startsWith('_') && v !== undefined && v !== null && v !== '' && (W.fields?.[k] === undefined || W.fields?.[k] === null || W.fields?.[k] === '')) {
      inheritedFields[k] = v;
    }
  }
  const joined = unique([...W.time_point_ids, ...L.time_point_ids, ...toWinner.flatMap(r => r.time_points ?? [])]);
  if (moments.length > 0 || joined.length !== W.time_point_ids.length || Object.keys(inheritedFields).length > 0) {
    const forms = { ...(moments.length ? { time_point: moments } : {}), [W.kind]: [{ node: W.node, ...inheritedFields, time_points: joined }] };
    const no = await writeForms(store, project, forms, written_by);
    if (no) return outcome([], [`I couldn't fold ${L.name} into ${W.name}: ${refusal(no)}`]);
    const w2 = await getNode(store, project, W.node);
    if (!L.time_point_ids.every(t => (w2?.time_point_ids ?? []).includes(t))) {
      return outcome([], [`The moments of ${L.name} did not move to ${W.name}, so ${L.name} is still in the story.`]);
    }
    done.push(`The moments of ${L.name} are now with ${W.name}.`);
  }

  if (toWinner.length) {
    const no = await writeForms(store, project, { semantic_relation: toWinner.map(r => ({ node: W.node, operation: 'add', relation: r.relation, target: r.target, time_points: r.time_points, ...posOf(r) })) }, written_by);
    if (no) return stuckAt([`Links from ${L.name} could not move to ${W.name}: ${refusal(no)}`]);
  }
  if (own.length) {
    const no = await writeForms(store, project, { semantic_relation: own.map(r => ({ node: L.node, operation: 'remove', relation: r.relation, target: r.target, time_points: r.time_points, ...posOf(r) })) }, written_by);
    if (no) return stuckAt([`${L.name} still has its own links: ${refusal(no)}`]);
    if (toWinner.length) done.push(`The links of ${L.name} are now with ${W.name}.`);
  }

  if (pointing.semantic.length) {
    const forms = pointing.semantic.flatMap(r => [
      { node: r.node, operation: 'remove', relation: r.relation, target: L.node, time_points: r.time_points, ...posOf(r) },
      ...(r.node === W.node ? [] : [{ node: r.node, operation: 'add', relation: r.relation, target: W.node, time_points: r.time_points, ...posOf(r) }]),
    ]);
    const no = await writeForms(store, project, { semantic_relation: forms }, written_by);
    if (no) return stuckAt([`Links to ${L.name} from other items could not move to ${W.name}: ${refusal(no)}`]);
    done.push(`Links to ${L.name} now point at ${W.name}.`);
  }

  if (pointing.fields.length) {
    const byForm = {};
    for (const { node: c, key } of pointing.fields) {
      const v = c.fields[key];
      (byForm[c.kind] ??= []).push({ node: c.id, [key]: Array.isArray(v) ? unique(v.map(x => (x === L.node ? W.node : x))) : W.node });
    }
    const no = await writeForms(store, project, byForm, written_by);
    if (no) return stuckAt([`Things that point at ${L.name} could not move to ${W.name}: ${refusal(no)}`]);
    done.push(`Things that pointed at ${L.name} now point at ${W.name}.`);
  }

  if (pointing.born.length) {
    const byForm = {};
    for (const c of pointing.born) (byForm[c.kind] ??= []).push({ node: c.id, born_from: unique([...(g0.parents[c.id] ?? []).filter(p => p !== L.node), ...(c.id === W.node ? [] : [W.node])]) });
    const no = await writeForms(store, project, byForm, written_by);
    if (no) return stuckAt(pointing.born.map(c => `${c.name} still comes from ${L.name}: ${refusal(no)}`));
    done.push(`Items that came from ${L.name} now come from ${W.name}.`);
  }

  const g1 = await readGraph(store, project);
  const left = pointingAt(g1, L.node);
  const l1 = await getNode(store, project, L.node);
  const w1 = await getNode(store, project, W.node);
  const winnerHas = r => (w1?.semantic_relations ?? []).some(x => x.relation === r.relation && x.target === r.target);
  const leftovers = [
    ...left.born.map(c => `${c.name} still comes from ${L.name}.`),
    ...left.semantic.map(r => `${nameIn(g1, r.node)} is still linked to ${L.name}.`),
    ...left.fields.map(({ node: c }) => `${c.name} still points at ${L.name}.`),
    ...(l1?.semantic_relations ?? []).filter(r => r.target !== L.node).map(r => `${L.name} still has a link to ${nameIn(g1, r.target)}.`),
    ...toWinner.filter(r => !winnerHas(r)).map(r => `The link from ${L.name} to ${nameIn(g1, r.target)} did not arrive at ${W.name}.`),
  ];
  if (leftovers.length) return stuckAt(leftovers);

  const l2 = await getNode(store, project, L.node);
  const no = await writeForms(store, project, { node_retire: [{ node: l2.node, expected_version: l2.version, reason: `folded into ${W.name}`, time_points: l2.time_point_ids, replacement: W.node }] }, written_by);
  if (no) return outcome(done, [`${L.name} is still in the story: ${refusal(no)}`]);
  const l3 = await getNode(store, project, L.node);
  return l3?.retired === true && !(await listed(store, project, L.name, L.node))
    ? outcome([...done, `${L.name} is folded into ${W.name} and no longer shows in the story.`], [])
    : outcome(done, [`${L.name} is still in the story.`]);
}

async function fold(store, project, a, written_by) {
  const p = await pair(store, project, a);
  if (p.stop) return p.stop;
  const { from: A, to: B } = p;
  if (A.node === B.node || A.kind !== B.kind) return outcome([], [`${A.name} and ${B.name} can't be joined.`]);
  const explicit = a?.keep ?? a?.into ?? a?.choice;
  let kept = null;
  if (explicit !== undefined && explicit !== null) {
    if (explicit === 0) kept = A;
    else if (explicit === 1) kept = B;
    else if (norm(explicit) === norm(A.name) || explicit === A.node) kept = A;
    else if (norm(explicit) === norm(B.name) || explicit === B.node) kept = B;
  }
  const [W, L] = kept ? (kept === A ? [A, B] : [B, A]) : proper(A.name) && !proper(B.name) ? [A, B] : [B, A];
  if (a.confirm === false) {
    return { plan: `${L.name} will be folded into ${W.name}: its moments and links move to ${W.name}, and ${L.name} drops out of the story. This cannot be undone.`, ask: 'Shall I do that?' };
  }
  return foldApply(store, project, W, L, written_by);
}

async function move(store, project, a, written_by) {
  const p = await pair(store, project, a);
  if (p.stop) return p.stop;
  const { from: A, to: B } = p;
  const tp = moment(a.time_point);
  if (A.kind !== B.kind || A.node === B.node || !(A.kind === 'locations' || LISTS[A.kind])) {
    return outcome([], [`A part of the story can't move from ${A.name} to ${B.name}.`]);
  }
  if (!A.time_point_ids.includes(tp)) return outcome([], [`${A.name} is not in that part of the story.`]);
  const m = await getMoment(store, project, tp);
  if (!m) return outcome([], ["I can't find that part of the story."]);
  const no = await writeForms(store, project, {
    time_point: [{ time_point: tp, ...revised(m, A.kind, { out: A.node, into: B.node }) }],
    [A.kind]: [
      { node: A.node, time_points: A.time_point_ids.filter(t => t !== tp) },
      { node: B.node, time_points: unique([...B.time_point_ids, tp]) },
    ],
  }, written_by);
  if (no) return outcome([], [`The part of the story did not move: ${refusal(no)}`]);
  const a2 = await getNode(store, project, A.node);
  const b2 = await getNode(store, project, B.node);
  const m2 = await getMoment(store, project, tp);
  const ok = !(a2?.time_point_ids ?? []).includes(tp) && (b2?.time_point_ids ?? []).includes(tp) && valueIn(m2, A.kind, B.node) && !valueIn(m2, A.kind, A.node);
  return ok ? outcome([`That part of the story is now with ${B.name}, not ${A.name}.`], []) : outcome([], [`The part of the story did not move from ${A.name} to ${B.name}.`]);
}

async function place(store, project, a, written_by) {
  const tps = unique((a.time_points?.length ? a.time_points : [a.time_point]).map(moment));
  if (!roleValue(a, 'target') && roleValue(a, 'node')) {
    const x = await pickIn(store, project, a, 'node');
    if (x.stop) return x.stop;
    if (x.node.kind !== 'locations') {
      return placeIn(store, project, x.node, tps, true, written_by);
    }
    a = { ...a, target: x.node.node };
  }
  const p = await pickIn(store, project, a, 'target', ['locations']);
  if (p.stop) return p.stop;
  const L = p.node;
  const beforeMoments = await Promise.all(tps.map(tp => getMoment(store, project, tp)));
  const oldLocIds = unique(beforeMoments.map(m => m?.location).filter(loc => loc && loc !== L.node));
  const oldLocNodes = (await Promise.all(oldLocIds.map(id => getNode(store, project, id)))).filter(Boolean);
  const no = await writeForms(store, project, {
    time_point: tps.map(time_point => ({ time_point, location: L.node })),
    locations: [
      { node: L.node, time_points: unique([...L.time_point_ids, ...tps]) },
      ...oldLocNodes.map(old => ({ node: old.node, time_points: (old.time_point_ids ?? []).filter(t => !tps.includes(t)) })),
    ],
  }, written_by);
  if (no) return outcome([], [`Those parts of the story were not placed: ${refusal(no)}`]);
  const read = await Promise.all(tps.map(tp => getMoment(store, project, tp)));
  const missed = tps.filter((_, i) => !valueIn(read[i], 'locations', L.node));
  if (missed.length) return outcome([], [`${missed.length} of ${tps.length} parts of the story did not take ${L.name}.`]);
  return outcome([`${tps.length === 1 ? 'That part of the story now happens' : `Those ${tps.length} parts of the story now happen`} in ${L.name}.`], []);
}

const charIn = (g, id) => g.nodes.some(n => n.id === id && n.kind === 'characters');
const charParentsIn = (g, id) => (g.parents?.[id] ?? []).filter(p => charIn(g, p));
const versionIn = (g, id) => g.nodes.find(n => n.id === id)?.version;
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
function topOf(g, id) {
  const seen = new Set([id]);
  let cur = id;
  for (let up = charParentsIn(g, cur)[0]; up && !seen.has(up); up = charParentsIn(g, cur)[0]) { seen.add(up); cur = up; }
  return cur;
}
const liveIn = (g, n) => {
  if (!n || n.retired === true || !g.nodes.some(x => x.id === n.node)) throw new Error('node_not_found');
  return n;
};

// ALIAS (WP1): two character nodes are one person only through a STORED same_as relation (basis: agent), visible in reads and
// removable with unalias. A legacy character-to-character born_from (alias before WP1) is still undone by unalias.
const sameAsOut = n => relationsOf(n).filter(r => r.relation === 'same_as');
async function alias(store, project, a, written_by) {
  const p = await pair(store, project, a, ['characters']);
  if (p.stop) return p.stop;
  const g = await readGraph(store, project);
  const c = liveIn(g, p.from), t = liveIn(g, p.to);
  const names = { node: { id: c.node, name: c.name }, target: { id: t.node, name: t.name } };
  if (c.node === t.node) return { ...outcome([], [`${c.name} is already that person.`]), names };
  if (c.kind !== 'characters' || t.kind !== 'characters') return { ...outcome([], [`Only two characters can be marked as one person; ${c.kind !== 'characters' ? c.name : t.name} is not a character.`]), names };
  const canon = sameAsCanon(g.nodes, []);
  if (canon(c.node) === canon(t.node)) return { ...outcome([`${c.name} and ${t.name} are already one person.`], []), names };
  const no = await writeForms(store, project, { semantic_relation: [{ node: c.node, operation: 'add', relation: 'same_as', target: t.node, time_points: c.time_point_ids ?? [], basis: 'agent' }] }, written_by);
  if (no) return { ...outcome([], [`${c.name} and ${t.name} are not one person yet: ${refusal(no)}`]), names };
  const g1 = await readGraph(store, project);
  const c1 = sameAsCanon(g1.nodes, []);
  const ok = c1(c.node) === c1(t.node);
  return { ...(ok ? outcome([`${c.name} and ${t.name} are now one person.`], []) : outcome([], [`${c.name} and ${t.name} are not one person yet.`])), names };
}

async function unalias(store, project, a, written_by) {
  const rawId = roleValue(a, 'node') ?? a.pins?.node;
  const foldSnap = rawId ? MERGE_SNAPSHOTS.get(`${project}|${rawId}`) : null;
  const x = await pickIn(store, project, a, 'node', ['characters']);
  if (x.stop && !foldSnap) return x.stop;
  const g = await readGraph(store, project);
  const sameAsIn = id => g.nodes.filter(n => n.id !== id && sameAsOut(n).some(r => r.target === id));
  if (foldSnap && (!x.node || x.node.retired === true || (!charParentsIn(g, x.node.node).length && !sameAsOut(x.node).length && !sameAsIn(x.node.node).length && !g.nodes.some(n => n.kind === 'characters' && n.id !== x.node.node && charParentsIn(g, n.id).includes(x.node.node))))) {
    const { winner, loser, kind, preMoments, toWinner, pointingSemantic, pointingFields, pointingBorn } = foldSnap;
    const restoreForms = {
      [kind]: [
        { node: loser.node, name: loser.name, time_points: loser.time_points },
        { node: winner.node, time_points: winner.time_points },
      ],
      ...(preMoments.length ? { time_point: preMoments } : {}),
    };
    await writeForms(store, project, restoreForms, written_by);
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
      if (semForms.length) await writeForms(store, project, { semantic_relation: semForms }, written_by);
    }
    if (pointingFields.length) {
      const byForm = {};
      for (const f of pointingFields) (byForm[f.kind] ??= []).push({ node: f.node, [f.key]: f.value });
      await writeForms(store, project, byForm, written_by);
    }
    if (pointingBorn.length) {
      const byForm = {};
      for (const b of pointingBorn) (byForm[b.kind] ??= []).push({ node: b.node, born_from: b.born_from });
      await writeForms(store, project, byForm, written_by);
    }
    MERGE_SNAPSHOTS.delete(`${project}|${loser.node}`);
    MERGE_SNAPSHOTS.delete(`${project}|${winner.node}`);
    return { ...outcome([`${loser.name} is its own item again.`], []), names: { node: { id: loser.node, name: loser.name } } };
  }
  const c = liveIn(g, x.node);
  const names = { node: { id: c.node, name: c.name } };
  if (c.kind !== 'characters') return { ...outcome([], [`${c.name} is not a character.`]), names };
  // stored same_as first: this node's own same_as and every same_as that points at it
  const outRels = sameAsOut(c), inNodes = sameAsIn(c.node);
  if (outRels.length || inNodes.length) {
    const forms = [
      ...outRels.map(r => ({ node: c.node, operation: 'remove', relation: 'same_as', target: r.target, time_points: r.time_points ?? [] })),
      ...inNodes.flatMap(n => sameAsOut(n).filter(r => r.target === c.node).map(r => ({ node: n.id, operation: 'remove', relation: 'same_as', target: c.node, time_points: r.time_points ?? [] }))),
    ];
    const no = await writeForms(store, project, { semantic_relation: forms }, written_by);
    if (no) return { ...outcome([], [`${c.name} is still one person with the others: ${refusal(no)}`]), names };
  }
  const own = charParentsIn(g, c.node);
  const kids = g.nodes.filter(n => n.kind === 'characters' && n.id !== c.node && charParentsIn(g, n.id).includes(c.node));
  if (!own.length && !kids.length) {
    if (!outRels.length && !inNodes.length) return { ...outcome([`${c.name} is already its own person.`], []), names };
    const g2 = await readGraph(store, project);
    const c2 = sameAsCanon(g2.nodes, []);
    const ok = c2(c.node) === c.node && !g2.nodes.some(n => n.id !== c.node && c2(n.id) === c.node && inNodes.some(m => m.id === n.id));
    return { ...(ok ? outcome([`${c.name} is its own person again.`], []) : outcome([], [`${c.name} is still one person with the others.`])), names };
  }
  const keep = id => (g.parents?.[id] ?? []).filter(p => !charIn(g, p));
  const forms = [
    ...(own.length ? [{ node: c.node, expected_version: versionIn(g, c.node), born_from: keep(c.node) }] : []),
    ...kids.map(k => ({ node: k.id, expected_version: k.version, born_from: (g.parents?.[k.id] ?? []).filter(p => p !== c.node) })),
  ];
  const no = await writeForms(store, project, { characters: forms }, written_by);
  if (no) return { ...outcome([], [`${c.name} is still one person with the others: ${refusal(no)}`]), names };
  const g1 = await readGraph(store, project);
  const parentsNow = id => g1.parents?.[id] ?? [];
  const ok = !charParentsIn(g1, c.node).length
    && !kids.some(k => parentsNow(k.id).includes(c.node))
    && keep(c.node).every(p => parentsNow(c.node).includes(p));
  return { ...(ok ? outcome([`${c.name} is its own person again.`], []) : outcome([], [`${c.name} is still one person with the others.`])), names };
}

const OP_HANDLERS = { rename, fold, nest, link, unlink, retire, move, place, alias, unalias, persona: personaOp, unpersona: unpersonaOp };

export async function runGraphOp(store, { project_id, op, written_by = 'system', ...args }) {
  const resolved = op === 'merge' ? 'fold' : op;
  const fn = OP_HANDLERS[resolved];
  if (!fn) throw new Error('UNKNOWN_GRAPH_OP');
  return fn(store, project_id, args, written_by);
}
