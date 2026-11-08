// Real end-to-end run of the hybrid build through the Story Atom tools, in-process, on the in-memory store (never a database).
// It calls callTool exactly as the MCP tools are called: story_atom_start -> story_atom_run -> story_atom_pregraph_start -> story_atom_run
// (polled every 10 s) -> story_atom_graph / story_atom_node / story_atom_window. It spends real model money.
//
//   OPENAI_API_KEY=<key> node scripts/hybrid-e2e.mjs --source <text file> --out <run folder> [--max-tps 120] [--budget 10]
//
// (The central secrets file holds many projects; export only the one OpenAI variable into the process, never the whole file.)
// Writes into --out: calls.jsonl + metrics.json (the runner, via config.hybridOutDir), run-result.json, read-tools/*.json, summary.md.
// --max-tps truncates the text to about that many time points (a smoke run); the budget stops the process when metrics.json passes it.
import fs from 'node:fs';
import path from 'node:path';
import { CONFIG } from '../service/sa/hybrid/model-governor.mjs';
import { callTool } from '../service/sa/tools.mjs';
import { createMemoryStore } from '../service/sa/store/memory.mjs';
import { createUser } from '../service/sa/projects.mjs';

const arg = (k, d) => { const i = process.argv.indexOf('--' + k); return i > 0 ? process.argv[i + 1] : d; };
const source = arg('source'), out = arg('out'), maxTps = Number(arg('max-tps', 0)), budget = Number(arg('budget', 10));
if (!source || !out) { console.error('usage: node --env-file=<env> scripts/hybrid-e2e.mjs --source <file> --out <dir> [--max-tps N] [--budget USD]'); process.exit(2); }
if (!CONFIG.openaiKey) { console.error('OPENAI_API_KEY is not set (export it in the process environment)'); process.exit(2); }
fs.mkdirSync(path.join(out, 'read-tools'), { recursive: true });
const write = (file, o) => fs.writeFileSync(path.join(out, file), typeof o === 'string' ? o : JSON.stringify(o, null, 2));
const sleep = ms => new Promise(r => setTimeout(r, ms));
const log = (...a) => console.log(new Date().toISOString().slice(11, 19), ...a);

let text = fs.readFileSync(source, 'utf8').replace(/\r\n/g, '\n');
if (maxTps) text = text.slice(0, maxTps * 100);   // a time point is about 25 tokens, about 100 characters

const store = createMemoryStore();
const user = (await createUser(store, { name: 'hybrid-e2e' })).id;
const ctx = { store, deps: { pregraphConfig: { ...CONFIG, build: 'hybrid', hybridOutDir: out } } };
const tool = (name, args) => callTool(ctx, user, name, args);
const t0 = Date.now();
const spentNow = () => { try { return JSON.parse(fs.readFileSync(path.join(out, 'metrics.json'), 'utf8')).total?.cost_usd ?? 0; } catch { return 0; } };

async function waitRun(run, label) {
  for (;;) {
    const r = await tool('story_atom_run', { run });
    log(label, 'status=' + r.status, 'stage=' + r.stage, 'job=' + r.job + '/' + r.jobs, 'spent=$' + spentNow().toFixed(3));
    if (spentNow() > budget) { log('BUDGET STOP', budget); write('budget-stop.json', { budget, spent: spentNow() }); process.exit(3); }
    if (r.done) return r;
    await sleep(10_000);
  }
}

const start = await tool('story_atom_start', { name: 'hybrid-e2e', text });
const project_id = start.project_id;
const ingest = await waitRun(start.run, 'ingest');
if (ingest.status !== 'done') throw new Error('ingest ' + ingest.status + ' ' + JSON.stringify(ingest.error));
const tps = (await store.list('sa_time_points', { project_id })).sort((a, b) => a.order - b.order);
log('time points', tps.length);

const attempts = [];
let result;
for (let i = 0; i < 4; i++) {   // the next start retries every failed call (receipts reused); the target is 0 failed calls
  const s = await tool('story_atom_pregraph_start', { project_id });
  result = await waitRun(s.run, 'build#' + (i + 1));
  attempts.push({ attempt: i + 1, run: s.run, status: result.status, calls: result.result?.calls, failed: result.result?.failed, cost_usd: result.result?.cost_usd, wall_ms: result.result?.wall_ms, error: result.error ?? null });
  if (result.status === 'done' && !result.result?.failed) break;
}
write('run-result.json', { attempts, final: result });

// read tools, as Morpheus Wire calls them
const nodes = await store.list('sa_nodes', { project_id });
const spanOf = n => (Array.isArray(n.time_points) ? n.time_points.length : 0);
const top = kind => nodes.filter(n => n.kind === kind).sort((a, b) => spanOf(b) - spanOf(a));
const saveRead = (file, o) => write(path.join('read-tools', file), o);
saveRead('graph-cards.json', await tool('story_atom_graph', { project_id, mode: 'cards' }));
const picks = [...top('characters').slice(0, 3), ...top('locations').slice(0, 2)];
for (const n of picks) saveRead(`node-${n.kind}-${n.id.replace(/[^\w.-]/g, '_')}.json`, await tool('story_atom_node', { project_id, node: n.id }));
const mid = Math.max(0, Math.floor(tps.length / 2) - 4), win = tps.slice(mid, mid + 8);
saveRead('window.json', await tool('story_atom_window', { project_id, from: win[0].id, to: win[win.length - 1].id }));

// measure: content checks read from the in-process store and the same story_map the service serves
const HANDLE = /\b(P\d{2,3}|L\d{2,3}|S\d{1,2})\b/g;
const strs = v => leaves(v).map(l => l.s);
function leaves(v, key = '') { return v == null ? [] : typeof v === 'string' ? [{ key, s: v }] : typeof v === 'object' ? Object.entries(v).flatMap(([k, x]) => leaves(x, Array.isArray(v) ? key : k)) : []; }
const tpRows = await store.list('sa_time_points', { project_id }); tpRows.sort((a, b) => a.order - b.order);
const handleHits = [];
for (const n of nodes) for (const [f, v] of [['name', n.name], ['description', n.description], ['fields', n.fields], ['appearance', n.appearance]]) for (const l of leaves(v, f)) for (const m of l.s.match(HANDLE) ?? []) handleHits.push({ where: `sa_nodes ${n.id} ${f}`, key: l.key, kind: n.kind, handle: m });
for (const t of tpRows) for (const f of ['action', 'dialogue']) for (const s of strs(t[f])) for (const m of s.match(HANDLE) ?? []) handleHits.push({ where: `sa_time_points ${t.id} ${f}`, key: f, kind: 'time_point', handle: m });
const IDENTITY_KEY = k => ['id', 'key', 'hybrid_id', '_hybrid', 'target'].includes(k) || /_(id|node)$/.test(k);
const textHits = handleHits.filter(h => !IDENTITY_KEY(h.key)), idHits = handleHits.filter(h => IDENTITY_KEY(h.key));
// declared time-of-day change points: the answer is read back from the provider receipts (a receipt result holding time_of_day change points)
const receipts = await store.list('sa_provider_tasks', { project_id });
const declared = receipts.map(r => { try { return JSON.parse(r.result?.text ?? r.result); } catch { return null; } })
  .find(a => Array.isArray(a?.time_of_day) && a.time_of_day.some(c => c && 'starts_tp' in c))?.time_of_day ?? [];
const declaredStart = declared.map(c => Number(String(c.starts_tp).match(/\d+/)?.[0] ?? 0)).sort((a, b) => a - b);
const tpNum = t => Number(String(t.id).match(/(\d+)$/)?.[1]);
const changes = [], mismatches = [];
tpRows.forEach((t, i) => { if (i && t.time_of_day !== tpRows[i - 1].time_of_day) { changes.push(tpNum(t)); if (!declaredStart.includes(tpNum(t))) mismatches.push({ tp: t.id, from: tpRows[i - 1].time_of_day, to: t.time_of_day }); } });
const storyMap = await tool('story_atom_projects', { action: 'story_map', project_id, include_details: true });
saveRead('story-map.json', storyMap);
const sceneOf = new Map(); for (const sc of storyMap.scenes ?? []) for (const id of sc.time_points ?? []) sceneOf.set(id, sc);
const coaster = tpRows.filter(t => /coaster/i.test([t.action, ...strs(t.dialogue)].join(' ')));
saveRead('bar-window.json', coaster.map(t => ({ id: t.id, location: t.location, scene: sceneOf.get(t.id)?.scene_id, scene_location: sceneOf.get(t.id)?.location, text: String(t.action ?? '').slice(0, 160) })));
const emptyDesc = Object.fromEntries(['character_interior', 'arcs', 'story_time'].map(k => [k, { nodes: nodes.filter(n => n.kind === k).length, empty: nodes.filter(n => n.kind === k && !String(n.description ?? '').trim()).length }]));
const interior = nodes.find(n => n.kind === 'character_interior' && !n.retired); if (interior) saveRead('character_interior-sample.json', await tool('story_atom_node', { project_id, node: interior.id }));
// fold: a person's interior / narrator / perspective live on the characters node; wardrobe stays separate
const live = nodes.filter(n => !n.retired);
const present = v => Array.isArray(v) ? v.length > 0 : v && typeof v === 'object' ? Object.keys(v).length > 0 : Boolean(String(v ?? '').trim());
const foldOf = name => live.filter(n => n.name === name).map(n => { const f = n.fields ?? {}; return { id: n.id, kind: n.kind, interior: present(f.interior), narrator: present(f.narrator), perspective: present(f.perspective),
  interior_with_time_points: (f.interior ?? []).every?.(i => (i.time_points ?? []).length > 0) && present(f.interior), narrator_with_time_points: present(f.narrator) && f.narrator.every(i => (i.time_points ?? []).length > 0), perspective_with_time_points: present(f.perspective) && f.perspective.every(i => (i.time_points ?? []).length > 0) }; });
const numbered = base => live.filter(n => (n.name ?? '').startsWith(base + ' ') && /^\d+$/.test(n.name.slice(base.length + 1))).map(n => ({ id: n.id, kind: n.kind, name: n.name }));
const person = { 'Evan Mercer': foldOf('Evan Mercer'), 'Julie Hart': foldOf('Julie Hart') };
const evan = live.find(n => n.kind === 'characters' && n.name === 'Evan Mercer'), julie = live.find(n => n.kind === 'characters' && n.name === 'Julie Hart');
for (const [n, who] of [[evan, 'evan'], [julie, 'julie']]) if (n) saveRead(`fold-node-${who}.json`, await tool('story_atom_node', { project_id, node: n.id }));
const chars = live.filter(n => n.kind === 'characters');
const fold = {
  by_name: person, numbered_duplicates: [...numbered('Evan Mercer'), ...numbered('Julie Hart')],
  remaining: Object.fromEntries(['character_interior', 'narrator', 'perspective'].map(k => [k, live.filter(n => n.kind === k).map(n => n.name)])),
  wardrobe_for_evan: live.filter(n => n.kind === 'wardrobe' && /evan/i.test([n.name, JSON.stringify(n.fields ?? {})].join(' '))).length,
  wardrobe_total: live.filter(n => n.kind === 'wardrobe').length,
  characters: { total: chars.length, with_interior: chars.filter(n => present(n.fields?.interior)).length, with_narrator: chars.filter(n => present(n.fields?.narrator)).length, with_perspective: chars.filter(n => present(n.fields?.perspective)).length },
};
// interior: what the l5_interior wave produced (answers.jsonl) against what the writer folded onto characters and what stayed as its own node
const answersFile = path.join(out, 'answers.jsonl');
const answerLines = fs.existsSync(answersFile) ? fs.readFileSync(answersFile, 'utf8').split(/\r?\n/).filter(Boolean).map(l => JSON.parse(l)) : [];
const producedItems = answerLines.filter(a => a.wave === 'w4_l5' && a.job === 'l5_interior').flatMap(a => a.answer?.character_interior ?? []);
const lc = s => String(s ?? '').trim().toLowerCase();
const foldedBy = chars.map(c => ({ name: c.name, items: (c.fields?.interior ?? []).length })).filter(c => c.items);
const foldedCount = foldedBy.reduce((a, c) => a + c.items, 0);
const leftNodes = live.filter(n => n.kind === 'character_interior');
// named rule: a single person (person_kind 'person', not group/animal) whose name is a proper name: every word (and hyphen part) is capitalised, bar lowercase particles (de, van, ...).
// A role or description ("Uber driver", "Man in a nice jacket", "Door-holder") is unnamed.
const PARTICLE = new Set(['de', 'del', 'di', 'da', 'la', 'le', 'van', 'von', 'der', 'bin', 'al', 'el']);
const isPerson = n => (n.fields?.person_kind ?? 'person') === 'person';
const isNamed = n => isPerson(n) && String(n.name ?? '').split(/\s+/).filter(Boolean).every(w => PARTICLE.has(w) || w.split('-').every(x => /^[A-Z]/.test(x)));
const people = chars.filter(isPerson), named = people.filter(isNamed), unnamed = people.filter(n => !isNamed(n));
const has = n => present(n.fields?.interior);
const foldedNames = new Set(foldedBy.map(c => lc(c.name))), leftNames = new Set(leftNodes.map(n => lc(n.name)));
// by id: a produced item whose who_id is a character's roster id (characters keep it as fields.hybrid_id) is that person's
const charOfHid = new Map(chars.map(c => [c.fields?.hybrid_id, c]));
const leftIds = new Set(leftNodes.map(n => n.fields?.who_id).filter(Boolean));
const unaccounted = producedItems.filter(i => !('who_id' in i) ? !foldedNames.has(lc(i.who)) && !leftNames.has(lc(i.who)) : !charOfHid.has(i.who_id) && !leftIds.has(i.who_id) && !leftNames.has(lc(i.name)));
// one node per person: for every person (named or not), the live nodes that stand for them besides their characters node
// (another characters node, or a character_interior / narrator / perspective node, with their exact name or carrying their roster id)
const FOLD_ID = { character_interior: 'who_id', narrator: 'who_id', perspective: 'whose_id' };
const extraNodesOf = c => live.filter(n => n.id !== c.id && (n.kind === 'characters' || FOLD_ID[n.kind]) && (lc(n.name) === lc(c.name) || (FOLD_ID[n.kind] && n.fields?.[FOLD_ID[n.kind]] === c.fields?.hybrid_id)));
const recurring = n => (n.time_points ?? []).length > 1;
const interiorM = {
  produced: { count: producedItems.length, who: producedItems.map(i => i.who), with_who_id: producedItems.filter(i => String(i.who_id ?? '').trim()).length,
    id_is_a_character: producedItems.filter(i => charOfHid.has(i.who_id)).length, answers_file: answerLines.length > 0 },
  folded: { count: foldedCount, characters: foldedBy },
  remaining_nodes: { count: leftNodes.length, names: leftNodes.map(n => n.name), who_id: leftNodes.map(n => n.fields?.who_id ?? null) },
  dropped: { count: producedItems.length - foldedCount - leftNodes.length, names: unaccounted.map(i => i.who) },
  one_node_per_person: { people_with_two_nodes: people.map(c => ({ name: c.name, extra: extraNodesOf(c).map(n => `${n.kind} ${n.id} ${n.name}`) })).filter(x => x.extra.length),
    unnamed_recurring: unnamed.filter(recurring).map(c => ({ name: c.name, id: c.id, roster_id: c.fields?.hybrid_id, tps: c.time_points.length, interior: has(c), nodes: 1 + extraNodesOf(c).length })) },
  coverage: { rule: 'named = person_kind person and every word of the name capitalised (lowercase particles allowed); roles and descriptions are unnamed; groups and animals excluded', characters_total: chars.length, groups_animals: chars.length - people.length,
    named_total: named.length, named_with_interior: named.filter(has).length, named_without_interior: named.filter(n => !has(n)).map(n => n.name),
    unnamed_total: unnamed.length, unnamed_with_interior: unnamed.filter(has).length, unnamed_with_interior_names: unnamed.filter(has).map(n => n.name) },
};
const measures = {
  fold,
  interior: interiorM,
  // count = handles in stored text; handle_ids = handles in identity keys (id, key, hybrid_id, _hybrid, target, *_id, *_node), which stay by design
  handles: { count: textHits.length, by_key: textHits.reduce((a, h) => { a[h.key] = (a[h.key] ?? 0) + 1; return a; }, {}), hits: textHits.slice(0, 100),
    handle_ids: { count: idHits.length, by_key: idHits.reduce((a, h) => { a[h.key] = (a[h.key] ?? 0) + 1; return a; }, {}) } },
  time_of_day: { changes: changes.length, declared_change_points: declaredStart.length, declared_start_tps: declaredStart, mismatches },
  scenes: { count: (storyMap.scenes ?? []).length, before: 116 },
  bar: { coaster_tps: coaster.length, by_scene_location: Object.entries(coaster.reduce((a, t) => { const k = `${t.location ?? '-'} | scene: ${sceneOf.get(t.id)?.location ?? '-'}`; a[k] = (a[k] ?? 0) + 1; return a; }, {})) },
  empty_descriptions: emptyDesc,   // character_interior is folded into characters; interior presence is measured under fold.characters
};
write('measures.json', measures);

// summary
const metrics = JSON.parse(fs.readFileSync(path.join(out, 'metrics.json'), 'utf8'));
const byKind = {}; for (const n of nodes) byKind[n.kind] = (byKind[n.kind] ?? 0) + 1;
const tot = metrics.total ?? {}, uncached = (tot.prompt_tokens ?? 0) - (tot.cached_tokens ?? 0);
const writeUpper = uncached * (0.125 - 0.10) / 1e6;
const failedFinal = result.result?.failed ?? null;
write('summary.md', `# Hybrid end-to-end run

- source: ${path.basename(source)} (${text.length} chars${maxTps ? `, truncated for a ${maxTps}-time-point smoke run` : ''})
- project_id: ${project_id}; time points: ${tps.length}
- wall time (ingest + build attempts + reads): ${((Date.now() - t0) / 1000).toFixed(0)} s; last build run wall: ${((result.result?.wall_ms ?? 0) / 1000).toFixed(0)} s
- build attempts: ${attempts.length} (${attempts.map(a => `#${a.attempt} ${a.status} failed=${a.failed}`).join('; ')})
- final status: ${result.status}; graph_status: ${result.graph_status}; failed calls in the final run: ${failedFinal}
- calls (this runner): ${Object.values(metrics.waves).reduce((a, w) => a + w.calls, 0)}; replayed from receipts: ${tot.replayed ?? 0}
- cost (metrics.json, list price in 0.10 / cached 0.01 / out 0.50 per M): $${(tot.cost_usd ?? 0).toFixed(4)}
- cache writes: the API result carries no cache-write field, so the $0.125/M write rate is NOT applied. Upper bound if every uncached input token were a cache write: +$${writeUpper.toFixed(4)}.
- tokens: prompt ${tot.prompt_tokens}, cached ${tot.cached_tokens} (share ${tot.cached_share}), output ${tot.output_tokens}
- node count total: ${nodes.length}
- nodes per kind: ${JSON.stringify(byKind)}
- window read: ${win[0].id} .. ${win[win.length - 1].id}
- sa_time_points ids matching (first 5): ${tps.slice(0, 5).map(t => t.id).join(', ')}; last: ${tps[tps.length - 1].id}
- measures: handles ${measures.handles.count} (identity-key handle_ids ${measures.handles.handle_ids.count}); time_of_day changes ${measures.time_of_day.changes} vs declared ${measures.time_of_day.declared_change_points} (mismatches ${measures.time_of_day.mismatches.length}); scenes ${measures.scenes.count} (116 before); coaster tps ${measures.bar.coaster_tps}; interior ${JSON.stringify({ produced: interiorM.produced.count, folded: interiorM.folded.count, remaining: interiorM.remaining_nodes.count, dropped: interiorM.dropped, named: `${interiorM.coverage.named_with_interior}/${interiorM.coverage.named_total}`, named_without: interiorM.coverage.named_without_interior, unnamed_with_interior: `${interiorM.coverage.unnamed_with_interior}/${interiorM.coverage.unnamed_total}`, with_who_id: interiorM.produced.with_who_id, id_is_a_character: interiorM.produced.id_is_a_character, people_with_two_nodes: interiorM.one_node_per_person.people_with_two_nodes, unnamed_recurring: interiorM.one_node_per_person.unnamed_recurring.length })}; fold ${JSON.stringify({ evan: fold.by_name['Evan Mercer'], julie: fold.by_name['Julie Hart'], numbered: fold.numbered_duplicates.length, remaining: fold.remaining, wardrobe_evan: fold.wardrobe_for_evan, characters: fold.characters })}; empty descriptions ${JSON.stringify(measures.empty_descriptions)} (details: measures.json)
- read-tools: ${fs.readdirSync(path.join(out, 'read-tools')).join(', ')}
`);
log('done', failedFinal === 0 ? 'OK' : 'FAILED CALLS ' + failedFinal);
process.exit(failedFinal === 0 ? 0 : 1);
