#!/usr/bin/env node
// HIPPOCAMPUS — external memory + context delivery for an LLM agent building the Story Atom graph, pass 1.
// The agent never holds the story. Each packet hands it one batch of pre-cut time points + the roster it has built so far
// (inside THIS run only) + the instructions. The agent returns labels; we store them and hand back the next packet.
//   node src/hippo/cli.mjs init <source.txt> [batchSize]   -> new run, prints first packet
//   node src/hippo/cli.mjs next <runId>                     -> reprints the current packet
//   node src/hippo/cli.mjs submit <runId> <answer.json>     -> stores the batch, prints next packet or DONE
import { readFileSync, writeFileSync, mkdirSync, existsSync, appendFileSync } from 'node:fs';
import { resolve, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createHash } from 'node:crypto';
import { chunkIntoTemporalPoints } from '../pregraph/beat_chunker.js';
const REPO = resolve(dirname(fileURLToPath(import.meta.url)), '../..');
const RUNS = resolve(REPO, 'records/hippo');
const [cmd, a1, a2] = process.argv.slice(2);
const die = m => { console.log('ERROR: ' + m); process.exit(1); };
const J = p => JSON.parse(readFileSync(p, 'utf8')), W = (p, o) => writeFileSync(p, JSON.stringify(o, null, 1));

const RULES = `TASK (pass 1 of the Story Atom graph): for EACH time point in the batch, list
  cast      = explicit proper names of people present, acting, speaking or mentioned (e.g. "Julie", "Evan Mercer", "Officer Reed")
  locations = explicit proper names of places (e.g. "Phoenix", "Last Light Bar"); also a scene-heading place if one is in the text
  dialogue  = for each spoken line in the batch: who speaks, and the time point where it STARTS and where it ENDS.
              Do NOT copy or rewrite the dialogue text — ids only. If a line runs past the end of this batch, set "open": true.
Rules: names only — no pronouns, no roles ("the bartender"), no descriptions. If a person/place already in the ROSTER is meant,
use the ROSTER spelling exactly. Time points overlap their neighbours; label each one by what is in its own text. Empty lists are fine.
REPLY by writing this JSON to a file and running: node src/hippo/cli.mjs submit <runId> <thatFile>
{"batch": <n>, "points": [{"tp": "<id>", "cast": [], "locations": []}, ...],
 "dialogue": [{"speaker": "<name>", "start": "<tp id>", "end": "<tp id>", "open": false}]}  — one points entry per time point, same ids.`;

// LIVE UI: mirror the run as a navigator project; the same state file is overwritten after every batch so a refresh shows progress.
const TYPE = { character: 'L4.characters', location: 'L4.locations', dialogue: 'L4.dialogue' };
function publish(dir) {
  const st = J(`${dir}/state.json`), tps = J(`${dir}/timepoints.json`), g = J(`${dir}/graph.json`);
  const pdir = resolve(REPO, 'records/projects', st.run); mkdirSync(`${pdir}/states`, { recursive: true });
  const name = `LLM pass 1 · ${st.agent || 'agent'} · cast, locations, dialogue`, text = readFileSync(st.source, 'utf8');
  W(`${pdir}/project.json`, { id: st.run, name, source: st.source, created: new Date(st.started).toISOString(), chars: text.length, pipeline: 'hippo_llm_pass1', model_calls: st.batches });
  if (!existsSync(`${pdir}/source.txt`)) writeFileSync(`${pdir}/source.txt`, text);
  W(`${pdir}/states/${st.run}_live.json`, { id: `${st.run}_live`, label: `LLM pass 1 · ${st.batches}/${Math.ceil(tps.length / st.size)} batches`, stage: 'pregraph',
    created: new Date().toISOString(), ms: Date.now() - st.started, provenance: { model: st.agent || null, calls: st.batches, pipeline: 'hippo' },
    counts: { timepoints: tps.length, nodes: g.nodes.length, edges: g.edges.length },
    graph: { project: { id: st.run, name, sourceName: st.source }, source: { name: st.source, text },
      timepoints: tps.map(t => ({ id: t.id, index: t.index, label: t.scene || `time point ${t.index + 1}`, start: t.index * 100, end: t.index * 100 + 100 })),
      nodes: g.nodes.map(n => ({ ...n, type: TYPE[n.type] || n.type })), edges: g.edges } });
}

function packet(dir) {
  const st = J(`${dir}/state.json`), tps = J(`${dir}/timepoints.json`);
  if (st.cursor >= tps.length) return `DONE. run ${st.run}: ${tps.length} time points, ${st.batches} batches. Graph: ${dir}/graph.json`;
  const batch = tps.slice(st.cursor, st.cursor + st.size);
  st.issued = Date.now(); W(`${dir}/state.json`, st);
  return [`RUN ${st.run} · batch ${st.batches + 1} of ${Math.ceil(tps.length / st.size)} · time points ${st.cursor + 1}-${st.cursor + batch.length} of ${tps.length}`,
    RULES.replace('<runId>', st.run).replace('<n>', st.batches + 1),
    `ROSTER so far — cast: ${Object.keys(st.cast).join(', ') || '(none yet)'} | locations: ${Object.keys(st.locations).join(', ') || '(none yet)'}`,
    'BATCH:', ...batch.map(t => `[${t.id}] ${t.text}`)].join('\n');
}

if (cmd === 'init') {
  if (!a1 || !existsSync(a1)) die('init needs a source file');
  const text = readFileSync(a1, 'utf8'), size = Number(a2) || 10;
  const run = 'hippo_' + new Date().toISOString().replace(/[-:.]/g, '').replace('T', '_').slice(0, 15);
  const dir = `${RUNS}/${run}`; mkdirSync(`${dir}/batches`, { recursive: true });
  const W25 = text.split(/\s+/).filter(Boolean);
  const pts = chunkIntoTemporalPoints(text).map((t, i) => {
    const m = /tokens (\d+)-(\d+)/.exec(JSON.stringify(t.source_slice));
    const body = t.source_slice?.text ?? (m ? W25.slice(+m[1] - 1, +m[2]).join(' ') : '');
    return { id: t.tp_id, index: i, scene: t.scene_slugline ?? null, text: body.replace(/\s+/g, ' ').trim() };
  });
  if (!pts.length || !pts[0].text) die('time points have no text — chunker shape changed');
  W(`${dir}/timepoints.json`, pts);
  W(`${dir}/state.json`, { run, agent: process.env.HIPPO_AGENT || null, source: resolve(a1), sha256: createHash('sha256').update(text).digest('hex'), size, cursor: 0, batches: 0, started: Date.now(), cast: {}, locations: {} });
  W(`${dir}/graph.json`, { run, timepoints: pts.map(p => ({ id: p.id, index: p.index })), nodes: [], edges: [] });
  publish(dir);
  console.log(packet(dir));
} else if (cmd === 'next') {
  console.log(packet(`${RUNS}/${a1}`));
} else if (cmd === 'submit') {
  const dir = `${RUNS}/${a1}`; if (!existsSync(dir)) die('no such run');
  const st = J(`${dir}/state.json`), tps = J(`${dir}/timepoints.json`), g = J(`${dir}/graph.json`);
  let ans; try { ans = J(a2); } catch (e) { die('answer file is not valid JSON: ' + e.message); }
  const want = tps.slice(st.cursor, st.cursor + st.size).map(t => t.id);
  const got = (ans.points || []).map(p => p.tp);
  const missing = want.filter(id => !got.includes(id)); if (missing.length) die('missing time points: ' + missing.join(', ') + ' — resubmit the whole batch');
  const ms = Date.now() - (st.issued || Date.now());
  for (const p of ans.points.filter(p => want.includes(p.tp))) {
    for (const [kind, list, reg] of [['cast', p.cast, st.cast], ['location', p.locations, st.locations]]) {
      for (const raw of list || []) { const name = String(raw).trim(); if (!name) continue;
        const type = kind === 'location' ? 'location' : 'character', nid = `${type}:${name}`;
        if (!g.nodes.find(n => n.id === nid)) g.nodes.push({ id: nid, type, label: name });
        reg[name] = (reg[name] || 0) + 1;
        g.edges.push({ source: nid, target: p.tp, kind: kind === 'speaks' ? 'speaks_at' : 'present_at', batch: st.batches + 1 }); }
    }
  }
  // dialogue: one node per spoken line, linked to its speaker and its start/end time points. No dialogue text is stored or rewritten.
  for (const d of ans.dialogue || []) {
    const name = String(d.speaker || '').trim(); if (!name || !d.start) continue;
    const did = `dialogue:${st.batches + 1}:${(g.nodes.filter(n => n.type === 'dialogue').length + 1)}`;
    g.nodes.push({ id: did, type: 'dialogue', label: `${name} line`, props: { speaker: name, start: d.start, end: d.end || d.start, open: !!d.open } });
    if (!g.nodes.find(n => n.id === `character:${name}`)) g.nodes.push({ id: `character:${name}`, type: 'character', label: name });
    st.cast[name] = (st.cast[name] || 0) + 1;
    g.edges.push({ source: `character:${name}`, target: did, kind: 'speaks', batch: st.batches + 1 });
    g.edges.push({ source: did, target: d.start, kind: 'starts_at', batch: st.batches + 1 });
    g.edges.push({ source: did, target: d.end || d.start, kind: 'ends_at', batch: st.batches + 1 });
  }
  W(`${dir}/batches/${String(st.batches + 1).padStart(3, '0')}.json`, { batch: st.batches + 1, ms, time_points: want, answer: ans });
  appendFileSync(`${dir}/log.jsonl`, JSON.stringify({ batch: st.batches + 1, ms, at: new Date().toISOString() }) + '\n');
  st.cursor += st.size; st.batches++; W(`${dir}/state.json`, st); W(`${dir}/graph.json`, g); publish(dir);
  console.log(`STORED batch ${st.batches} (${ms} ms).\n` + packet(dir));
} else die('usage: init <source> [batchSize] | next <runId> | submit <runId> <answer.json>');
