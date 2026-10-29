// EXP-001 scorer: one bound project against the gold project, same definitions on both sides. READ-ONLY (store reads, log reads).
//   time   - binding wall time and each round, from the run logs (binding_loop / stage2_mode_done rows), and the slowest Round 1 calls
//   result - the final loop counts (identities, open mentions, owners), pronoun characters, same-name groups, top-level places
// Usage: node --env-file=<storyatom .env> studio/skill/score-vs-gold.mjs
//   P (bound project), GOLD (default project_test_5_run), RUN_LOG (this run's jsonl), GOLD_LOG (gold studio-costs.jsonl), SA_STORE_ROOT
import fs from 'node:fs';
import readline from 'node:readline';
import path from 'node:path';
import { pathToFileURL } from 'node:url';
import { indexGraph, canonicalMap, canonicalKey } from './binding.mjs';
import { mentionClass, loopCounts } from './mentions.mjs';
import { nameTier } from './names.mjs';

const P = process.env.P, GOLD = process.env.GOLD || 'project_test_5_run';
const SA = process.env.SA_STORE_ROOT || 'C:/Users/Nikoles/Downloads/morpheuswire cloud app/storyatom/storyatom-cloud-mcp-commit';
const RUN_LOG = process.env.RUN_LOG, GOLD_LOG = process.env.GOLD_LOG || 'C:/Users/Nikoles/Downloads/morpheuswire cloud app/morpheuswire/morpheuswire-homepage-wave/.data-loop/studio-costs.jsonl';
const imp = rel => import(pathToFileURL(path.join(SA, rel)).href);
const { createSupabaseStore } = await imp('service/sa/store/index.mjs');
const { readGraph } = await imp('service/sa/reads.mjs');
const store = createSupabaseStore();

async function rowsOf(file, project) {
  const out = [];
  const rl = readline.createInterface({ input: fs.createReadStream(file) });
  for await (const l of rl) { if (!l.includes(project)) continue; try { const r = JSON.parse(l); if (r.project === project) out.push(r); } catch { /* skip */ } }
  return out;
}
function timing(rows) {
  const loops = rows.filter(r => r.kind === 'binding_loop');
  const start = rows.find(r => r.kind === 'binding_loop' && r.loop === 'R0');
  const done = rows.filter(r => r.kind === 'stage2_mode_done').at(-1);
  const t = r => Date.parse(r.at);
  const rounds = {};
  for (let i = 1; i < loops.length; i++) rounds[loops[i].loop] = Math.round((t(loops[i]) - t(loops[i - 1])) / 1000);
  const models = rows.filter(r => r.kind === 'model' && String(r.mode) === 'binding' && Number(r.round) === 1);
  const slow = {};
  for (const m of models) {
    const fam = String(m.job).replace(/_(part|chunk)\d+$/, '_parts').replace(/\d+$/, '').replace(/_wide$/, '_wide');
    const e = slow[fam] ?? { calls: 0, max_s: 0, sum_s: 0, input: 0 };
    e.calls++; e.max_s = Math.max(e.max_s, Math.round(m.ms / 1000)); e.sum_s += Math.round(m.ms / 1000); e.input += m.input_tokens ?? 0;
    slow[fam] = e;
  }
  return { binding_min: done ? +(done.ms / 60000).toFixed(2) : null, rounds_s: rounds, round1_calls: slow, final: loops.at(-1) };
}
function result(sc) {
  const g = indexGraph(sc), canon = canonicalMap(g);
  const canonical = kind => g.byKind(kind).filter(n => canon(n.id) === n.id);
  const chars = canonical('characters'), locs = canonical('locations');
  const pronounChars = chars.filter(n => mentionClass(n.name) === 'pronoun').map(n => n.name);
  const sameName = (list, key) => { const m = new Map(); for (const n of list) { const k = key(n.name); if (k) m.set(k, [...(m.get(k) ?? []), n.name]); } return [...m.values()].filter(v => v.length > 1); };
  const charKey = s => String(s ?? '').toLowerCase().replace(/\([^)]*\)/g, ' ').replace(/^(the|a|an)\s+/, '').replace(/[^\p{L}\p{N}]+/gu, ' ').trim();
  const top = locs.filter(n => { const p = n.fields?.parent; return !p || !g.nodes.has(p); });
  const c = loopCounts(g);
  return {
    character_identities: chars.length, location_identities: locs.length, pronoun_characters: pronounChars.length,
    same_name_groups: { characters: sameName(chars, charKey).length, locations: sameName(locs, canonicalKey).length, sample: [...sameName(chars, charKey), ...sameName(locs, canonicalKey)].slice(0, 8) },
    top_level_places: top.length, top_level_named: top.filter(n => nameTier(n.name) <= 3 && mentionClass(n.name) === null).length,
    places_with_parent: locs.length - top.length,
    open: { vague: c.vague_nodes_open, mentions: c.mentions_open, tp_mentions: c.tp_mentions_open },
    owners: Object.fromEntries(Object.entries(c.owners ?? {}).map(([k, v]) => [k, `${v.with}/${v.total}`])),
  };
}

const [runRows, goldRows] = await Promise.all([rowsOf(RUN_LOG, P), rowsOf(GOLD_LOG, GOLD)]);
const [mine, gold] = [result(await readGraph(store, P)), result(await readGraph(store, GOLD))];
const [tm, tg] = [timing(runRows), timing(goldRows)];
console.log(JSON.stringify({ project: P, gold: GOLD, time: { exp001: { binding_min: tm.binding_min, rounds_s: tm.rounds_s }, gold: { binding_min: tg.binding_min, rounds_s: tg.rounds_s },
  speedup: tm.binding_min && tg.binding_min ? +(tg.binding_min / tm.binding_min).toFixed(2) : null }, round1_calls: { exp001: tm.round1_calls, gold: tg.round1_calls }, result: { exp001: mine, gold } }, null, 2));
const pass = {
  speed_2x: tm.binding_min && tg.binding_min ? tg.binding_min / tm.binding_min >= 2 : false,
  pronoun_characters_0: mine.pronoun_characters === 0,
  same_name_at_or_below_gold: mine.same_name_groups.characters + mine.same_name_groups.locations <= gold.same_name_groups.characters + gold.same_name_groups.locations,
  top_level_at_or_below_gold: mine.top_level_places <= gold.top_level_places,
};
console.log('RUBRIC', JSON.stringify(pass), Object.values(pass).every(Boolean) ? 'PASS' : 'NOT PASS');
