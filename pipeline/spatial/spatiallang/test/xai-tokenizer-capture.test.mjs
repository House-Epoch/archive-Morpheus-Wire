import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, readFile, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { loadRegistry } from '../src/registry.mjs';
import { loadGate4Fixture } from '../src/bench/gate4-compression.mjs';
import {
  captureGate4WithXai,
  GATE4_XAI_ARTIFACT_FILES,
  writeGate4XaiArtifacts,
} from '../src/bench/gate4-xai-capture.mjs';
import {
  createLiveXaiTokenizerAdapter,
  GATE4_XAI_MODEL,
  tokenizeText,
  XAI_TOKENIZE_TEXT_URL,
} from '../src/bench/gate4-tokenizers.mjs';
import {
  MAX_XAI_TOKENIZER_CONCURRENCY,
  measureXaiMnemonicInventory,
  writeXaiMnemonicInventory,
} from '../src/bench/xai-mnemonic-inventory.mjs';

const registry = await loadRegistry();
const fixture = await loadGate4Fixture(
  new URL('../bench/fixtures/gate4-settlement-40.fixture.json', import.meta.url),
);
const API_KEY = 'test-secret-key-never-persist';

function headers(requestId = null) {
  return { get: (name) => (name.toLowerCase() === 'x-request-id' ? requestId : null) };
}

function tokenPayload(text, count) {
  return {
    token_ids: Array.from({ length: count }, (_, index) => ({
      token_id: 1000 + index,
      string_token: text.slice(index, index + 1),
      token_bytes: [text.charCodeAt(index % text.length)],
    })),
  };
}

test('tokenizeText uses the official endpoint shape and returns no key material', async () => {
  const calls = [];
  const fetchImpl = async (url, options) => {
    calls.push({ url, options });
    return {
      ok: true,
      status: 200,
      headers: headers('req-tokenize-1'),
      async json() {
        return tokenPayload('hello', 2);
      },
    };
  };
  const result = await tokenizeText({ text: 'hello', apiKey: API_KEY, fetchImpl });
  assert.equal(calls.length, 1);
  assert.equal(calls[0].url, XAI_TOKENIZE_TEXT_URL);
  assert.equal(calls[0].options.method, 'POST');
  assert.deepEqual(JSON.parse(calls[0].options.body), { text: 'hello', model: GATE4_XAI_MODEL });
  assert.equal(calls[0].options.headers.Authorization, 'Bearer ' + API_KEY);
  assert.equal(result.model, GATE4_XAI_MODEL);
  assert.equal(result.tokenCount, 2);
  assert.equal(result.requestId, 'req-tokenize-1');
  assert.equal(JSON.stringify(result).includes(API_KEY), false);
});

test('vendor failure bodies are redacted and live certification is pinned to grok-4.3', async () => {
  const fetchImpl = async () => ({
    ok: false,
    status: 403,
    headers: headers(),
    async json() {
      return { error: { message: 'vendor echoed ' + API_KEY + ' and request text' } };
    },
  });
  await assert.rejects(
    () => tokenizeText({ text: 'safe text', apiKey: API_KEY, fetchImpl }),
    (error) => {
      assert.equal(error.code, 'XAI_TOKENIZER_403');
      assert.equal(error.message.includes(API_KEY), false);
      assert.equal(error.message.includes('vendor echoed'), false);
      return true;
    },
  );
  assert.throws(
    () => createLiveXaiTokenizerAdapter({ apiKey: API_KEY, model: 'grok-4.5', fetchImpl }),
    /pinned to grok-4\.3/u,
  );
});

test('Gate 4 live capture writes exact-text evidence, report, and certificate without the key', async () => {
  let calls = 0;
  const fetchImpl = async (_url, options) => {
    calls += 1;
    const { text, model } = JSON.parse(options.body);
    assert.equal(model, GATE4_XAI_MODEL);
    const count = Math.max(1, Math.ceil(text.length / 80));
    return {
      ok: true,
      status: 200,
      headers: headers('req-gate4-' + calls),
      async json() {
        return tokenPayload(text, count);
      },
    };
  };
  const capture = await captureGate4WithXai({ fixture, registry, apiKey: API_KEY, fetchImpl });
  assert.equal(calls, 2);
  assert.equal(capture.evidence.model, GATE4_XAI_MODEL);
  assert.equal(capture.evidence.measurements.length, 2);
  assert.ok(capture.evidence.measurements.every((item) => item.textSha256.startsWith('sha256:')));
  assert.equal(capture.certificate.status, 'certified');
  assert.equal(capture.certificate.headlineClaimAllowed, true);
  assert.equal(JSON.stringify(capture).includes(API_KEY), false);

  const output = await mkdtemp(join(tmpdir(), 'spatiallang-gate4-xai-'));
  try {
    const written = await writeGate4XaiArtifacts(capture, output, API_KEY);
    assert.deepEqual(new Set(written.files), new Set(Object.values(GATE4_XAI_ARTIFACT_FILES)));
    for (const filename of written.files) {
      const text = await readFile(join(output, filename), 'utf8');
      assert.equal(text.includes(API_KEY), false);
      JSON.parse(text);
    }
  } finally {
    await rm(output, { recursive: true, force: true });
  }
});

test('real mnemonic inventory deduplicates texts and enforces bounded concurrency', async () => {
  let active = 0;
  let maximumActive = 0;
  let calls = 0;
  const fetchImpl = async (_url, options) => {
    calls += 1;
    active += 1;
    maximumActive = Math.max(maximumActive, active);
    const { text, model } = JSON.parse(options.body);
    assert.equal(model, GATE4_XAI_MODEL);
    await new Promise((resolve) => setTimeout(resolve, 1));
    active -= 1;
    const count = text.length <= 3 ? 1 : 2;
    return {
      ok: true,
      status: 200,
      headers: headers('req-mnemonic-' + calls),
      async json() {
        return tokenPayload(text, count);
      },
    };
  };
  const report = await measureXaiMnemonicInventory({
    registry,
    apiKey: API_KEY,
    concurrency: 999,
    fetchImpl,
  });
  assert.equal(report.model, GATE4_XAI_MODEL);
  assert.equal(report.concurrency, MAX_XAI_TOKENIZER_CONCURRENCY);
  assert.ok(maximumActive <= MAX_XAI_TOKENIZER_CONCURRENCY);
  assert.ok(maximumActive > 1);
  assert.equal(calls, report.uniqueTextsMeasured);
  assert.equal(report.rows.length, report.totalMnemonics);
  assert.equal(report.singleTokenCount + report.multiTokenCount, report.totalMnemonics);
  assert.equal(JSON.stringify(report).includes(API_KEY), false);

  const output = join(await mkdtemp(join(tmpdir(), 'spatiallang-mnemonics-xai-')), 'inventory.json');
  try {
    await writeXaiMnemonicInventory(report, output, API_KEY);
    const text = await readFile(output, 'utf8');
    assert.equal(text.includes(API_KEY), false);
    assert.equal(JSON.parse(text).stamp, report.stamp);
  } finally {
    await rm(join(output, '..'), { recursive: true, force: true });
  }
});

