import test from 'node:test';
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createServer } from 'node:net';

// Living stage: status gate, overview + PROMPT C greeting, story_atom_change accept/reject
// replies, and story_atom_add_source through both stages (EXTRACT + REHYDRATE).
test('living stage gates, greets, change-rejects, and add_source re-satisfies', async () => {
  const data = mkdtempSync(join(tmpdir(), 'storyatom-living-'));
  const lease = createServer(); await new Promise(r => lease.listen(0, '127.0.0.1', r));
  const port = lease.address().port; await new Promise(r => lease.close(r));
  const server = spawn(process.execPath, ['service/server.mjs'], { env: { ...process.env, PORT: String(port), SA_TEXT_ONLY: 'true', SA_DATA_DIR: data, SA_RUNS_DIR: join(data, 'runs') }, stdio: ['ignore', 'pipe', 'pipe'] });
  let sid, id = 0;
  try {
    await new Promise((resolve, reject) => { server.stdout.once('data', resolve); server.once('error', reject); server.once('exit', code => reject(new Error('server exited ' + code))); });
    const rpc = async (method, params) => {
      const r = await fetch(`http://127.0.0.1:${port}/mcp`, { method: 'POST', headers: { 'Content-Type': 'application/json', ...(sid ? { 'Mcp-Session-Id': sid } : {}) }, body: JSON.stringify({ jsonrpc: '2.0', id: ++id, method, params }) });
      sid = r.headers.get('mcp-session-id') || sid;
      assert.equal(r.status, 200); const b = await r.json(); assert.ok(!b.error); return b.result;
    };
    const call = async (name, args = {}) => { const r = await rpc('tools/call', { name, arguments: args }); return r.isError ? r : JSON.parse(r.content[0].text); };

    // --- pregraph first: 51 words -> 3 time points -> 3 A_point jobs + 1 B_window job
    let job = await call('story_atom_start', { text: Array.from({ length: 51 }, (_, i) => `word${i}`).join(' '), name: 'living-test' });
    const run = job.run;
    assert.equal(job.source_status, 'preparing');
    for (let attempt = 0; job.source_status === 'preparing' && attempt < 100; attempt++) {
      await new Promise(resolve => setTimeout(resolve, 5));
      job = await call('story_atom_next', { run });
    }
    assert.equal(job.jobs_total, 4);

    // GATE: living tools refuse while the pregraph is UNSATISFIED
    const gate = await call('story_atom_find', { run, query: 'word' });
    assert.equal(gate.rejected, 'Pregraph not finished — continue with story_atom_next.');
    const gate2 = await call('story_atom_change', { run, add_nodes: [{ id: 'genre_x', type: 'genre', label: 'x' }] });
    assert.equal(gate2.rejected, 'Pregraph not finished — continue with story_atom_next.');
    const gate3 = await call('story_atom_add_source', { run, text: 'more words here' });
    assert.equal(gate3.rejected, 'Pregraph not finished — continue with story_atom_next.');

    while (!job.done) {
      let answer;
      if (job.job === 'A_point') { const tp = job.time_points.split('..')[0]; answer = { nodes: [{ id: 'location_test_room', type: 'location', label: 'Test room', at: [tp] }], edges: [] }; }
      else answer = { merges: [], inside: [], splits: [], speakers: [] };
      job = await call('story_atom_submit', { run, answer });
    }
    const st0 = (await call('story_atom_runs')).find(r => r.run === run);
    assert.equal(st0.satisfaction, 'SATISFIED');

    // GREETING: first living-stage contact returns overview + PROMPT C
    const first = await call('story_atom_find', { run });
    assert.ok(first.welcome, 'overview expected on first contact');
    assert.equal(first.welcome.run, run);
    assert.equal(first.welcome.time_points, 3);
    assert.ok(first.welcome.schema.L1.includes('time') && first.welcome.schema.L6.includes('dialogue'));
    assert.match(first.prompt, /Root Atoms/);
    assert.equal(first.source.length, 3, 'every read returns the verbatim slices it touches');
    assert.match(first.source[0].text, /^word0 word1 word2 /);

    // CHANGE REJECTIONS (structure checks only)
    const rUnknown = await call('story_atom_change', { run, add_nodes: [{ id: 'dragon_x', type: 'dragon', label: 'x', notes: '', at: [], basis: 'knowledge' }] });
    assert.equal(rUnknown.rejected, 'Unknown type: dragon. Use a type from the schema.');
    const rGate = await call('story_atom_change', { run, add_nodes: [{ id: 'world_x', type: 'world', label: 'x', notes: '', at: [], basis: 'knowledge' }] });
    assert.equal(rGate.rejected, 'No L1/L2 notes yet. Establish Root Atoms and Story Foundations first.');
    // establish L1 + L2
    const ok1 = await call('story_atom_change', { run, add_nodes: [
      { id: 'time_main', type: 'time', label: 'Main timeline', notes: 'the spine', at: [], basis: 'knowledge' },
      { id: 'genre_noir', type: 'genre', label: 'Noir', notes: '', at: [], basis: 'knowledge' },
      { id: 'setting_city', type: 'setting', label: 'A city', notes: '', at: [], basis: 'knowledge' },
    ] });
    assert.equal(ok1.revision, 1); assert.equal(ok1.changed.length, 3);
    // now L3 is allowed
    const okL3 = await call('story_atom_change', { run, add_nodes: [{ id: 'world_rain', type: 'world', label: 'Rain', notes: '', at: ['time_point_0001'], basis: 'source', evidence: ['time_point_0001'] }] });
    assert.equal(okL3.revision, 2);
    const rDup = await call('story_atom_change', { run, add_nodes: [{ id: 'world_rain', type: 'world', label: 'Rain again', notes: '', at: [], basis: 'knowledge' }] });
    assert.equal(rDup.rejected, 'world_rain already exists. Extend it instead.');
    const rEdge = await call('story_atom_change', { run, add_edges: [{ from: 'genre_noir', to: 'ghost_node', relation: 'wants' }] });
    assert.equal(rEdge.rejected, 'Edge points to a node that does not exist: ghost_node');
    const rMerge = await call('story_atom_change', { run, merges: [{ into: 'genre_noir', members: ['world_rain'] }] });
    assert.equal(rMerge.rejected, 'Merge needs a reason.');

    // accepted: edge, update, merge with reason
    const ok2 = await call('story_atom_change', { run, add_edges: [{ from: 'world_rain', to: 'setting_city', relation: 'part_of' }], update_nodes: [{ id: 'genre_noir', notes: 'hardboiled' }] });
    assert.equal(ok2.revision, 3); assert.equal(ok2.changed.length, 2);
    // reads: node + window + source
    const n = await call('story_atom_node', { run, id: 'world_rain' });
    assert.equal(n.node.label, 'Rain'); assert.equal(n.edges.length, 1); assert.equal(n.source[0].id, 'time_point_0001');
    const w = await call('story_atom_window', { run, from: 'time_point_0001', to: 'time_point_0002' });
    assert.equal(w.time_points.length, 2); assert.ok(w.nodes.length >= 1);
    const s = await call('story_atom_source', { run, time_points: ['time_point_0003'] });
    assert.equal(s.source.length, 1); assert.match(s.source[0].text, /word50/);
    const f = await call('story_atom_find', { run, query: 'noir', level: 'L1' });
    assert.equal(f.nodes.length, 1); assert.equal(f.nodes[0].id, 'genre_noir');

    // --- ADD SOURCE: both stages
    const add = await call('story_atom_add_source', { run, text: Array.from({ length: 30 }, (_, i) => `new${i}`).join(' ') });
    assert.equal(add.status, 'UNSATISFIED');
    assert.deepEqual(add.new_time_points, ['time_point_0004', 'time_point_0005']);
    let st1 = (await call('story_atom_runs')).find(r => r.run === run);
    assert.equal(st1.satisfaction, 'UNSATISFIED');
    // living tools refuse again during extract
    const gate4 = await call('story_atom_find', { run, query: 'noir' });
    assert.equal(gate4.rejected, 'Pregraph not finished — continue with story_atom_next.');
    // stage 1 EXTRACT: one A_point job per new point, frozen Stage A checks still apply
    let j2 = await call('story_atom_next', { run });
    assert.equal(j2.job, 'A_point');
    assert.equal(j2.time_points, 'time_point_0004..time_point_0004');
    assert.match(j2.instructions, /TEMPORAL PASS/);
    assert.match(j2.source, /new0 new1/);
    const badA = await call('story_atom_submit', { run, answer: { nodes: [], edges: [] } });
    assert.ok(badA.rejected, 'frozen Stage A location check still applies to new points');
    j2 = await call('story_atom_submit', { run, answer: { nodes: [{ id: 'location_new_place', type: 'location', label: 'New place', at: ['time_point_0004'] }], edges: [] } });
    assert.equal(j2.job, 'A_point');
    assert.equal(j2.time_points, 'time_point_0005..time_point_0005');
    j2 = await call('story_atom_submit', { run, answer: { nodes: [{ id: 'location_new_place', type: 'location', label: 'New place', at: ['time_point_0005'] }], edges: [] } });
    assert.equal(j2.job, 'C_rehydrate');
    assert.match(j2.instructions, /REHYDRATE AFFECTED KNOWLEDGE/);
    // submit cannot complete the rehydrate job
    const badSubmit = await call('story_atom_submit', { run, answer: {} });
    assert.ok(badSubmit.rejected);
    // during rehydrate the living tools work
    const liveDuring = await call('story_atom_find', { run, query: 'new' });
    assert.ok(!liveDuring.rejected);
    // stage 2 REHYDRATE: place the new point first in the timeline, merge a duplicate, then done
    const hyd = await call('story_atom_change', { run, place_time_points: [{ time_point: 'time_point_0004', before: 'time_point_0001' }], add_nodes: [{ id: 'genre_noir_fiction', type: 'genre', label: 'Noir fiction', notes: '', at: [], basis: 'knowledge' }] });
    assert.equal(hyd.revision, 4);
    const hyd2 = await call('story_atom_change', { run, merges: [{ into: 'genre_noir', members: ['genre_noir_fiction'], reason: 'same genre, fuller label' }] });
    assert.match(hyd2.changed[0], /merged genre_noir_fiction into genre_noir/);
    const genreNow = await call('story_atom_node', { run, id: 'genre_noir' });
    assert.equal(genreNow.node.label, 'Noir');
    const order = await call('story_atom_window', { run, from: 'time_point_0004', to: 'time_point_0004' });
    assert.equal(order.time_points[0].text.split(' ')[0], 'new0');
    const done = await call('story_atom_change', { run, done: true });
    assert.equal(done.satisfied, 'SATISFIED'); assert.equal(done.done, true);
    const st2 = (await call('story_atom_runs')).find(r => r.run === run);
    assert.equal(st2.satisfaction, 'SATISFIED'); assert.equal(st2.done, true);
    // timeline order really changed: first time point is now time_point_0004
    const all = await call('story_atom_source', { run, time_points: ['time_point_0004', 'time_point_0001'] });
    assert.match(all.source[0].text, /new0/);
    // and the graph still greets exactly once: no welcome on later calls
    const later = await call('story_atom_find', { run });
    assert.ok(!later.welcome);
  } finally { server.kill(); await new Promise(r => server.once('exit', r)); rmSync(data, { recursive: true, force: true }); }
});
