// TEST HARNESS — mirrors each Story Atom run into the navigator's project store (records/projects/<run>).
// Not part of the Story Atom core; attach.mjs drives it from the service's event bus.
import { readFileSync, writeFileSync, mkdirSync, existsSync } from 'node:fs';
import { resolve } from 'node:path';
import { jobList, VIEW_HELPERS } from '../../story-atom/service/core.mjs';
import { dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
const REPO = resolve(dirname(fileURLToPath(import.meta.url)), '../..');
import * as SM from '../../story-atom/service/schema_mode.mjs';
const { label, slug, PFX, UI_TYPE, L4_ANCHORS } = VIEW_HELPERS;
const J = p => JSON.parse(readFileSync(p, 'utf8')), W = (p, o) => writeFileSync(p, JSON.stringify(o, null, 1));
export function publish(dir) {
  const st = J(`${dir}/state.json`), g = J(`${dir}/graph.json`), jobs = jobList(st);
  const pdir = resolve(REPO, 'records/projects', st.run); mkdirSync(`${pdir}/states`, { recursive: true });
  const name = `Story Atom loop · ${st.name || st.agent || 'agent'} · job ${Math.min(st.cursor, jobs.length)}/${jobs.length}`, src = readFileSync(st.source, 'utf8');
  W(`${pdir}/project.json`, { id: st.run, name, source: st.source, created: new Date(st.started).toISOString(), chars: src.length, pipeline: 'story_atom_service', model_calls: st.cursor });
  if (!existsSync(`${pdir}/source.txt`)) writeFileSync(`${pdir}/source.txt`, src);
  if (st.mode === 'schema') {
    const all = SM.jobsFor(st), nA = all.filter(x => x.job === 'A_point').length, nB = all.length - nA, doneA = Math.min(st.cursor, nA), doneB = Math.max(0, st.cursor - nA);
    const snap = (key, stage, label, upto, done, total) => { const v = SM.view(g, upto);
      W(`${pdir}/states/${st.run}_${key}.json`, { id: `${st.run}_${key}`, label, stage, created: new Date().toISOString(), ms: Date.now() - st.started,
        progress: { done, total, complete: done >= total }, provenance: { model: st.agent, calls: st.cursor, pipeline: 'story_atom_service' }, counts: { timepoints: st.tps.length, nodes: v.nodes.length, edges: v.edges.length },
        graph: { project: { id: st.run, name, sourceName: st.source }, source: { name: st.source, text: src },
          timepoints: st.tps.map((t, i) => ({ id: t.id, index: i, label: `time point ${i + 1}`, start: i * 100, end: i * 100 + 100 })), nodes: v.nodes, edges: v.edges } }); };
    snap('temporal', 'pregraph', 'Stage 1 · Temporal pass', 'A', doneA, nA);
    if (doneB > 0 || doneA >= nA) snap('repair', 'adjust', 'Stage 2 · Graph repair', 'B', doneB, nB);
    return; }
  const grpOf = (k, n) => (g.sorted?.[k] || []).find(x => x.members.includes(n));
  const nodes = new Map(), edges = [], seen = new Set();
  for (const f of g.finds.filter(f => f.layer === 'p1')) {
    const lab = label(f), grp = grpOf(f.kind, lab);
    const id = grp?.id || (PFX[f.kind] ? PFX[f.kind] + slug(lab) : `${f.kind}:${slug(lab)}`);
    if (!nodes.has(id)) nodes.set(id, { id, type: UI_TYPE[f.kind] || f.kind, label: grp?.name || lab,
      props: { aliases: (grp?.members || []).filter(m => m !== grp.name), evidence: grp?.evidence || [], reason: grp?.reason || '', sorted: !!grp } });
    const e = `${id}|${f.tp}`; if (!seen.has(e)) { seen.add(e); edges.push({ source: id, target: f.tp, kind: 'present_at' }); }
  }
  // L6 -> L4 "comes from" edges
  for (const [k, list] of Object.entries(g.sorted || {})) for (const x of list) for (const fn of x.from || []) {
    let tgt = null; for (const a of L4_ANCHORS) { const ag = (g.sorted?.[a] || []).find(y => y.name === fn || y.members.includes(fn)); if (ag) { tgt = ag.id; break; } }
    if (tgt && nodes.has(x.id)) edges.push({ source: x.id, target: tgt, kind: 'comes_from' });
  }
  const layer = Object.keys(g.sorted || {}).length ? `sorted (${Object.keys(g.sorted).join(', ')})` : 'pass 1';
  W(`${pdir}/states/${st.run}_live.json`, { id: `${st.run}_live`, label: `${name} · ${layer}`, stage: 'pregraph', created: new Date().toISOString(), ms: Date.now() - st.started,
    provenance: { model: st.agent, calls: st.cursor, pipeline: 'story_atom_service' }, counts: { timepoints: st.tps.length, nodes: nodes.size, edges: edges.length },
    graph: { project: { id: st.run, name, sourceName: st.source }, source: { name: st.source, text: src },
      timepoints: st.tps.map((t, i) => ({ id: t.id, index: i, label: `time point ${i + 1}`, start: i * 100, end: i * 100 + 100 })), nodes: [...nodes.values()], edges } });
}
