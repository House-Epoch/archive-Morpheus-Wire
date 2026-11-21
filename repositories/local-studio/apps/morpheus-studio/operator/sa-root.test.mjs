import test from 'node:test';
import assert from 'node:assert/strict';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { saRootCandidates, resolveSaRoot } from './sa-root.mjs';

const repo = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const vendor = path.resolve(repo, 'vendor/story-atom');
const sibling = path.resolve(repo, '../storyatom/storyatom-cloud-mcp-commit');

test('the vendored Story Atom is the first candidate, the sibling checkouts follow', () => {
  const candidates = saRootCandidates(repo);
  assert.equal(candidates[0], vendor);
  assert.equal(candidates[1], sibling);
});

test('resolveSaRoot takes the vendored copy when it exists, a sibling checkout only when it does not', () => {
  assert.equal(resolveSaRoot(repo, p => p === vendor), vendor);
  assert.equal(resolveSaRoot(repo, p => p === sibling), sibling);
  assert.equal(resolveSaRoot(repo, () => false), vendor, 'none present: the first candidate, so the error names it');
});

test('on this checkout the default root is the vendored copy', () => {
  assert.equal(resolveSaRoot(), vendor);
});
