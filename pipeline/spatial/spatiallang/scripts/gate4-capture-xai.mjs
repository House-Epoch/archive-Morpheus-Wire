#!/usr/bin/env node
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { loadRegistry } from '../src/registry.mjs';
import { loadGate4Fixture } from '../src/bench/gate4-compression.mjs';
import { captureGate4WithXai, writeGate4XaiArtifacts } from '../src/bench/gate4-xai-capture.mjs';
import { GATE4_XAI_MODEL } from '../src/bench/gate4-tokenizers.mjs';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const args = process.argv.slice(2);
let fixturePath = resolve(ROOT, 'bench/fixtures/gate4-settlement-40.fixture.json');
let outputDirectory = resolve(ROOT, 'generated/bench/gate4-xai');
let tokenizerRevision = 'xai-tokenize-text-v1';

for (let index = 0; index < args.length; index += 1) {
  const arg = args[index];
  if (arg === '--fixture' || arg === '--out' || arg === '--tokenizer-revision') {
    const value = args[index + 1];
    if (!value) throw new Error(arg + ' requires a value');
    if (arg === '--fixture') fixturePath = resolve(ROOT, value);
    if (arg === '--out') outputDirectory = resolve(ROOT, value);
    if (arg === '--tokenizer-revision') tokenizerRevision = value;
    index += 1;
  } else if (arg === '--help') {
    process.stdout.write(
      [
        'Usage: node scripts/gate4-capture-xai.mjs [options]',
        '  --fixture <path>              Gate 4 semantic fixture',
        '  --out <directory>             Secret-free artifact directory',
        '  --tokenizer-revision <value>  Audited tokenizer revision label',
        '',
        'Reads XAI_API_KEY from process memory. The key is never printed or persisted.',
        'Performs two POST /v1/tokenize-text requests using model ' + GATE4_XAI_MODEL + '.',
      ].join('\n') + '\n',
    );
    process.exit(0);
  } else {
    throw new Error('Unknown argument: ' + arg);
  }
}

const apiKey = process.env.XAI_API_KEY;
if (!apiKey) {
  const error = new Error('XAI_API_KEY is not configured');
  error.code = 'XAI_TOKENIZER_NOT_CONFIGURED';
  throw error;
}
const registry = await loadRegistry();
const fixture = await loadGate4Fixture(fixturePath);
const capture = await captureGate4WithXai({
  fixture,
  registry,
  apiKey,
  model: GATE4_XAI_MODEL,
  tokenizerRevision,
});
const written = await writeGate4XaiArtifacts(capture, outputDirectory, apiKey);
process.stdout.write(
  JSON.stringify({
    ok: true,
    model: GATE4_XAI_MODEL,
    output: written.output,
    files: written.files,
    evidenceId: capture.evidence.evidenceId,
    certificateStamp: capture.certificate.stamp,
    compressionRatio: capture.certificate.measurements.compressionRatio,
  }) + '\n',
);

