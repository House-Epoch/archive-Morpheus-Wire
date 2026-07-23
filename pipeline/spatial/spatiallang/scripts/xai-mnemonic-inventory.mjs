#!/usr/bin/env node
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { loadRegistry } from '../src/registry.mjs';
import {
  measureXaiMnemonicInventory,
  writeXaiMnemonicInventory,
} from '../src/bench/xai-mnemonic-inventory.mjs';
import { GATE4_XAI_MODEL } from '../src/bench/gate4-tokenizers.mjs';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const args = process.argv.slice(2);
let outputFile = resolve(ROOT, 'generated/bench/xai-mnemonic-inventory.json');
let concurrency = 4;
let tokenizerRevision = 'xai-tokenize-text-v1';

for (let index = 0; index < args.length; index += 1) {
  const arg = args[index];
  if (arg === '--out' || arg === '--concurrency' || arg === '--tokenizer-revision') {
    const value = args[index + 1];
    if (!value) throw new Error(arg + ' requires a value');
    if (arg === '--out') outputFile = resolve(ROOT, value);
    if (arg === '--concurrency') concurrency = Number(value);
    if (arg === '--tokenizer-revision') tokenizerRevision = value;
    index += 1;
  } else if (arg === '--help') {
    process.stdout.write(
      [
        'Usage: node scripts/xai-mnemonic-inventory.mjs [options]',
        '  --out <file>                   Secret-free inventory artifact',
        '  --concurrency <1-8>            Bounded request concurrency (default: 4)',
        '  --tokenizer-revision <value>   Audited tokenizer revision label',
        '',
        'Reads XAI_API_KEY from process memory and targets ' + GATE4_XAI_MODEL + '.',
        'The key is never printed or persisted.',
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
const report = await measureXaiMnemonicInventory({
  registry,
  apiKey,
  model: GATE4_XAI_MODEL,
  tokenizerRevision,
  concurrency,
});
const output = await writeXaiMnemonicInventory(report, outputFile, apiKey);
process.stdout.write(
  JSON.stringify({
    ok: true,
    provider: report.provider,
    model: report.model,
    output,
    totalMnemonics: report.totalMnemonics,
    uniqueTextsMeasured: report.uniqueTextsMeasured,
    singleTokenCount: report.singleTokenCount,
    multiTokenCount: report.multiTokenCount,
    stamp: report.stamp,
  }) + '\n',
);

