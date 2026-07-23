import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { mkdtemp, readFile, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

import { loadRegistry } from '../src/registry.mjs';
import {
  buildV38BudgetBindings,
  captureV38BudgetCertificates,
  V38_BUDGET_CERTIFICATE_FILES,
  writeV38BudgetCertificates
} from '../src/bench/v38-budget-xai-capture.mjs';
import { GATE4_XAI_MODEL, XAI_TOKENIZE_TEXT_URL } from '../src/bench/gate4-tokenizers.mjs';
import { validateTargetTokenizerCertificate } from '../scripts/v38-conformance.mjs';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const SCRIPT = path.join(ROOT, 'scripts', 'v38-capture-xai-budgets.mjs');
const API_KEY = 'test-budget-key-never-persist';
const registry = await loadRegistry();

function tokenPayload(count) {
  return {
    token_ids: Array.from({ length: count }, (_, index) => ({
      token_id: 5000 + index,
      string_token: 'x',
      token_bytes: [120]
    }))
  };
}

function mockTokenizer(counts = [42, 210], withRequestIds = true) {
  const calls = [];
  return {
    calls,
    async fetchImpl(url, options) {
      const index = calls.length;
      const body = JSON.parse(options.body);
      calls.push({ url, options, body });
      return {
        ok: true,
        status: 200,
        headers: {
          get(name) {
            return withRequestIds && name.toLowerCase() === 'x-request-id' ? `req-v38-budget-${index + 1}` : null;
          }
        },
        async json() {
          return tokenPayload(counts[index]);
        }
      };
    }
  };
}

test('Gate 1/2 binding recompiles exact roadmap sources and captures solver identity', () => {
  const bindings = buildV38BudgetBindings(registry);
  assert.deepEqual(Object.keys(bindings), ['room', 'building']);
  assert.equal(bindings.room.gate, 'GATE-1');
  assert.equal(bindings.room.maxTokensExclusive, 150);
  assert.equal(bindings.building.gate, 'GATE-2');
  assert.equal(bindings.building.maxTokensExclusive, 800);
  for (const binding of Object.values(bindings)) {
    assert.match(binding.source.declaredSourceSha256, /^sha256:[0-9a-f]{64}$/u);
    assert.match(binding.source.canonicalSourceSha256, /^sha256:[0-9a-f]{64}$/u);
    assert.match(binding.solve.eagerWorldHash, /^sha256:[0-9a-f]{64}$/u);
    assert.equal(binding.solve.eagerWorldHash, binding.solve.lazyWorldHash);
    assert.equal(binding.solve.worldHashIdentical, true);
    assert.equal(binding.solve.canonicalIdentical, true);
    assert.equal(binding.solve.passed, true);
    assert.ok(Object.values(binding.solve.assertions).every(Boolean));
  }
});

test('official grok-4.3 capture emits secret-free threshold certificates bound to request IDs', async () => {
  const mock = mockTokenizer();
  const capture = await captureV38BudgetCertificates({
    registry,
    apiKey: API_KEY,
    fetchImpl: mock.fetchImpl
  });
  assert.equal(mock.calls.length, 2);
  for (const [index, call] of mock.calls.entries()) {
    assert.equal(call.url, XAI_TOKENIZE_TEXT_URL);
    assert.equal(call.options.method, 'POST');
    assert.equal(call.body.model, GATE4_XAI_MODEL);
    assert.equal(call.options.headers.Authorization, `Bearer ${API_KEY}`);
    assert.ok(call.body.text.startsWith('W '));
    assert.equal(call.body.text, index === 0
      ? buildV38BudgetBindings(registry).room.canonicalSource
      : buildV38BudgetBindings(registry).building.canonicalSource);
  }

  const bindings = buildV38BudgetBindings(registry);
  const specifications = {
    room: { gate: 'GATE-1', measurement: 'room-token-budget', maxTokensExclusive: 150, certificateFormat: 'spatiallang-v38-budget-certificate', targetModel: GATE4_XAI_MODEL, contextId: 'room' },
    building: { gate: 'GATE-2', measurement: 'building-token-budget', maxTokensExclusive: 800, certificateFormat: 'spatiallang-v38-budget-certificate', targetModel: GATE4_XAI_MODEL, contextId: 'building' }
  };
  for (const contextId of ['room', 'building']) {
    const certificate = capture.certificates[contextId];
    assert.equal(certificate.status, 'certified');
    assert.equal(certificate.realTargetTokenizer, true);
    assert.equal(certificate.tokenizer.provider, 'xai');
    assert.equal(certificate.tokenizer.proxy, false);
    assert.match(certificate.tokenizer.requestId, /^req-v38-budget-/u);
    assert.equal(certificate.budget.passed, true);
    assert.deepEqual(certificate.blockers, []);
    assert.match(certificate.stamp, /^sha256:[0-9a-f]{64}$/u);
    assert.equal(JSON.stringify(certificate).includes(API_KEY), false);
    assert.deepEqual(
      validateTargetTokenizerCertificate(certificate, specifications[contextId], { budgetBinding: bindings[contextId] }),
      { valid: true, errors: [] }
    );
  }

  const output = await mkdtemp(path.join(tmpdir(), 'spatiallang-v38-budget-'));
  try {
    const written = await writeV38BudgetCertificates(capture, output, API_KEY);
    assert.deepEqual(new Set(written.files), new Set(Object.values(V38_BUDGET_CERTIFICATE_FILES)));
    for (const filename of written.files) {
      const serialized = await readFile(path.join(output, filename), 'utf8');
      assert.equal(serialized.includes(API_KEY), false);
      assert.equal(JSON.parse(serialized).status, 'certified');
    }
  } finally {
    await rm(output, { recursive: true, force: true });
  }
});

test('threshold failure or missing vendor request reference cannot certify a budget gate', async () => {
  const overBudget = await captureV38BudgetCertificates({
    registry,
    apiKey: API_KEY,
    fetchImpl: mockTokenizer([150, 800]).fetchImpl
  });
  for (const certificate of Object.values(overBudget.certificates)) {
    assert.equal(certificate.status, 'not-certified');
    assert.equal(certificate.budget.passed, false);
    assert.ok(certificate.blockers.includes('TOKEN_BUDGET_EXCEEDED'));
  }

  const unreferenced = await captureV38BudgetCertificates({
    registry,
    apiKey: API_KEY,
    fetchImpl: mockTokenizer([42, 210], false).fetchImpl
  });
  for (const certificate of Object.values(unreferenced.certificates)) {
    assert.equal(certificate.status, 'not-certified');
    assert.ok(certificate.blockers.includes('TOKENIZER_REQUEST_REFERENCE_MISSING'));
  }
});

test('budget capture CLI fails closed before loading project state when XAI_API_KEY is absent', () => {
  const env = { ...process.env };
  delete env.XAI_API_KEY;
  const result = spawnSync(process.execPath, [SCRIPT], {
    cwd: ROOT,
    env,
    encoding: 'utf8',
    windowsHide: true
  });
  assert.notEqual(result.status, 0);
  assert.match(result.stderr, /XAI_API_KEY is not configured/u);
  assert.equal(`${result.stdout}${result.stderr}`.includes(API_KEY), false);
});
