// Proof recorder: with SA_RECORD_SUBMITS set, one accepted story_atom_submit appends exactly one JSON line.
import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, readFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { callTool } from '../../service/sa/tools.mjs';
import { projectWithTimePoints } from '../helpers/project.mjs';

test('SA_RECORD_SUBMITS: an accepted submit appends exactly one JSON line with at, project_id, job, ms, accepted, forms', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'sa-record-'));
  const file = join(dir, 'submits.jsonl');
  const prev = process.env.SA_RECORD_SUBMITS;
  process.env.SA_RECORD_SUBMITS = file;
  try {
    const x = await projectWithTimePoints(3);
    const ctx = { store: x.store, morpheus: null, pressSecret: null };
    const next = await callTool(ctx, x.user.id, 'story_atom_next', { project_id: x.project_id });
    const forms = { characters: [{ name: 'Lin', time_points: ['time_point_0001'] }] };
    const r = await callTool(ctx, x.user.id, 'story_atom_submit', { project_id: x.project_id, job: next.job, forms });
    assert.equal(r.accepted, true);

    const lines = readFileSync(file, 'utf8').split('\n').filter(l => l.length > 0);
    assert.equal(lines.length, 1);
    const rec = JSON.parse(lines[0]);
    assert.deepEqual(Object.keys(rec).sort(), ['accepted', 'at', 'forms', 'job', 'ms', 'project_id']);
    assert.equal(typeof rec.at, 'string');
    assert.ok(!Number.isNaN(Date.parse(rec.at)));
    assert.equal(rec.project_id, x.project_id);
    assert.equal(rec.job, next.job);
    assert.equal(typeof rec.ms, 'number');
    assert.equal(rec.accepted, true);
    assert.deepEqual(rec.forms, forms);
  } finally {
    if (prev === undefined) delete process.env.SA_RECORD_SUBMITS;
    else process.env.SA_RECORD_SUBMITS = prev;
    rmSync(dir, { recursive: true, force: true });
  }
});
