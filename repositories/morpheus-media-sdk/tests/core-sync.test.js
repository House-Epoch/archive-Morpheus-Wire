import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFile } from 'node:fs/promises';

// In morpheuswire-cloud-sdk the core is a synced copy; any local edit there must go to morpheus-cloud-mcp first.
test('shared core matches its sync record', async t => {
  const record = await readFile('src/core/SYNC.json', 'utf8').then(JSON.parse, () => null);
  if (!record) return t.skip('canonical copy (morpheus-cloud-mcp)');
  for (const [file, sha] of Object.entries(record.files)) {
    const text = (await readFile(file, 'utf8')).replace(/\r\n/g, '\n');
    assert.equal(createHash('sha256').update(text).digest('hex'), sha, file + ' differs from ' + record.from + '@' + record.commit.slice(0, 8));
  }
});
