import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { loadRegistry } from '../src/registry.mjs';
import { validateStagingDirectory } from '../src/registry/staging-validator.mjs';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const args = process.argv.slice(2);
let stagingDirectory = resolve(ROOT, 'registry/staging');

for (let index = 0; index < args.length; index += 1) {
  if (args[index] !== '--dir' || !args[index + 1]) throw new Error('Usage: validate-registry-staging [--dir path]');
  stagingDirectory = resolve(ROOT, args[index + 1]);
  index += 1;
}

const registry = await loadRegistry();
const report = await validateStagingDirectory({ registry, stagingDirectory });
if (!report.ok) {
  for (const line of report.repairLines) process.stderr.write(line + '\n');
  process.exitCode = 1;
} else {
  process.stdout.write(
    JSON.stringify({ ok: true, stagingDirectory, candidates: report.files, valid: report.valid }) + '\n',
  );
}

