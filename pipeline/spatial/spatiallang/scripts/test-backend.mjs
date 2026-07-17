import { readdir } from 'node:fs/promises';
import { join } from 'node:path';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const excluded = new Set([
  // These tests require generated target-tokenizer certificates that are
  // intentionally not vendored as runtime source artifacts.
  'v38-conformance-layer.test.mjs',
  'v38-tokenizer-migration.test.mjs',
]);

const testRoot = fileURLToPath(new URL('../test/', import.meta.url));
const files = (await readdir(testRoot))
  .filter((name) => name.endsWith('.test.mjs') && !excluded.has(name))
  .sort()
  .map((name) => join(testRoot, name));

const result = spawnSync(process.execPath, ['--test', ...files], {
  stdio: 'inherit',
  shell: false,
});

process.exit(result.status ?? 1);
