#!/usr/bin/env node

import path from 'node:path';
import { fileURLToPath } from 'node:url';

import { loadRegistry } from '../src/registry.mjs';
import {
  captureV38BudgetCertificates,
  writeV38BudgetCertificates
} from '../src/bench/v38-budget-xai-capture.mjs';
import { GATE4_XAI_MODEL } from '../src/bench/gate4-tokenizers.mjs';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const args = process.argv.slice(2);
let outputDirectory = path.join(ROOT, 'evidence', 'v38');
let tokenizerRevision = 'xai-tokenize-text-v1';

for (let index = 0; index < args.length; index += 1) {
  const argument = args[index];
  if (argument === '--out' || argument === '--tokenizer-revision') {
    const value = args[++index];
    if (!value) throw new Error(`${argument} requires a value`);
    if (argument === '--out') outputDirectory = path.resolve(ROOT, value);
    else tokenizerRevision = value;
  } else if (argument === '--help' || argument === '-h') {
    process.stdout.write([
      'Usage: node scripts/v38-capture-xai-budgets.mjs [options]',
      '  --out <directory>             Certificate output directory (default: evidence/v38)',
      '  --tokenizer-revision <value>  Audited tokenizer revision label',
      '',
      `Reads XAI_API_KEY from process memory and performs two official /v1/tokenize-text requests pinned to ${GATE4_XAI_MODEL}.`,
      'The key is never printed or persisted.'
    ].join('\n') + '\n');
    process.exit(0);
  } else {
    throw new Error(`Unknown argument: ${argument}`);
  }
}

const apiKey = process.env.XAI_API_KEY;
if (!apiKey) {
  const error = new Error('XAI_API_KEY is not configured');
  error.code = 'XAI_TOKENIZER_NOT_CONFIGURED';
  throw error;
}

const registry = await loadRegistry();
const capture = await captureV38BudgetCertificates({
  registry,
  apiKey,
  model: GATE4_XAI_MODEL,
  tokenizerRevision
});
const written = await writeV38BudgetCertificates(capture, outputDirectory, apiKey);
process.stdout.write(`${JSON.stringify({
  ok: Object.values(capture.certificates).every(({ status }) => status === 'certified'),
  model: capture.model,
  output: written.output,
  files: written.files,
  gates: Object.fromEntries(Object.entries(capture.certificates).map(([contextId, certificate]) => [contextId, {
    gate: certificate.gate,
    status: certificate.status,
    tokens: certificate.budget.spatialLangTokens,
    maxTokensExclusive: certificate.budget.maxTokensExclusive,
    stamp: certificate.stamp
  }]))
})}\n`);

if (!Object.values(capture.certificates).every(({ status }) => status === 'certified')) process.exitCode = 2;
