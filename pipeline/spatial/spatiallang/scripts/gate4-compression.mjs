#!/usr/bin/env node
import { readFile } from 'node:fs/promises';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { loadRegistry } from '../src/registry.mjs';
import { loadGate4Fixture, runGate4CompressionBenchmark } from '../src/bench/gate4-compression.mjs';
import {
  createProxyTokenizerAdapter,
  createXaiUsageEvidenceAdapter,
} from '../src/bench/gate4-tokenizers.mjs';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const args = process.argv.slice(2);
let fixturePath = resolve(ROOT, 'bench/fixtures/gate4-settlement-40.fixture.json');
let proxyId = 'bpe-proxy-v1';
let evidencePath = null;
let requireCertified = false;
let pretty = false;

for (let index = 0; index < args.length; index += 1) {
  const arg = args[index];
  if (arg === '--fixture' || arg === '--proxy' || arg === '--evidence') {
    const value = args[index + 1];
    if (!value) throw new Error(arg + ' requires a value');
    if (arg === '--fixture') fixturePath = resolve(ROOT, value);
    if (arg === '--proxy') proxyId = value;
    if (arg === '--evidence') evidencePath = resolve(ROOT, value);
    index += 1;
  } else if (arg === '--require-certified') {
    requireCertified = true;
  } else if (arg === '--pretty') {
    pretty = true;
  } else if (arg === '--help') {
    process.stdout.write(
      [
        'Usage: node scripts/gate4-compression.mjs [options]',
        '  --fixture <path>       Semantic 40-object fixture',
        '  --proxy <id>           Offline proxy (default: bpe-proxy-v1)',
        '  --evidence <path>      Previously captured xAI exact-text usage evidence',
        '  --require-certified    Exit 2 when the result is not certified',
        '  --pretty               Pretty-print JSON',
        '',
        'This command never calls a vendor API. Proxy output is always non-certifying.',
      ].join('\n') + '\n',
    );
    process.exit(0);
  } else {
    throw new Error('Unknown argument: ' + arg);
  }
}

const fixture = await loadGate4Fixture(fixturePath);
const registry = await loadRegistry();
const tokenizerAdapter = evidencePath
  ? createXaiUsageEvidenceAdapter(JSON.parse(await readFile(evidencePath, 'utf8')))
  : createProxyTokenizerAdapter(proxyId);
const report = await runGate4CompressionBenchmark({ fixture, registry, tokenizerAdapter });
process.stdout.write(JSON.stringify(report, null, pretty ? 2 : 0) + '\n');

if (requireCertified && report.certificate.status !== 'certified') {
  process.stderr.write('Gate 4 is not certified: ' + report.certificate.blockers.join(', ') + '\n');
  process.exitCode = 2;
}

