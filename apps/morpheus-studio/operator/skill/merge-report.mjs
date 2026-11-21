// Deterministic merge report (offline, no model calls): what the code merges BEFORE the agents see the list, scored against gold.
// Input: SNAP_DIR with timegraph.json (what binding first sees) and gold.json (the finished graph), from snapshot-rollback.mjs.
// Two columns: TODAY (shortFormFamilies / nameFamilies) and EXP-004 (today + merge-rules.mjs). Per gold group: [code] the code merged
// all of it, [part] some, [model] the agents did it. A code merge is WRONG when its members have different gold identities.
import fs from 'node:fs';
import path from 'node:path';
import { indexGraph, canonicalMap, shortFormFamilies, nameFamilies, canonicalKey, isSubPlaceName } from './binding.mjs';
import { castMention } from './schema.mjs';
import { mentionClass } from './mentions.mjs';
import { nameTier } from './names.mjs';
import { surnameMerges, placeMerges, joinMerges } from './merge-rules.mjs';

const DIR = process.env.SNAP_DIR || '.';
const load = f => JSON.parse(fs.readFileSync(path.join(DIR, f), 'utf8'));
const g = indexGraph(load('timegraph.json')), full = indexGraph(load('gold.json'));
const canon = canonicalMap(full);
const name = id => g.nodes.get(id)?.name ?? id;
const goldGroups = kind => {
  const m = new Map();
  for (const n of g.byKind(kind)) { const c = canon(n.id); if (!m.has(c)) m.set(c, []); m.get(c).push(n.id); }
  return [...m.entries()].filter(([, ids]) => ids.length > 1).map(([c, ids]) => ({ canonical: full.nodes.get(c)?.name ?? c, ids }));
};
function score(kind, groups) {
  const codeOf = new Map();
  groups.forEach((gr, i) => gr.members.forEach(m => codeOf.set(m, i)));
  const wrong = groups.filter(gr => new Set(gr.members.map(canon)).size > 1);
  const tags = { code: 0, part: 0, model: 0 }, rows = [];
  for (const gr of goldGroups(kind)) {
    const hit = gr.ids.filter(id => codeOf.has(id));
    const tag = hit.length === gr.ids.length && new Set(hit.map(id => codeOf.get(id))).size === 1 ? 'code' : hit.length ? 'part' : 'model';
    tags[tag]++;
    rows.push(`[${tag.padEnd(5)}] ${gr.canonical}  <=  ${gr.ids.map(name).join(' | ')}`);
  }
  const left = g.byKind(kind).filter(n => !(kind === 'characters' && castMention(n.name))).length - groups.reduce((s, gr) => s + gr.members.length - 1, 0);
  return { tags, wrong, rows, left };
}
const asGroups = fam => fam.groups.map(gr => ({ members: gr.members, rules: ['today'] }));
const chars = g.byKind('characters').filter(n => !castMention(n.name));
const places = g.byKind('locations');
const sets = {
  characters: { today: asGroups(shortFormFamilies(g)), exp: joinMerges([...asGroups(shortFormFamilies(g)).map(x => ({ ...x, target: x.members[0], rule: 'today', why: [] })), ...surnameMerges(chars, n => nameTier(n) <= 3)]) },
  locations: { today: asGroups(nameFamilies(g)), exp: joinMerges([...asGroups(nameFamilies(g)).map(x => ({ ...x, target: x.members[0], rule: 'today', why: [] })), ...placeMerges(places, { isVague: n => mentionClass(n) !== null, isPart: isSubPlaceName, keyOf: canonicalKey })]) },
};
for (const kind of ['characters', 'locations']) {
  const a = score(kind, sets[kind].today), b = score(kind, sets[kind].exp);
  console.log(`\n== ${kind}: gold identities ${new Set(g.byKind(kind).map(n => canon(n.id))).size} from ${g.byKind(kind).length} nodes`);
  console.log(`TODAY   gold groups ${JSON.stringify(a.tags)}  wrong merges ${a.wrong.length}  list for the agents ${a.left}`);
  console.log(`EXP-004 gold groups ${JSON.stringify(b.tags)}  wrong merges ${b.wrong.length}  list for the agents ${b.left}`);
  for (const w of b.wrong) console.log('  WRONG:', w.members.map(name).join(' | '), '-', (w.rules ?? []).join(','), '-', (w.why ?? []).slice(0, 2).join('; '));
  for (const r of b.rows) console.log('  ' + r);
}
