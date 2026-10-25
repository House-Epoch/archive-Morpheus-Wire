// EXP-001 offline check: the Round 1 parts of one project, and whether the finished graph's identities and parents can still be found.
// A same_as group of the finished graph is COVERED when its members are linked by parts that show both ends of a link
// (own or reference), so the joined answers can rebuild it. A parent is covered when one part shows the child as own and the parent.
// READ-ONLY: reads the project graph from Story Atom's store (Supabase), writes nothing. Env values are never printed.
// Usage: node --env-file=<storyatom .env> studio/skill/prefilter-report.mjs   (P = project id, SA_STORE_ROOT = a Story Atom checkout with node_modules)
import path from 'node:path';
import { pathToFileURL } from 'node:url';
import { indexGraph, nameFamilies } from './binding.mjs';
import { mentionClass } from './mentions.mjs';
import { headingOnly, smallestFirst } from './places.mjs';
import { planPools, BLOCK_MAX, ANCHOR_CAP, REF_CAP, NEAR_CAP } from './prefilter.mjs';

const P = process.env.P || 'project_test_5_run';
const ROOT = process.env.SA_STORE_ROOT || 'C:/Users/Nikoles/Downloads/morpheuswire cloud app/storyatom/storyatom-cloud-mcp-commit';
const imp = rel => import(pathToFileURL(path.join(ROOT, rel)).href);
const { createSupabaseStore } = await imp('service/sa/store/index.mjs');
const { readGraph } = await imp('service/sa/reads.mjs');
const sc = await readGraph(createSupabaseStore(), P);
const full = indexGraph(sc);
// pass 1 as binding first sees it: no same_as facts and no parents yet
const g = indexGraph({ ...sc, semantic: [], parents: {}, nodes: sc.nodes.map(({ parent, ...n }) => ({ ...n, fields: (({ parent: _p, ...f }) => f)(n.fields ?? {}) })) });
const opt = { max: Number(process.env.BLOCK_MAX || BLOCK_MAX), anchorCap: Number(process.env.ANCHOR_CAP || ANCHOR_CAP), refCap: Number(process.env.REF_CAP || REF_CAP) };

const pct = (a, b) => (b ? `${((100 * a) / b).toFixed(1)}%` : 'n/a');
for (const kind of ['locations', 'props']) {
  const fam = kind === 'locations' ? nameFamilies(g) : { drop: new Set() };
  const listed = g.byKind(kind).filter(n => !fam.drop.has(n.id) && !(kind === 'locations' && headingOnly(n.name)));
  const ordered = kind === 'locations' ? smallestFirst(listed) : listed;
  const plan = planPools(g, ordered, { ...opt, ...(kind === 'locations' ? { isAnchor: n => mentionClass(n.name) === null, nearCap: NEAR_CAP } : {}) });
  const seen = plan.parts.map(p => new Set([...p.own, ...p.refs].map(n => n.id)));
  const ownPart = new Map();
  plan.parts.forEach((p, i) => p.own.forEach(n => ownPart.set(n.id, i)));
  const together = (a, b) => seen.some(s => s.has(a) && s.has(b));
  const words = plan.parts.reduce((s, p) => s + p.own.length + p.refs.length, 0);
  console.log(`\n== ${kind}: ${listed.length} listed -> ${plan.parts.length} parts; own ${JSON.stringify(plan.stats.own_sizes)}; refs ${JSON.stringify(plan.stats.ref_sizes)}; anchors ${plan.stats.anchors} (in every part ${plan.stats.anchors_in_every_part}); list lines ${words} vs ${listed.length} today`);
  // gold groups: components of same_as inside this kind
  const par = new Map(), find = x => { if (!par.has(x)) par.set(x, x); while (par.get(x) !== x) x = par.get(x); return x; };
  const links = [];
  for (const s of full.semantic) {
    if (s.relation !== 'same_as') continue;
    if (full.nodes.get(s.node)?.kind !== kind || full.nodes.get(s.target)?.kind !== kind) continue;
    links.push([s.node, s.target]);
    const a = find(s.node), b = find(s.target); if (a !== b) par.set(b, a);
  }
  const groups = new Map();
  for (const [a, b] of links) for (const x of [a, b]) { const r = find(x); if (!groups.has(r)) groups.set(r, new Set()); groups.get(r).add(x); }
  let covered = 0, viaFamily = 0, pairsOk = 0;
  const lost = [];
  for (const members of groups.values()) {
    const m = [...members].filter(x => ownPart.has(x));
    if (m.length < members.size) viaFamily++;
    if (m.length < 2) { covered++; continue; }
    // connected through "shown together in one part"
    const q = [m[0]], reach = new Set([m[0]]);
    while (q.length) { const x = q.pop(); for (const y of m) if (!reach.has(y) && together(x, y)) { reach.add(y); q.push(y); } }
    if (reach.size === m.length) covered++;
    else lost.push(m.map(x => full.nodes.get(x)?.name).join(' | '));
  }
  for (const [a, b] of links) if (!ownPart.has(a) || !ownPart.has(b) || together(a, b)) pairsOk++;
  console.log(`gold same_as groups ${groups.size}: covered ${covered} (${pct(covered, groups.size)}), with a code family member ${viaFamily}; links shown together ${pairsOk}/${links.length}`);
  for (const s of lost.slice(0, 15)) console.log(`  NOT COVERED: ${s}`);
  if (kind !== 'locations') continue;
  let parents = 0, pin = 0, pnew = 0;
  const miss = [];
  for (const n of listed) {
    const p = full.nodes.get(n.id)?.fields?.parent ?? full.nodes.get(n.id)?.parent;
    if (!p || full.nodes.get(p)?.kind !== 'locations') continue;
    parents++;
    if (!ownPart.has(p)) { pnew++; continue; }
    if (seen[ownPart.get(n.id)].has(p)) pin++; else miss.push(`${n.name} -> ${full.nodes.get(p).name}`);
  }
  console.log(`gold location parents ${parents}: parent shown in the child's part ${pin}, parent not listed (code family / new place) ${pnew}, missed ${miss.length}`);
  for (const s of miss.slice(0, 15)) console.log(`  MISSED PARENT: ${s}`);
}
