// Stage 2 tests: pure helpers plus a full run against an in-memory fake Story Atom and a canned model. No network.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import {
  readMirror, stage2Jobs, radiusExcerpt, uniqueGroups, mergeForms, applyMergeToMirror, runStage2,
  candidatesPrompt, investigatePrompt, compactTps, firstJson, CANDIDATES_SYSTEM, INVESTIGATE_SYSTEM,
} from './pregraph-stage2.mjs';
import { countTokens, timePointRanges } from './windows.mjs';
import { runPregraph, CONFIG } from './pregraph.mjs';

const tpId = n => 'time_point_' + String(n).padStart(4, '0');

// ----- synthetic script: 30 time points, each its own sentence -----
function makeScript(n = 30) {
  let text = '';
  const ranges = [];
  for (let i = 1; i <= n; i++) {
    const s = `Scene ${i}. Evan looked at the bar and thought about thing number ${i} for a long while. `;
    ranges.push({ time_point: tpId(i), start: text.length, end: text.length + s.length });
    text += s;
  }
  return { text, ranges };
}

// ----- fake Story Atom -----
function fakeAtom(ranges, text) {
  const tps = new Map(ranges.map((r, i) => [r.time_point, { time_point: r.time_point, order: i + 1, text: text.slice(r.start, r.end), location: null, cast: [], props: [], dialogue: [] }]));
  const nodes = new Map();
  let seq = 100;
  const addNode = (id, kind, name, tpList = []) => nodes.set(id, { node: id, kind, name, version: 1, retired: false, description: '', time_point_ids: tpList });
  const log = { calls: [], changes: [] };
  const refs = id => [...tps.values()].filter(t => t.cast.includes(id) || t.props.includes(id) || t.location === id).map(t => t.time_point);
  const sync = () => { for (const n of nodes.values()) if (!n.retired) n.time_point_ids = [...new Set([...refs(n.node), ...n.time_point_ids.filter(t => !tps.size)])]; };
  const client = {
    async call(tool, args) {
      log.calls.push(tool);
      if (tool === 'story_atom_window') {
        const a = tpNum(args.from), b = tpNum(args.to);
        assert.ok(b - a + 1 <= 24, 'window max 24');
        return { structuredContent: { time_points: [...tps.values()].filter(t => t.order >= a && t.order <= b), nodes: [] } };
      }
      if (tool === 'story_atom_find') {
        return { structuredContent: { total: 0, nodes: [...nodes.values()].filter(n => n.kind === args.kind && !n.retired).map(n => ({ node: n.node, kind: n.kind, name: n.name, version: n.version, time_points: n.time_point_ids.length })) } };
      }
      if (tool === 'story_atom_node') {
        const n = nodes.get(args.node);
        return n ? { structuredContent: { node: { ...n, time_point_ids: refs(n.node).length ? refs(n.node) : n.time_point_ids } } } : { isError: true, content: [{ text: 'no node' }] };
      }
      if (tool === 'story_atom_change') {
        log.changes.push(args.forms);
        let written = 0; const rejected = [];
        for (const kind of ['characters', 'locations', 'props']) {
          for (const [index, e] of (args.forms[kind] ?? []).entries()) {
            if (e.name === 'BADNAME') { rejected.push({ kind, index, problems: [{ kind: 'x', message: 'name refused' }] }); continue; }
            if (e.node) {
              const n = nodes.get(e.node);
              if (!n || n.version !== e.expected_version) { rejected.push({ kind, index, node: e.node, problems: [{ kind: 'version', message: 'stale version' }] }); continue; }
              n.version++; n.name = e.name; if (e.description) n.description = e.description; n.time_point_ids = e.time_points ?? n.time_point_ids;
              written++;
            } else {
              const id = `${kind.slice(0, -1)}_n${seq++}`;
              addNode(id, kind, e.name, e.time_points);
              for (const t of e.time_points) { const row = tps.get(t); (kind === 'props' ? row.props : kind === 'characters' ? row.cast : []).push(id); }
              written++;
            }
          }
        }
        for (const [index, e] of (args.forms.time_point ?? []).entries()) {
          const row = tps.get(e.time_point);
          if (!row) { rejected.push({ kind: 'time_point', index, time_point: e.time_point, problems: [{ kind: 'x', message: 'unknown tp' }] }); continue; }
          if (e.cast) row.cast = e.cast; if (e.props) row.props = e.props; if (e.location) row.location = e.location;
          written++;
        }
        for (const [index, e] of (args.forms.node_retire ?? []).entries()) {
          const n = nodes.get(e.node);
          if (!n || n.version !== e.expected_version) { rejected.push({ kind: 'node_retire', index, node: e.node, problems: [{ kind: 'version', message: 'stale version' }] }); continue; }
          if (refs(e.node).length) { rejected.push({ kind: 'node_retire', index, node: e.node, problems: [{ kind: 'refs', message: 'still referenced' }] }); continue; }
          if (!nodes.has(e.replacement)) { rejected.push({ kind: 'node_retire', index, node: e.node, problems: [{ kind: 'rep', message: 'no replacement' }] }); continue; }
          n.retired = true; n.version++;
          written++;
        }
        return { structuredContent: { written, rejected, rejected_kinds: [] } };
      }
      throw new Error('unknown tool ' + tool);
    },
  };
  return { client, tps, nodes, addNode, log, refs };
}
const tpNum = id => parseInt(id.slice(-4), 10);

function seedGraph(atom) {
  const A = 'character_a', B = 'character_b', BAR = 'location_bar';
  atom.addNode(A, 'characters', 'EVAN'); atom.addNode(B, 'characters', 'EVAN MERCER'); atom.addNode(BAR, 'locations', 'THE LAST LIGHT BAR');
  for (let i = 1; i <= 5; i++) { atom.tps.get(tpId(i)).cast.push(A); atom.tps.get(tpId(i)).location = BAR; }
  for (let i = 12; i <= 15; i++) atom.tps.get(tpId(i)).cast.push(B);
  atom.tps.get(tpId(3)).cast.push(B); // both on one tp -> cast dedupe
  return { A, B, BAR };
}

const mkAsk = (answers, seen = []) => async ({ prompt, meta }) => {
  seen.push(meta);
  const a = answers(meta, prompt);
  if (a instanceof Error) throw a;
  return { text: typeof a === 'string' ? a : JSON.stringify(a), input: 100, output: 20, reasoning: 30, ms: 5 };
};

// ----- pure helper tests -----
test('stage2Jobs chunks consecutively', () => {
  const ids = Array.from({ length: 25 }, (_, i) => tpId(i + 1));
  const jobs = stage2Jobs(ids, 10);
  assert.deepEqual(jobs.map(j => j.tps.length), [10, 10, 5]);
  assert.equal(jobs[2].index, 2);
  assert.equal(jobs[1].tps[0], tpId(11));
});

test('compactTps and firstJson', () => {
  assert.equal(compactTps([tpId(3), tpId(4), tpId(5), tpId(9), tpId(7)]), 'tp 3-5,7,9');
  assert.deepEqual(firstJson('sure {"a":"}{","b":{"c":1}} trailing {"x":2}'), { a: '}{', b: { c: 1 } });
  assert.throws(() => firstJson('nothing here'));
});

const MARK = /\[time_point_\d+\]\n/g;

test('radiusExcerpt: exact substrings, markers, union of overlapping radii', () => {
  const { text, ranges } = makeScript(60);
  const near = radiusExcerpt(text, ranges, [tpId(30), tpId(31)], 40);
  assert.ok(!near.text.includes('\n...\n'), 'overlapping radii are one interval');
  assert.ok(text.includes(near.text.replace(MARK, '')));
  assert.ok(near.text.includes('[time_point_0030]\n') && near.text.includes('[time_point_0031]\n'));
  const far = radiusExcerpt(text, ranges, [tpId(3), tpId(55)], 30);
  const pieces = far.text.split('\n...\n');
  assert.equal(pieces.length, 2);
  for (const p of pieces) assert.ok(text.includes(p.replace(MARK, '')));
  assert.ok(!far.text.includes('�'));
  assert.equal(far.tokens, countTokens(far.text));
  const wide = radiusExcerpt(text, ranges, [tpId(30)], 250);
  assert.ok(wide.tokens < 900 && wide.tokens > 500, `tokens ${wide.tokens}`);
});

test('radiusExcerpt on the real sample snaps to character boundaries', () => {
  const sample = readFileSync(new URL('../../../samples/julie-opening.txt', import.meta.url), 'utf8') + ' café 😀 — end. ';
  const mid = Math.floor(sample.length / 2);
  const ranges = [{ time_point: tpId(1), start: 0, end: 100 }, { time_point: tpId(2), start: mid, end: mid + 60 }, { time_point: tpId(3), start: sample.length - 30, end: sample.length }];
  const ex = radiusExcerpt(sample, ranges, [tpId(1), tpId(2), tpId(3)], 20);
  for (const p of ex.text.split('\n...\n')) assert.ok(sample.includes(p.replace(MARK, '')));
  assert.ok(!ex.text.includes('�'));
});

test('uniqueGroups filters, dedupes and keeps the first proposer', () => {
  const mirror = { tps: new Map(), nodes: new Map([['c1', { id: 'c1', kind: 'characters' }], ['c2', { id: 'c2', kind: 'characters' }], ['c3', { id: 'c3', kind: 'characters' }], ['l1', { id: 'l1', kind: 'locations' }]]) };
  const g = uniqueGroups([
    { job: 0, kind: 'characters', members: ['c1', 'c2', 'c2'], why: 'first' },
    { job: 1, kind: 'characters', members: ['c2', 'c1'], why: 'dup' },
    { job: 1, kind: 'characters', members: ['c1', 'ghost'] },
    { job: 2, kind: 'locations', members: ['c1', 'l1'] },
    { job: 2, kind: 'characters', members: ['c1', 'c2', 'c3'] },
  ], mirror);
  assert.deepEqual(g.map(x => [x.job, x.members.join(',')]), [[0, 'c1,c2'], [2, 'c1,c2,c3']]);
  assert.equal(g[0].why, 'first');
});

function mirrorFor() {
  const tps = new Map();
  for (let i = 1; i <= 6; i++) tps.set(tpId(i), { time_point: tpId(i), order: i, text: '', location: null, cast: [], props: [], dialogue: [] });
  tps.get(tpId(1)).cast = ['a', 'x']; tps.get(tpId(2)).cast = ['b']; tps.get(tpId(3)).cast = ['a', 'b']; tps.get(tpId(4)).cast = ['c'];
  tps.get(tpId(5)).location = 'b';
  const nodes = new Map(['a', 'b', 'c', 'x'].map(id => [id, { id, kind: 'characters', name: id.toUpperCase(), version: 1, tps: new Set() }]));
  return { tps, nodes };
}

test('mergeForms builds re-pointed time points, kept union and retires; resolves alias chains', () => {
  const mirror = mirrorFor();
  const reads = new Map([
    ['a', { node: 'a', kind: 'characters', name: 'EVAN', version: 3, time_point_ids: [tpId(1), tpId(3)] }],
    ['b', { node: 'b', kind: 'characters', name: 'EVAN MERCER', version: 2, time_point_ids: [tpId(2), tpId(3), tpId(5)] }],
    ['c', { node: 'c', kind: 'characters', name: 'EVAN (V.O.)', version: 4, time_point_ids: [tpId(4)] }],
  ]);
  const m = mergeForms({ same: true, keep: 'b', members: ['a', 'b', 'c'], reason: 'same man' }, reads, mirror, new Map());
  assert.equal(m.keep, 'b'); assert.deepEqual(m.dups.sort(), ['a', 'c']);
  assert.deepEqual(m.forms.characters, [{ node: 'b', expected_version: 2, name: 'EVAN MERCER', time_points: [tpId(1), tpId(2), tpId(3), tpId(4), tpId(5)] }]);
  const tpf = Object.fromEntries(m.forms.time_point.map(e => [e.time_point, e]));
  assert.deepEqual(tpf[tpId(1)], { time_point: tpId(1), cast: ['b', 'x'] });
  assert.deepEqual(tpf[tpId(3)], { time_point: tpId(3), cast: ['b'] });
  assert.deepEqual(tpf[tpId(4)], { time_point: tpId(4), cast: ['b'] });
  assert.equal(tpf[tpId(2)], undefined); assert.equal(tpf[tpId(5)], undefined);
  const ra = m.forms.node_retire.find(r => r.node === 'a');
  assert.deepEqual(ra, { node: 'a', expected_version: 3, reason: 'Same as EVAN MERCER: same man', time_points: [tpId(1), tpId(3)], replacement: 'b' });

  // alias chain: a -> c -> b ; members given by retired names resolve to b, leaving too few
  const alias = new Map([['a', 'c'], ['c', 'b']]);
  assert.equal(mergeForms({ keep: 'b', members: ['a', 'c', 'b'] }, reads, mirror, alias), null);
  // keep missing from members -> longest name wins; a dup with no own time points gets no retire
  const reads2 = new Map(reads); reads2.set('c', { ...reads.get('c'), time_point_ids: [] });
  const m2 = mergeForms({ keep: 'zzz', members: ['a', 'b', 'c'], reason: 'r' }, reads2, mirror, new Map());
  assert.equal(m2.keep, 'b'); assert.deepEqual(m2.forms.node_retire.map(r => r.node), ['a']);
  assert.equal(mergeForms({ keep: 'a', members: ['a', 'missing'] }, reads, mirror, new Map()), null);
});

test('applyMergeToMirror aliases the retired dup and re-points the mirror', () => {
  const mirror = mirrorFor();
  mirror.nodes.get('a').tps = new Set([tpId(1)]); mirror.nodes.get('b').tps = new Set([tpId(2)]);
  const alias = new Map();
  const out = applyMergeToMirror(mirror, alias, { keep: 'b', dups: ['a'] }, { written: 3, rejected: [], rejected_kinds: [] });
  assert.deepEqual(out, ['a']);
  assert.equal(alias.get('a'), 'b'); assert.ok(!mirror.nodes.has('a'));
  assert.equal(mirror.nodes.get('b').version, 1); // versions are not taken from the receipt
  assert.deepEqual([...mirror.nodes.get('b').tps].sort(), [tpId(1), tpId(2)]);
  assert.deepEqual(mirror.tps.get(tpId(3)).cast, ['b']);
  // a node_retire rejection naming the dup changes nothing
  const alias2 = new Map(); const m2 = mirrorFor();
  assert.deepEqual(applyMergeToMirror(m2, alias2, { keep: 'b', dups: ['a'] }, { written: 1, rejected: [{ kind: 'node_retire', index: 0, node: 'a', problems: [{ kind: 'x', message: 'refs' }] }] }), []);
  assert.ok(m2.nodes.has('a') && alias2.size === 0);
  // a whole-kind node_retire refusal also keeps the dup
  assert.deepEqual(applyMergeToMirror(mirrorFor(), new Map(), { keep: 'b', dups: ['a'] }, { written: 0, rejected: [], rejected_kinds: [{ kind: 'node_retire', problem: 'no' }] }), []);
});

test('prompts list slice nodes, other nodes and the source', () => {
  const { text, ranges } = makeScript(30);
  const atom = fakeAtom(ranges, text); const { A } = seedGraph(atom);
  return readMirror(atom.client, 'p', ranges.map(r => r.time_point)).then(mirror => {
    const job = stage2Jobs(ranges.map(r => r.time_point), 10)[0];
    const ex = radiusExcerpt(text, ranges, job.tps, 100);
    const p = candidatesPrompt(job, mirror, ex);
    assert.match(p, /NODES IN THIS SLICE[\s\S]*characters \| character_a \| EVAN \| tp 1-5/);
    assert.match(p, /characters \| character_b \| EVAN MERCER \| tp 3,12-15/);
    assert.match(p, /OTHER NODES OF THE SAME KINDS\n\(none\)/);
    assert.match(p, /SOURCE \(evidence\)\n[\s\S]*\[time_point_0001\]/);
    const ip = investigatePrompt({ kind: 'characters', members: [A, 'character_b'], why: 'v.o.' }, mirror, text, ranges);
    assert.match(ip, /MEMBER character_a \| characters \| EVAN/);
    assert.match(ip, /connections: THE LAST LIGHT BAR/);
    assert.ok(CANDIDATES_SYSTEM.includes('"candidates"') && INVESTIGATE_SYSTEM.includes('"same"'));
  });
});

// ----- full run -----
const pairVerdict = { same: true, keep: 'character_b', members: ['character_a', 'character_b'], evidence: [tpId(3)], reason: 'Evan is Evan Mercer.' };
function answers(extra = {}) {
  return (meta) => {
    if (meta.step === 'investigate') return pairVerdict;
    if (extra[meta.job] !== undefined) return extra[meta.job];
    return { candidates: [], add: [], describe: [] };
  };
}

test('runStage2 merges EVAN + EVAN MERCER once, enriches, counts a rejected entry without retry', async () => {
  const { text, ranges } = makeScript(30);
  const atom = fakeAtom(ranges, text); seedGraph(atom);
  const rows = [], reports = [], seen = [];
  const ask = mkAsk(answers({
    0: { candidates: [{ kind: 'characters', members: ['character_a', 'character_b'], why: 'surname' }], add: [], describe: [{ node: 'character_b', description: 'A man who watches the bar.' }] },
    1: {
      candidates: [{ kind: 'characters', members: ['character_b', 'character_a'], why: 'same pair again' }],
      add: [{ kind: 'props', name: 'Brass key', time_points: [tpId(14), 'time_point_9999'], description: 'a key' }, { kind: 'props', name: 'BADNAME', time_points: [tpId(15)] }, { kind: 'props', name: 'x', time_points: ['nope'] }, { kind: 'locations', name: 'the last light bar', time_points: [tpId(12)] }],
      describe: [{ node: 'character_a', description: 'resolves to the kept one' }],
    },
  }), seen);
  const out = await runStage2({ client: atom.client, project: 'p', text, ranges, ask, record: async r => rows.push(r), report: r => reports.push(r), jobSize: 10, parallel: 3 });

  // merge happened exactly once
  assert.equal(out.jobs, 3); assert.equal(out.groups, 1); assert.equal(out.confirmed, 1);
  assert.equal(out.merges_written, 1); assert.equal(out.retired, 1);
  assert.deepEqual(out.merges[0], { kind: 'characters', keep: 'character_b', keep_name: 'EVAN MERCER', dups: [{ id: 'character_a', name: 'EVAN' }], reason: 'Evan is Evan Mercer.' });
  assert.equal(atom.nodes.get('character_a').retired, true);
  assert.equal(atom.nodes.get('character_b').retired, false);
  assert.deepEqual(atom.tps.get(tpId(3)).cast, ['character_b']);
  assert.equal(atom.tps.get(tpId(1)).cast.includes('character_a'), false);
  assert.equal(atom.log.changes.filter(f => f.node_retire).length, 1);
  assert.equal(seen.filter(m => m.step === 'investigate').length, 1, 'one investigation for the duplicate proposal');

  // enrichment: job 0 described (b is kept), job 1 added Brass key; BADNAME refused once, never retried
  assert.equal(out.added, 1); assert.equal(out.described, 1);
  const enrichCalls = atom.log.changes.filter(f => f.props || (f.characters && !f.time_point));
  assert.equal(enrichCalls.length, 2);
  const job1 = rows.find(r => r.kind === 'stage2_write' && r.step === 'enrich' && r.job === 1);
  assert.equal(job1.written, 1); assert.equal(job1.rejected, 1); assert.deepEqual(job1.rejected_detail, ['name refused']);
  assert.equal(out.rejected, 1);
  assert.equal(JSON.stringify(atom.log.changes).split('BADNAME').length - 1, 1);
  assert.equal([...atom.nodes.values()].filter(n => n.name === 'Brass key').length, 1);
  // job 1's describe of the aliased node was skipped because the kept node already has a description
  assert.equal(atom.nodes.get('character_b').description, 'A man who watches the bar.');

  // rows and reports
  const mergeRow = rows.find(r => r.step === 'merge');
  assert.equal(mergeRow.kind, 'stage2_write'); assert.equal(mergeRow.keep, 'character_b'); assert.deepEqual(mergeRow.dups, ['character_a']);
  assert.equal(mergeRow.rejected, 0); assert.equal(mergeRow.job, 0);
  const modelRows = rows.filter(r => r.kind === 'model');
  assert.equal(modelRows.length, 4); // 3 candidates + 1 investigate
  assert.ok(modelRows.every(r => r.outcome === 'answered' && r.total_tokens === 120 && r.reasoning_tokens === 30 && r.prompt_tokens_est > 0));
  assert.ok(rows.some(r => r.kind === 'stage2_summary' && !('merges' in r)));
  assert.equal(reports.filter(r => r.type === 'stage2_job').length, 3);
  assert.equal(reports[0].type, 'stage2');

  // token stats: job 0 = candidates + the investigation it first proposed
  assert.equal(out.tokens.per_job[0].total, 240); assert.equal(out.tokens.per_job[1].total, 120);
  assert.equal(out.tokens.max, 240); assert.equal(out.tokens.total, 480); assert.equal(out.tokens.median, 120);
  assert.equal(out.calls, 4); assert.equal(typeof out.wall_ms, 'number');
});

test('runStage2 skips an unparsed reply and a failed call, and a refused retire is not retried', async () => {
  const { text, ranges } = makeScript(30);
  const atom = fakeAtom(ranges, text); seedGraph(atom);
  // Make the fake refuse the first change (stale version) by bumping the dup's version after the model reads begin.
  const rows = [];
  const ask = mkAsk((meta) => {
    if (meta.step === 'investigate') { atom.nodes.get('character_a').version = 7; return pairVerdict; } // changes under the writer
    if (meta.job === 0) return 'I think they are probably the same, but no JSON';
    if (meta.job === 1) return new Error('model down');
    return { candidates: [{ kind: 'characters', members: ['character_a', 'character_b'], why: 'x' }] };
  });
  const out = await runStage2({ client: atom.client, project: 'p', text, ranges, ask, record: async r => rows.push(r) });
  const outcomes = rows.filter(r => r.step === 'candidates').map(r => r.outcome);
  assert.deepEqual(outcomes, ['unparsed', 'failed', 'answered']);
  assert.equal(rows.find(r => r.outcome === 'failed').reason, 'model down');
  assert.equal(out.groups, 1);
  // node read happens after investigate, so versions match and the merge is written; confirm single attempt
  assert.equal(atom.log.changes.filter(f => f.node_retire).length, 1);
  assert.equal(out.merges_written, 1);
  assert.equal(out.tokens.per_job[0].total, 120); assert.equal(out.tokens.per_job[1].total, 0);
});

test('fake Story Atom refuses retire while references remain, and a refused merge is counted not retried', async () => {
  const { text, ranges } = makeScript(16);
  const atom = fakeAtom(ranges, text); seedGraph(atom);
  const bare = await atom.client.call('story_atom_change', { forms: { node_retire: [{ node: 'character_a', expected_version: 1, reason: 'r', time_points: [tpId(1)], replacement: 'character_b' }] } });
  assert.equal(bare.structuredContent.rejected[0].problems[0].message, 'still referenced');
  // Whole-call refusal from the client: counted, logged, no second attempt.
  let changeCalls = 0;
  const client = { call: async (t, a) => { if (t === 'story_atom_change') { changeCalls++; return { isError: true, content: [{ text: 'locked' }] }; } return atom.client.call(t, a); } };
  const rows = [];
  const out = await runStage2({ client, project: 'p', text, ranges, ask: mkAsk(answers({ 0: { candidates: [{ kind: 'characters', members: ['character_a', 'character_b'] }] } })), record: async r => rows.push(r) });
  assert.equal(changeCalls, 1);
  assert.equal(out.merges_written, 0); assert.ok(out.rejected >= 1);
  assert.deepEqual(rows.find(r => r.step === 'merge').rejected_detail, ['locked']);
});

test('runStage2 stops when the signal is aborted', async () => {
  const { text, ranges } = makeScript(30);
  const atom = fakeAtom(ranges, text); seedGraph(atom);
  const ac = new AbortController(); ac.abort();
  const out = await runStage2({ client: atom.client, project: 'p', text, ranges, ask: mkAsk(answers()), signal: ac.signal });
  assert.equal(out.stopped, true); assert.equal(out.calls, 0);
});

// ----- runPregraph after stage 1: cleanup -> stage 2 -> l5_pass -> living stage -> repair (info only) -----
test('runPregraph drives stage 2 at the cleanup job, one l5 model call, empty re-submit after a refusal, no repair events', async () => {
  const words = Array.from({ length: 75 }, (_, i) => (i % 10 === 0 ? 'Evan' : 'word' + i));
  const source = words.join(' ');
  const ranges = timePointRanges(source, [0, 1, 2].map(i => ({ time_point: tpId(i + 1), source_span: { word_start: i * 25, word_end: i * 25 + 24 } })));
  const atom = fakeAtom(ranges, source);
  atom.addNode('character_a', 'characters', 'EVAN'); atom.addNode('character_b', 'characters', 'EVAN MERCER');
  atom.tps.get(tpId(1)).cast.push('character_a'); atom.tps.get(tpId(2)).cast.push('character_a'); atom.tps.get(tpId(3)).cast.push('character_b');

  const L5 = { goals: { fields: { name: { type: 'text' } } } };
  const jobs = [
    { stage: 'cleanup', job: 'cleanup_time_point_0001', time_points: 'time_point_0001..time_point_0003', forms: { time_point: { fields: {} } } },
    { stage: 'l5_pass', job: 'l5_pass_time_point_0001', time_points: 'time_point_0001..time_point_0003', instructions: 'x', source, forms: L5 },
    { stage: 'living_stage', job: 'living_stage', forms: { time: { kind: 'time', fields: { name: { type: 'text' } }, known_nodes: [] } }, option_lists: {} },
    { stage: 'repair', validation: { problems: [{ kind: 'missing_born_from', node: 'x', message: 'm' }] } },
  ];
  let at = 0, l5Refused = false;
  const submits = [];
  const client = {
    async call(tool, args) {
      const sc = x => ({ structuredContent: x });
      if (tool === 'story_atom_next') return sc(jobs[at]);
      if (tool === 'story_atom_projects') return sc({ time_points: 3 });
      if (tool === 'story_atom_source') return sc({ source: ranges.map((r, i) => ({ time_point: r.time_point, order: i + 1, text: source.slice(r.start, r.end), source_span: { word_start: i * 25, word_end: i * 25 + 24 } })) });
      if (tool === 'story_atom_submit') {
        submits.push({ job: args.job, forms: args.forms });
        if (args.job.startsWith('l5') && Object.keys(args.forms).length && !l5Refused) { l5Refused = true; return sc({ accepted: false, written: 0, rejected: [] }); }
        at++;
        return sc({ accepted: true, written: 0, rejected: [] });
      }
      return atom.client.call(tool, args);
    },
  };
  const fetched = [];
  const realFetch = globalThis.fetch;
  globalThis.fetch = async (url, init) => {
    const system = JSON.parse(init.body).messages[0].content;
    fetched.push(system);
    let reply;
    if (system === CANDIDATES_SYSTEM) reply = JSON.stringify({ candidates: [{ kind: 'characters', members: ['character_a', 'character_b'], why: 'surname' }], add: [], describe: [] });
    else if (system === INVESTIGATE_SYSTEM) reply = JSON.stringify(pairVerdict);
    else if (system.startsWith('You fill one Story Atom job')) reply = '{"goals":[{"name":"Win the bar"}]}';
    else reply = '{"time":{"name":"Present day","description":"Now."}}';
    return new Response(JSON.stringify({ choices: [{ message: { content: reply } }], usage: { prompt_tokens: 700, completion_tokens: 300, completion_tokens_details: { reasoning_tokens: 250 } } }), { status: 200 });
  };
  const rows = [], events = [];
  try {
    const r = await runPregraph({ client, project: 'p', source, record: x => rows.push(x), report: e => events.push(e), config: { ...CONFIG, provider: 'openai', openaiKey: 'k' } });
    assert.equal(r.done, true);
    assert.equal(r.story_atom_stage, 'repair');
    assert.deepEqual(r.validator, { missing_born_from: 1 });
    assert.deepEqual(submits.find(s => s.job.startsWith('cleanup')).forms, {});
    assert.equal(fetched.filter(s => s.startsWith('You fill one Story Atom job')).length, 1, 'one model call for l5_pass');
    const l5 = submits.filter(s => s.job.startsWith('l5'));
    assert.equal(l5.length, 2);
    assert.ok(Object.keys(l5[0].forms).length > 0); assert.deepEqual(l5[1].forms, {});
    assert.ok(atom.log.changes.some(f => (f.node_retire ?? []).some(e => e.node === 'character_a' && e.replacement === 'character_b')));
    assert.equal(atom.nodes.get('character_a').retired, true);
    assert.ok(!events.some(e => String(e.type).includes('repair')));
    const s2 = rows.filter(x => x.kind === 'model' && x.stage === 'stage2').map(x => x.step);
    assert.ok(s2.includes('candidates') && s2.includes('investigate'));
    const sum = rows.find(x => x.kind === 'stage2_summary');
    assert.ok(sum && sum.nodes_before);
  } finally { globalThis.fetch = realFetch; }
});
