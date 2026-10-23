// PREGRAPH STAGE 1 GATHER on the REAL Julie fixture through a real local store.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { createLocalStore } from '../../service/sa/store/local.mjs';
import { callTool } from '../../service/sa/tools.mjs';
import { currentJob } from '../../service/sa/pass.mjs';
import { loadGraph } from '../../service/sa/validator.mjs';
import { countTokens } from '../../service/sa/tokens.mjs';
import { STAGE1_INSTRUCTION, stage1Windows, parseJudgment, verbatimGate, gatherForms, applyGathered } from '../../service/sa/pregraph-gather.mjs';

const RAW = fs.readFileSync(new URL('../fixtures/Julie_opening_1500w.txt', import.meta.url), 'utf8');
const SOURCE = RAW.replace(/\r\n?/g, '\n').trim();   // ingest normalizes line endings, BOM and outer whitespace; the windows concatenate to this

async function project() {
  const store = await createLocalStore({ dir: fs.mkdtempSync(path.join(os.tmpdir(), 'sa-pg-')) });
  await store.insert('sa_users', { id: 'user_local', email: null, display_name: 'local', auth_subject: null });
  const { project_id } = await callTool({ store, deps: {} }, 'user_local', 'story_atom_start', { text: RAW, name: 'Julie' });
  for (let i = 0; i < 200 && (await currentJob(store, project_id)).stage !== 'extract'; i++) await new Promise(r => setTimeout(r, 50));
  return { store, project_id };
}
const judge = (o = {}) => ({ characters: [], dialogue: [], props: [], locations: [], ...o });
const nodes = (g, kind) => [...g.nodes.values()].filter(n => n.kind === kind);

test('STAGE1_INSTRUCTION is well under 300 tokens', () => {
  const n = countTokens(STAGE1_INSTRUCTION);
  console.log('STAGE1_INSTRUCTION tokens =', n);
  assert.ok(n < 300, `got ${n}`);
});

test('parseJudgment tolerates fences and prose, coerces lists, rejects garbage', () => {
  const j = parseJudgment('Sure!\n```json\n{"characters":["A"],"dialogue":["hi",{"speaker":"A","text":"yo"},{"text":""}]}\n```\nDone.');
  assert.deepEqual(j, { characters: ['A'], dialogue: [{ text: 'hi' }, { speaker: 'A', text: 'yo' }, { text: '' }], props: [], locations: [] });
  assert.equal(parseJudgment('no json here'), null);
  assert.equal(parseJudgment('{"x":1}'), null);
});

test('verbatimGate keeps exact substrings, rejects altered strings, speaker-only reject keeps the line', () => {
  const w = 'EVAN says “Don\'t go.” and picks up the Glass.';
  const g = verbatimGate(w, judge({
    characters: ['EVAN', 'Evan', 'EVAN'], props: ['the Glass', 'the glass'], locations: ['the bar'],
    dialogue: [{ text: 'Don\'t go.', speaker: 'EVAN' }, { text: 'Don\'t go.' }, { text: 'Don’t go.' }, { text: 'Please stay.' }, { text: 'Glass', speaker: 'Evan' }, { text: '' }],
  }));
  assert.deepEqual(g.judgment.characters, ['EVAN']);
  assert.deepEqual(g.judgment.props, ['the Glass']);
  assert.deepEqual(g.judgment.locations, []);
  assert.deepEqual(g.judgment.dialogue, [{ text: 'Don\'t go.', speaker: 'EVAN' }, { text: 'Glass' }]);
  const rej = g.rejects.map(r => `${r.field}:${r.value}`).sort();
  assert.deepEqual(rej, ['characters:Evan', 'dialogue.speaker:Evan', 'dialogue.text:Don’t go.', 'dialogue.text:Please stay.', 'locations:the bar', 'props:the glass'].sort());
});

test('stage1Windows lists every time point in order with the extracted flag', async () => {
  const { store, project_id } = await project();
  const ws = await stage1Windows(store, project_id);
  assert.ok(ws.length > 20);
  assert.equal(ws.map(w => w.text).join(''), SOURCE, 'windows concatenate to the source');
  assert.ok(ws.every((w, i) => w.order === ws[0].order + i && w.extracted === false));
  await store.close();
});

// A real window boundary inside a line of the fixture: line starts in window N and ends in window N+1.
function straddle(ws) {
  const offs = []; let run = 0;
  for (const w of ws) { offs.push(run); run += w.text.length; }
  let pos = 0;
  for (const line of SOURCE.split('\n')) {
    const s = pos, e = pos + line.length; pos = e + 1;
    if (line.trim().length < 20) continue;
    for (let n = 0; n + 1 < ws.length; n++) {
      const b = offs[n + 1];
      if (s >= offs[n] && s < b && e > b && e <= b + ws[n + 1].text.length) {
        return { n, line, a: SOURCE.slice(s, b), b: SOURCE.slice(b, e) };
      }
    }
  }
  return null;
}

test('dialogue line straddling a real window boundary is joined: exact source substring, both time points', async () => {
  const { store, project_id } = await project();
  const ws = await stage1Windows(store, project_id);
  const st = straddle(ws);
  assert.ok(st, 'fixture has a line cut by a window boundary');
  const js = new Map(ws.map(w => [w.time_point, judge()]));
  js.set(ws[st.n].time_point, judge({ dialogue: [{ text: st.a }] }));
  js.set(ws[st.n + 1].time_point, judge({ dialogue: [{ text: st.b }] }));
  for (const [tp, j] of js) assert.deepEqual(verbatimGate(ws.find(w => w.time_point === tp).text, j).rejects, []);
  const forms = gatherForms(ws, js);
  assert.equal(forms.get(ws[st.n].time_point).dialogue[0].name, st.line);
  assert.deepEqual(forms.get(ws[st.n].time_point).dialogue[0].time_points, [ws[st.n].time_point, ws[st.n + 1].time_point]);
  assert.equal(forms.get(ws[st.n + 1].time_point).dialogue.length, 0);
  assert.equal(forms.get(ws[st.n + 1].time_point).continues.length, 1);
  const r = await applyGathered(store, project_id, forms);
  assert.equal(r.done, true);
  assert.equal(r.applied.reduce((n, a) => n + a.rejected, 0), 0);
  const d = nodes(await loadGraph(store, project_id), 'dialogue');
  assert.equal(d.length, 1);
  assert.equal(d[0].name, st.line);
  assert.ok(SOURCE.includes(d[0].name));
  assert.deepEqual([...d[0].time_points].sort(), [ws[st.n].time_point, ws[st.n + 1].time_point].sort());
  await store.close();
});

test('same character across windows is ONE node on every time point; JULIE and Julie stay separate', async () => {
  const { store, project_id } = await project();
  const ws = await stage1Windows(store, project_id);
  const has = (w, s) => w.text.includes(s);
  const evanWs = ws.filter(w => has(w, 'EVAN'));
  assert.ok(evanWs.length >= 3);
  const upper = ws.find(w => has(w, 'JULIE')), mixed = ws.find(w => /Julie/.test(w.text));
  assert.ok(upper && mixed, 'fixture has both JULIE and Julie');
  const js = new Map(ws.map(w => {
    const c = [];
    if (has(w, 'EVAN')) c.push('EVAN');
    if (w === upper) c.push('JULIE');
    if (w === mixed) c.push('Julie');
    return [w.time_point, judge({ characters: c })];
  }));
  const r = await applyGathered(store, project_id, gatherForms(ws, js));
  assert.equal(r.applied.reduce((n, a) => n + a.rejected, 0), 0);
  const g = await loadGraph(store, project_id);
  const evan = nodes(g, 'characters').filter(n => n.name === 'EVAN');
  assert.equal(evan.length, 1);
  assert.deepEqual([...evan[0].time_points].sort(), evanWs.map(w => w.time_point).sort());
  const names = nodes(g, 'characters').map(n => n.name);
  assert.ok(names.includes('JULIE') && names.includes('Julie'), names.join(','));
  const tp = await store.get('sa_time_points', { project_id, id: evanWs[1].time_point });
  assert.ok(tp.cast.includes(evan[0].id));
  await store.close();
});

test('identical lines in different non-adjacent windows stay two dialogue nodes', async () => {
  const { store, project_id } = await project();
  const ws = await stage1Windows(store, project_id);
  const i = ws.findIndex(w => w.text.includes('EVAN')), j = ws.findIndex((w, k) => k > i + 1 && w.text.includes('EVAN'));
  assert.ok(i >= 0 && j > i + 1);
  const js = new Map(ws.map(w => [w.time_point, judge()]));
  js.set(ws[i].time_point, judge({ dialogue: [{ text: 'EVAN' }] }));
  js.set(ws[j].time_point, judge({ dialogue: [{ text: 'EVAN' }] }));
  await applyGathered(store, project_id, gatherForms(ws, js));
  const d = nodes(await loadGraph(store, project_id), 'dialogue');
  assert.equal(d.length, 2);
  assert.ok(d.every(n => n.name === 'EVAN' && n.time_points.length === 1));
  await store.close();
});

test('full apply over ALL Julie windows leaves extract with 0 rejected; every dialogue name is in the source', async () => {
  const { store, project_id } = await project();
  const ws = await stage1Windows(store, project_id);
  const js = new Map();
  for (const w of ws) {
    const lines = w.text.split('\n').map(l => l.trim()).filter(Boolean).slice(0, 3);
    const raw = judge({
      characters: ['EVAN', 'MILO', 'JULIE'].filter(c => w.text.includes(c)),
      locations: w.text.includes('THE LAST LIGHT BAR') ? ['THE LAST LIGHT BAR'] : [],
      props: ['jukebox', 'coaster'].filter(p => w.text.includes(p)),
      dialogue: lines.map(l => ({ text: l, ...(w.text.includes('EVAN') && l.startsWith('EVAN') ? { speaker: 'EVAN' } : {}) })),
    });
    const g = verbatimGate(w.text, raw);
    assert.deepEqual(g.rejects, []);
    js.set(w.time_point, g.judgment);
  }
  const r = await applyGathered(store, project_id, gatherForms(ws, js));
  assert.equal(r.done, true);
  assert.equal(r.applied.length, ws.length);
  assert.equal(r.applied.reduce((n, a) => n + a.rejected, 0), 0);
  assert.notEqual((await currentJob(store, project_id)).stage, 'extract');
  const g = await loadGraph(store, project_id);
  const d = nodes(g, 'dialogue');
  assert.ok(d.length > 10);
  for (const n of d) assert.ok(SOURCE.includes(n.name), n.name);
  assert.ok(d.some(n => (g.parents.get(n.id) || []).length), 'speaker parents linked');
  await store.close();
});

test('a null window and a flagged window still advance the cursor; flagged raises an open flag', async () => {
  const { store, project_id } = await project();
  const ws = await stage1Windows(store, project_id);
  const forms = new Map(ws.map(w => [w.time_point, null]));
  forms.set(ws[1].time_point, { flagged: true });
  const r = await applyGathered(store, project_id, forms);
  assert.equal(r.done, true);
  assert.equal(r.applied.length, ws.length);
  assert.ok(r.applied[0].empty && r.applied[1].empty);
  const flags = (await store.list('sa_flags', { project_id, status: 'open' })).filter(f => f.message.startsWith('stage1_unverbatim'));
  assert.equal(flags.length, 1);
  assert.equal(flags[0].node, ws[1].time_point);
  await store.close();
});

test('a missing time point stops the writer (waiting_for); only the first 3 windows apply, cursor stays at the 4th', async () => {
  const { store, project_id } = await project();
  const ws = await stage1Windows(store, project_id);
  const all = gatherForms(ws, new Map(ws.map(w => [w.time_point, judge()])));
  const first3 = new Map(ws.slice(0, 3).map(w => [w.time_point, all.get(w.time_point)]));
  const r = await applyGathered(store, project_id, first3);
  assert.equal(r.applied.length, 3);
  assert.equal(r.done, false);
  assert.equal(r.waiting_for, ws[3].time_point);
  const cur = await currentJob(store, project_id);
  assert.equal(cur.stage, 'extract');
  assert.equal(cur.time_points[0], ws[3].time_point);
  await store.close();
});

test('a chain split across two applyGathered calls is still joined to the earlier node', async () => {
  const { store, project_id } = await project();
  const ws = await stage1Windows(store, project_id);
  const st = straddle(ws);
  assert.ok(st);
  const js = new Map(ws.map(w => [w.time_point, judge()]));
  js.set(ws[st.n].time_point, judge({ dialogue: [{ text: st.a }] }));
  js.set(ws[st.n + 1].time_point, judge({ dialogue: [{ text: st.b }] }));
  const forms = gatherForms(ws, js);
  const part = (from, to) => new Map(ws.slice(from, to).map(w => [w.time_point, forms.get(w.time_point)]));
  const r1 = await applyGathered(store, project_id, part(0, st.n + 1));
  assert.equal(r1.done, false);
  assert.equal(r1.waiting_for, ws[st.n + 1].time_point);
  const r2 = await applyGathered(store, project_id, part(st.n + 1, ws.length));
  assert.equal(r2.done, true);
  assert.equal(r2.applied.reduce((n, a) => n + a.rejected, 0), 0);
  const d = nodes(await loadGraph(store, project_id), 'dialogue');
  assert.equal(d.length, 1);
  assert.equal(d[0].name, st.line);
  assert.deepEqual([...d[0].time_points].sort(), [ws[st.n].time_point, ws[st.n + 1].time_point].sort());
  await store.close();
});
