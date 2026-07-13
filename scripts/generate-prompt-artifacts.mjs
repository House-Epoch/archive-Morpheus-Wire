import { readFile } from 'node:fs/promises';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { loadRegistry } from '../src/registry.mjs';
import { generatePromptArtifacts, writePromptArtifacts } from '../src/prompt/generator.mjs';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const args = process.argv.slice(2);
let output = resolve(ROOT, 'generated/prompts');
let check = false;

for (let index = 0; index < args.length; index += 1) {
  const arg = args[index];
  if (arg === '--check') {
    check = true;
  } else if (arg === '--out') {
    const value = args[index + 1];
    if (!value) throw new Error('--out requires a directory');
    output = resolve(ROOT, value);
    index += 1;
  } else {
    throw new Error('Unknown argument: ' + arg);
  }
}

const registry = await loadRegistry();
const artifacts = generatePromptArtifacts(registry);

if (check) {
  const expected = {
    'spatiallang-build.prompt.txt': artifacts.profiles.BUILD.text + '\n',
    'spatiallang-acts.prompt.txt': artifacts.profiles.ACTS.text + '\n',
    'spatiallang-prompts.manifest.json': JSON.stringify(artifacts.manifest, null, 2) + '\n',
  };
  const stale = [];
  for (const [filename, content] of Object.entries(expected)) {
    try {
      if ((await readFile(resolve(output, filename), 'utf8')) !== content) stale.push(filename);
    } catch {
      stale.push(filename);
    }
  }
  if (stale.length) {
    process.stderr.write('Prompt artifacts are missing or stale: ' + stale.join(', ') + '\n');
    process.exitCode = 1;
  } else {
    process.stdout.write(
      JSON.stringify({ ok: true, mode: 'check', output, registryStamp: artifacts.registryStamp }) + '\n',
    );
  }
} else {
  const result = await writePromptArtifacts(registry, output);
  process.stdout.write(
    JSON.stringify({
      ok: true,
      mode: 'write',
      output: result.output,
      files: result.written,
      registryStamp: result.registryStamp,
      profiles: Object.fromEntries(
        Object.values(result.profiles).map((profile) => [profile.id, profile.stamp]),
      ),
    }) + '\n',
  );
}

