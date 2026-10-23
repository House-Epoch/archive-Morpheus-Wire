// Aggregate every recorded run into one ranked table: per (variant, script, model) mean and spread of each metric,
// plus consistency = mean pairwise Jaccard of the scored same-identity pair sets across repeats.
// Ranking: quality first (mean gold F1 minus its standard deviation, so an erratic variant ranks below a steady one),
// then consistency. Scripts without gold rank by grouped nodes.
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const RESULTS = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', 'results');
const mean = xs => (xs.length ? xs.reduce((a, b) => a + b, 0) / xs.length : null);
const sd = xs => { if (xs.length < 2) return 0; const m = mean(xs); return Math.sqrt(xs.reduce((a, b) => a + (b - m) ** 2, 0) / (xs.length - 1)); };
const r2 = x => (x == null ? null : Math.round(x * 1000) / 1000);
const jac = (a, b) => { const A = new Set(a), B = new Set(b); if (!A.size && !B.size) return 1; let i = 0; for (const x of A) if (B.has(x)) i++; return i / (A.size + B.size - i); };

export function loadRuns() {
  const dir = path.join(RESULTS, 'runs');
  if (!fs.existsSync(dir)) return [];
  return fs.readdirSync(dir).filter(f => f.endsWith('.json')).map(f => JSON.parse(fs.readFileSync(path.join(dir, f), 'utf8')));
}

export function aggregate(runs) {
  const groups = new Map();
  for (const r of runs) {
    if (r.excluded || (r.harness ?? 1) < 2) continue;
    const k = [r.variant, r.script, `${r.model.provider}/${r.model.model}/${r.model.effort}`].join(' | ');
    if (!groups.has(k)) groups.set(k, []);
    groups.get(k).push(r);
  }
  const rows = [];
  for (const [k, rs] of groups) {
    const [variant, script, model] = k.split(' | ');
    const m = rs.map(r => r.metrics);
    const pick = f => m.map(f).filter(x => typeof x === 'number');
    const f1 = pick(x => x.gold?.f1), pairs = m.map(x => x.gold?.pairs || []);
    const js = []; for (let i = 0; i < pairs.length; i++) for (let j = i + 1; j < pairs.length; j++) js.push(jac(pairs[i], pairs[j]));
    const stat = f => { const xs = pick(f); return { mean: r2(mean(xs)), sd: r2(sd(xs)) }; };
    rows.push({ variant, script, model, runs: rs.length, errors: rs.filter(r => r.error).length,
      f1: stat(x => x.gold?.f1), precision: stat(x => x.gold?.precision), recall: stat(x => x.gold?.recall), complete: stat(x => x.gold?.gold_identities_complete),
      groups: stat(x => x.identity.groups), grouped: stat(x => x.identity.grouped_nodes), ungrouped_chars: stat(x => x.identity.ungrouped_characters),
      floating: stat(x => x.floating.total), relationship_nodes: stat(x => x.relationships.relationship_nodes), semantic_facts: stat(x => x.relationships.semantic_facts),
      dialogue_speaker: stat(x => x.relationships.dialogue_with_speaker), dialogue_exact_pct: stat(x => x.dialogue.byte_exact_pct), dialogue_changed: stat(x => x.dialogue.changed_since_stage1),
      retired: stat(x => x.retired), locations_nested: stat(x => x.extra?.locations_nested), l1_l3: stat(x => x.extra?.l1_l3_nodes), l5: stat(x => x.extra?.l5_nodes), fragments: stat(x => x.stage1?.fragment_characters), props_owned: stat(x => x.extra?.props_owned),
      tokens_in: stat(x => x.calls.total.input), tokens_out: stat(x => x.calls.total.output), calls: stat(x => x.calls.total.calls), failed_calls: stat(x => x.calls.total.failed),
      wall_min: { mean: r2(mean(rs.map(r => r.wall_ms / 60000))), sd: r2(sd(rs.map(r => r.wall_ms / 60000))) },
      consistency_jaccard: js.length ? r2(mean(js)) : null,
      score: f1.length ? r2(mean(f1) - sd(f1)) : null,
    });
  }
  // variants with fewer than 3 runs (no real spread yet) rank after every variant that has 3+
  rows.sort((a, b) => (b.runs >= 3) - (a.runs >= 3) || (b.score ?? -1) - (a.score ?? -1) || (b.consistency_jaccard ?? 0) - (a.consistency_jaccard ?? 0) || (b.grouped.mean ?? 0) - (a.grouped.mean ?? 0));
  return rows;
}

const fmt = s => (s?.mean == null ? '–' : s.sd ? `${s.mean} ± ${s.sd}` : `${s.mean}`);
export function markdown(rows) {
  const head = '| # | Variant | Script | Model | Runs | F1 (gold) | Precision | Recall | Identities complete | Groups | Grouped nodes | Consistency (Jaccard) | Floating nodes | Relationship nodes | Semantic facts | Dialogue with speaker | Locations nested | L1–L3 nodes | L5 nodes | Fragment names (S1) | Dialogue byte-exact % | Tokens in | Wall min |\n|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|';
  return head + '\n' + rows.map((r, i) => `| ${i + 1} | ${r.variant} | ${r.script} | ${r.model} | ${r.runs}${r.errors ? ` (${r.errors} err)` : ''} | ${fmt(r.f1)} | ${fmt(r.precision)} | ${fmt(r.recall)} | ${fmt(r.complete)} | ${fmt(r.groups)} | ${fmt(r.grouped)} | ${r.consistency_jaccard ?? '–'} | ${fmt(r.floating)} | ${fmt(r.relationship_nodes)} | ${fmt(r.semantic_facts)} | ${fmt(r.dialogue_speaker)} | ${fmt(r.locations_nested)} | ${fmt(r.l1_l3)} | ${fmt(r.l5)} | ${fmt(r.fragments)} | ${fmt(r.dialogue_exact_pct)} | ${fmt(r.tokens_in)} | ${fmt(r.wall_min)} |`).join('\n');
}

export function report({ quiet = false } = {}) {
  const rows = aggregate(loadRuns());
  fs.mkdirSync(RESULTS, { recursive: true });
  fs.writeFileSync(path.join(RESULTS, 'summary.json'), JSON.stringify(rows, null, 2));
  const cols = ['variant', 'script', 'model', 'runs', 'errors', 'score', 'consistency_jaccard'];
  const stats = ['f1', 'precision', 'recall', 'complete', 'groups', 'grouped', 'ungrouped_chars', 'floating', 'relationship_nodes', 'semantic_facts', 'dialogue_speaker', 'dialogue_exact_pct', 'dialogue_changed', 'retired', 'locations_nested', 'l1_l3', 'l5', 'fragments', 'props_owned', 'tokens_in', 'tokens_out', 'calls', 'failed_calls', 'wall_min'];
  const csv = [[...cols, ...stats.flatMap(s => [s + '_mean', s + '_sd'])].join(',')]
    .concat(rows.map(r => [...cols.map(c => JSON.stringify(r[c] ?? '')), ...stats.flatMap(s => [r[s]?.mean ?? '', r[s]?.sd ?? ''])].join(',')));
  fs.writeFileSync(path.join(RESULTS, 'summary.csv'), csv.join('\n') + '\n');
  const md = markdown(rows);
  fs.writeFileSync(path.join(RESULTS, 'summary.md'), md + '\n');
  if (!quiet) console.log(md);
  return rows;
}
