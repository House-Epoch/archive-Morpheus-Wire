// EXP-001 offline check: the Round 1 parts of one project, and whether the finished graph's identities and parents can still be found.
// A same_as group of the finished graph is COVERED when its members are linked by parts that show both ends of a link (own or
// reference), so the joined answers can rebuild it. A parent is covered when the child's own part also shows the parent.
// Input: SNAP_DIR with timegraph.json (the graph binding first sees) and gold.json (the finished graph), from snapshot-rollback.mjs.
// No model calls, no store access. SWEEP=1 scores a grid of settings; otherwise one run with BLOCK_MAX / ANCHOR_CAP / REF_CAP / NEAR_CAP.
// Usage: node studio/skill/prefilter-report.mjs   (SNAP_DIR=<folder>)
import fs from 'node:fs';
import path from 'node:path';
import { indexGraph, nameFamilies } from './binding.mjs';
import { mentionClass } from './mentions.mjs';
import { headingOnly, smallestFirst } from './places.mjs';
import { planPools, BLOCK_MAX, ANCHOR_CAP, REF_CAP, NEAR_CAP, RARE_DF, NEARBY_NEAR } from './prefilter.mjs';

const DIR = process.env.SNAP_DIR || '.';
const load = f => JSON.parse(fs.readFileSync(path.join(DIR, f), 'utf8'));
const g = indexGraph(load('timegraph.json'));
const full = indexGraph(load('gold.json'));

const goldOf = kind => {
  const par = new Map(), find = x => { if (!par.has(x)) par.set(x, x); while (par.get(x) !== x) x = par.get(x); return x; };
  const links = [];
  for (const s of full.semantic) {
    if (s.relation !== 'same_as' || full.nodes.get(s.node)?.kind !== kind || full.nodes.get(s.target)?.kind !== kind) continue;
    links.push([s.node, s.target]);
    const a = find(s.node), b = find(s.target); if (a !== b) par.set(b, a);
  }
  const groups = new Map();
  for (const [a, b] of links) for (const x of [a, b]) { const r = find(x); if (!groups.has(r)) groups.set(r, new Set()); groups.get(r).add(x); }
  const parents = [];
  for (const n of full.byKind(kind)) { const p = n.fields?.parent; if (p && full.nodes.get(p)?.kind === kind) parents.push([n.id, p]); }
  return { links, groups: [...groups.values()], parents };
};
const GOLD = { locations: goldOf('locations'), props: goldOf('props') };

function evaluate(kind, opt) {
  const fam = kind === 'locations' ? nameFamilies(g) : { drop: new Set() };
  const listed = g.byKind(kind).filter(n => !fam.drop.has(n.id) && !(kind === 'locations' && headingOnly(n.name)));
  const ordered = kind === 'locations' ? smallestFirst(listed) : listed;
  const plan = planPools(g, ordered, { ...opt, ...(kind === 'locations' ? { isAnchor: n => mentionClass(n.name) === null } : { nearCap: 0 }) });
  const seen = plan.parts.map(p => new Set([...p.own, ...p.refs].map(n => n.id)));
  const ownPart = new Map();
  plan.parts.forEach((p, i) => p.own.forEach(n => ownPart.set(n.id, i)));
  const together = (a, b) => seen.some(s => s.has(a) && s.has(b));
  const gold = GOLD[kind];
  let covered = 0;
  const lost = [];
  for (const members of gold.groups) {
    const m = [...members].filter(x => ownPart.has(x));
    if (m.length < 2) { covered++; continue; }
    const q = [m[0]], reach = new Set([m[0]]);
    while (q.length) { const x = q.pop(); for (const y of m) if (!reach.has(y) && together(x, y)) { reach.add(y); q.push(y); } }
    if (reach.size === m.length) covered++; else lost.push(m.map(x => full.nodes.get(x)?.name).join(' | '));
  }
  const links = gold.links.filter(([a, b]) => !ownPart.has(a) || !ownPart.has(b) || together(a, b)).length;
  const pmiss = [];
  let pin = 0;
  for (const [c, p] of gold.parents) { if (!ownPart.has(c) || !ownPart.has(p) || seen[ownPart.get(c)].has(p)) pin++; else pmiss.push(`${full.nodes.get(c)?.name} -> ${full.nodes.get(p)?.name}`); }
  const sizes = plan.parts.map(p => p.own.length + p.refs.length);
  return {
    kind, listed: listed.length, parts: plan.parts.length, biggest_call: Math.max(...sizes), lines: sizes.reduce((a, b) => a + b, 0),
    groups: `${covered}/${gold.groups.length}`, links: `${links}/${gold.links.length}`, parents: `${pin}/${gold.parents.length}`,
    ok: covered === gold.groups.length && pin === gold.parents.length, lost, pmiss, plan,
  };
}

const row = r => [r.kind.padEnd(9), String(r.opt).padEnd(46), String(r.parts).padStart(5), String(r.biggest_call).padStart(7), String(r.lines).padStart(6), r.groups.padStart(7), r.links.padStart(7), r.parents.padStart(7), r.ok ? '  FULL' : '  lost'].join(' ');
const head = ['kind'.padEnd(9), 'settings'.padEnd(46), 'parts'.padStart(5), 'biggest'.padStart(7), 'lines'.padStart(6), 'groups'.padStart(7), 'links'.padStart(7), 'parents'.padStart(7), '  grounding'].join(' ');
console.log(`snapshot: ${DIR}\ntime graph nodes ${g.nodes.size}, gold same_as links: places ${GOLD.locations.links.length}, props ${GOLD.props.links.length}; gold place parents ${GOLD.locations.parents.length}`);
console.log('today (one whole-list call): places 1 call of', g.byKind('locations').length, 'nodes, props 1 call of', g.byKind('props').length, '\n');
console.log(head);
if (process.env.SWEEP === '1') {
  for (const kind of ['locations', 'props']) {
    const results = [];
    for (const max of [15, 20, 30, 45]) for (const refCap of [10, 20, 30]) for (const rareDf of [2, 4, 6]) for (const nearCap of kind === 'locations' ? [0, 10, 25] : [0]) for (const near of kind === 'locations' ? [1, 2] : [NEARBY_NEAR]) {
      const opt = { max, refCap, rareDf, nearCap, near, anchorCap: ANCHOR_CAP };
      const r = evaluate(kind, opt);
      r.opt = `max ${max} ref ${refCap} rare ${rareDf}` + (kind === 'locations' ? ` near ${nearCap}@${near}` : '');
      results.push(r);
    }
    // best grounding first, then the smallest biggest call (the slowest part), then the fewest lines
    results.sort((a, b) => (b.ok - a.ok) || a.biggest_call - b.biggest_call || a.lines - b.lines);
    for (const r of results.slice(0, 8)) console.log(row(r));
    const lostMost = results.filter(r => !r.ok).slice(-1)[0];
    if (lostMost) console.log(`  (${results.filter(r => r.ok).length}/${results.length} settings keep full grounding)`);
    console.log('');
  }
} else {
  for (const kind of ['locations', 'props']) {
    const opt = { max: Number(process.env.BLOCK_MAX || BLOCK_MAX), anchorCap: Number(process.env.ANCHOR_CAP || ANCHOR_CAP), refCap: Number(process.env.REF_CAP || REF_CAP), rareDf: Number(process.env.RARE_DF || RARE_DF), nearCap: Number(process.env.NEAR_CAP ?? NEAR_CAP), near: Number(process.env.NEAR || NEARBY_NEAR) };
    const r = evaluate(kind, opt);
    r.opt = JSON.stringify(opt).replace(/"/g, '');
    console.log(row(r));
    for (const s of r.lost.slice(0, 10)) console.log('  NOT COVERED:', s);
    for (const s of r.pmiss.slice(0, 10)) console.log('  MISSED PARENT:', s);
  }
}
