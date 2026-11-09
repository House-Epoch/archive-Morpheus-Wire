import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import test from 'node:test';
import { checkUpdateStatus, applyUpdate } from '../../scripts/studio-update.mjs';

const APP_ROOT = path.resolve(fileURLToPath(new URL('../..', import.meta.url)));
const REPO_ROOT = path.resolve(APP_ROOT, '../..');

test('checkUpdateStatus reports git checkout status without network fetch when fetchRemote=false', () => {
  const status = checkUpdateStatus({ repoRoot: REPO_ROOT, appRoot: APP_ROOT, fetchRemote: false });
  assert.equal(status.ok, true);
  assert.equal(status.mode, 'git');
  assert.ok(status.currentCommit && /^[0-9a-f]{40}$/.test(status.currentCommit));
  assert.equal(typeof status.commitsBehind, 'number');
  assert.equal(typeof status.upToDate, 'boolean');
});

test('checkUpdateStatus and applyUpdate handle packaged install without .git gracefully', () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'studio-pkg-'));
  try {
    fs.writeFileSync(path.join(tmp, 'package.json'), JSON.stringify({ version: '0.5.0' }), 'utf8');
    const status = checkUpdateStatus({ repoRoot: tmp, appRoot: tmp, upstreamRoot: null, fetchRemote: false });
    assert.equal(status.ok, true);
    assert.equal(status.mode, 'packaged');
    assert.equal(status.version, '0.5.0');
    assert.equal(status.upToDate, true);

    const applied = applyUpdate({ repoRoot: tmp, appRoot: tmp, upstreamRoot: null });
    assert.equal(applied.ok, false);
    assert.equal(applied.error, 'packaged_install_use_installer');
  } finally {
    fs.rmSync(tmp, { recursive: true, force: true });
  }
});

test('package.json bundles operator and vendor/story-atom in build.files and build.asarUnpack', () => {
  const pkg = JSON.parse(fs.readFileSync(path.join(APP_ROOT, 'package.json'), 'utf8'));
  assert.equal(pkg.scripts['update'], 'node scripts/studio-update.mjs apply');
  assert.equal(pkg.scripts['update:check'], 'node scripts/studio-update.mjs status');
  assert.ok(pkg.build.files.includes('operator/**/*'));
  assert.ok(pkg.build.files.includes('vendor/story-atom/**/*'));
  assert.ok(pkg.build.asarUnpack.includes('operator/**/*'));
  assert.ok(pkg.build.files.includes('vendor/story-atom/**/*'));
  assert.ok(pkg.build.files.includes('vendor/spatiallang/**/*'));
  assert.ok(pkg.build.asarUnpack.includes('operator/**/*'));
  assert.ok(pkg.build.asarUnpack.includes('vendor/story-atom/**/*'));
  assert.ok(pkg.build.asarUnpack.includes('vendor/spatiallang/**/*'));
  assert.equal(pkg.build.nsis.deleteAppDataOnUninstall, false);
});
