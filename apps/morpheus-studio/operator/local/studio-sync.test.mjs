import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import test from 'node:test';
import {
  STUDIO_PATH_MAP,
  parseSourceCommit,
  computeSyncStatus,
  exportUpstreamPatch,
} from '../../scripts/studio-sync.mjs';

const APP_ROOT = path.resolve(fileURLToPath(new URL('../..', import.meta.url)));
const UPSTREAM_ROOT = path.resolve(APP_ROOT, '../../../_source/morpheuswire-homepage');

test('parseSourceCommit extracts full or short commit SHA from SOURCE.txt', () => {
  const txt = fs.readFileSync(path.join(APP_ROOT, 'operator', 'SOURCE.txt'), 'utf8');
  const sha = parseSourceCommit(txt);
  assert.ok(sha && /^[0-9a-f]{40}$/.test(sha), `expected 40-char sha, got ${sha}`);
  assert.equal(parseSourceCommit('nothing here'), null);
});

test('STUDIO_PATH_MAP covers studio operator and cloud-studio UI roots while excluding local layer', () => {
  const studioEntry = STUDIO_PATH_MAP.find(m => m.upstream === 'studio');
  assert.ok(studioEntry);
  assert.equal(studioEntry.local, 'operator');
  assert.ok(studioEntry.excludeLocal.has('local'));
  assert.ok(studioEntry.excludeLocal.has('SOURCE.txt'));
});

test('computeSyncStatus and exportUpstreamPatch support two-way sync when upstream clone exists', { skip: !fs.existsSync(UPSTREAM_ROOT) }, () => {
  const status = computeSyncStatus({ upstreamRoot: UPSTREAM_ROOT, appRoot: APP_ROOT });
  assert.equal(status.baseCommit, status.upstreamHead);
  assert.equal(status.upToDateWithUpstream, true);
  assert.ok(status.totalMappedFiles > 200);
  assert.ok(status.identicalCount > 200);
  assert.ok(status.localAdaptedCount > 0);
  assert.ok(status.localAdaptedFiles.some(f => f.localRel === 'operator/server.mjs'));

  const patch = exportUpstreamPatch({ upstreamRoot: UPSTREAM_ROOT, appRoot: APP_ROOT });
  assert.ok(patch.includes('diff --git a/studio/server.mjs b/studio/server.mjs'));
  assert.ok(patch.includes('--- a/studio/server.mjs'));
  assert.ok(patch.includes('+++ b/studio/server.mjs'));
});
