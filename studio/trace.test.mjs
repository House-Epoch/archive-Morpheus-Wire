// tools/trace.mjs: one id -> the whole cross-service story, failure first.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { collect, readAll, render } from '../tools/trace.mjs';

const T = 't_00112233445566aa', A = 'r_99887766554433bb';
const op = [
  { ts: '2026-10-24T18:40:00.000Z', svc: 'op', lvl: 'info', ev: 'chat.turn', trace: T, user: 'u1', project: 'project_julie', phase: 'start', chars: 40, files: [{ kind: 'pdf', type: 'application/pdf', size: 168960 }], attachment: null },
  { ts: '2026-10-24T18:40:02.000Z', svc: 'op', lvl: 'info', ev: 'model.call', trace: T, tools_called: ['build_graph'] },
  { ts: '2026-10-24T18:40:02.010Z', svc: 'op', lvl: 'error', ev: 'tool.error', trace: T, user: 'u1', project: 'project_julie', ref: 'E-7K3Q9P', tool: 'build_graph', error: 'no_attached_script', at: ['tool-helpers.mjs:22', 'pre-graph.mjs:40'], args: { attached: true } },
  { ts: '2026-10-24T18:40:05.000Z', svc: 'op', lvl: 'info', ev: 'chat.turn', trace: T, phase: 'end', turns: 2 },
  { ts: '2026-10-24T18:41:00.000Z', svc: 'op', lvl: 'info', ev: 'pregraph.requested', trace: T, run: 'pg_1' },
  { ts: '2026-10-24T18:41:10.000Z', svc: 'op', lvl: 'info', ev: 'pregraph.approved', trace: A, run: 'pg_1' },
  { ts: '2026-10-24T18:41:20.000Z', svc: 'op', lvl: 'info', ev: 'http', trace: 'r_unrelated0000000', path: '/studio-api/projects', status: 200 },
];
const sa = [{ ts: '2026-10-24T18:41:11.000Z', svc: 'sa', lvl: 'info', ev: 'tool.call', trace: A, tool: 'story_atom_next', ok: true }];

function dirs() {
  const a = mkdtempSync(path.join(tmpdir(), 'tr-op-')), b = mkdtempSync(path.join(tmpdir(), 'tr-sa-'));
  writeFileSync(path.join(a, 'events.jsonl'), op.map(r => JSON.stringify(r)).join('\n') + '\n{partial');
  writeFileSync(path.join(b, 'events.2026-10-24T00-00-00-000Z.jsonl'), sa.map(r => JSON.stringify(r)).join('\n') + '\n');
  return [a, b];
}

test('a ref finds its record, its trace, the linked run and the other service, in time order', () => {
  const ds = dirs();
  const story = collect(readAll(ds), 'E-7K3Q9P');
  assert.deepEqual(story.records.map(r => r.ev), ['chat.turn', 'model.call', 'tool.error', 'chat.turn', 'pregraph.requested', 'pregraph.approved', 'tool.call']);
  assert.ok(!story.records.some(r => r.trace === 'r_unrelated0000000'));
  const text = render(story, 'E-7K3Q9P', ds);
  assert.match(text, /WHAT FAILED/);
  assert.match(text, /tool build_graph/);
  assert.match(text, /error: no_attached_script/);
  assert.match(text, /thrown at: tool-helpers\.mjs:22/);
  assert.match(text, /why: build_graph \/ add_source were called with attached:true/);
  assert.match(text, /files \[\{"kind":"pdf"/);
  assert.match(text, /pasted script none/);
  assert.match(text, /model asked for: build_graph/);
  assert.match(text, /TIMELINE/);
});

test('a trace id or a run id works too; an unknown id says so', () => {
  const recs = readAll(dirs());
  assert.equal(collect(recs, A).records.length, 7); // the Approve trace pulls in its run, and the run pulls in the turn
  assert.equal(collect(recs, 'pg_1').records.length, 7);
  assert.match(render(collect(recs, 'E-AAAAAA'), 'E-AAAAAA', []), /No record found/);
});
