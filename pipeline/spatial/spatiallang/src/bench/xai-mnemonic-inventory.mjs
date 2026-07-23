import { mkdir, writeFile } from 'node:fs/promises';
import { dirname, resolve } from 'node:path';
import { listAllMnemonics } from '../agent/mnemonic-tokens.mjs';
import { gate4Sha256 } from './gate4-compression.mjs';
import { GATE4_XAI_MODEL, tokenizeText, tokenTextSha256 } from './gate4-tokenizers.mjs';

export const MAX_XAI_TOKENIZER_CONCURRENCY = 8;

function boundedConcurrency(value) {
  const parsed = Number(value);
  if (!Number.isSafeInteger(parsed) || parsed < 1) throw new Error('Tokenizer concurrency must be a positive integer');
  return Math.min(parsed, MAX_XAI_TOKENIZER_CONCURRENCY);
}

function assertSecretFree(value, apiKey) {
  const serialized = JSON.stringify(value);
  if (typeof apiKey === 'string' && apiKey.length >= 8 && serialized.includes(apiKey)) {
    const error = new Error('Refusing to persist a mnemonic artifact containing API key material');
    error.code = 'SECRET_LEAK_BLOCKED';
    throw error;
  }
  return serialized;
}

export async function measureXaiMnemonicInventory({
  registry,
  apiKey,
  model = GATE4_XAI_MODEL,
  tokenizerRevision = 'xai-tokenize-text-v1',
  concurrency = 4,
  fetchImpl = globalThis.fetch,
}) {
  if (model !== GATE4_XAI_MODEL) throw new Error('Real mnemonic inventory is pinned to ' + GATE4_XAI_MODEL);
  const workerCount = boundedConcurrency(concurrency);
  const mnemonics = listAllMnemonics(registry);
  const uniqueCodes = [...new Set(mnemonics.map((item) => item.code))];
  const results = new Array(uniqueCodes.length);
  let nextIndex = 0;

  async function worker() {
    while (true) {
      const index = nextIndex;
      nextIndex += 1;
      if (index >= uniqueCodes.length) return;
      const code = uniqueCodes[index];
      const tokenized = await tokenizeText({ text: code, apiKey, model, fetchImpl });
      results[index] = {
        code,
        textSha256: tokenTextSha256(code),
        tokenCount: tokenized.tokenCount,
        tokenIds: tokenized.tokens.map((token) => token.tokenId),
        stringTokens: tokenized.tokens.map((token) => token.stringToken),
        requestId: tokenized.requestId,
      };
    }
  }

  await Promise.all(Array.from({ length: Math.min(workerCount, uniqueCodes.length) }, () => worker()));
  const byCode = new Map(results.map((item) => [item.code, item]));
  const rows = mnemonics.map((mnemonic) => {
    const measured = byCode.get(mnemonic.code);
    return {
      namespace: mnemonic.namespace,
      code: mnemonic.code,
      id: mnemonic.id,
      textSha256: measured.textSha256,
      tokenCount: measured.tokenCount,
      singleToken: measured.tokenCount === 1,
      tokenIds: measured.tokenIds,
      stringTokens: measured.stringTokens,
      requestId: measured.requestId,
    };
  });
  const multi = rows.filter((row) => !row.singleToken);
  const report = {
    format: 'spatiallang-xai-mnemonic-token-inventory',
    formatVersion: '1.0.0',
    provider: 'xai',
    model,
    tokenizerRevision,
    endpoint: '/v1/tokenize-text',
    registry: { id: registry.id, version: registry.version },
    concurrency: workerCount,
    totalMnemonics: rows.length,
    uniqueTextsMeasured: uniqueCodes.length,
    singleTokenCount: rows.length - multi.length,
    multiTokenCount: multi.length,
    multiTokenCodes: [...new Set(multi.map((row) => row.code))].sort(),
    rows,
  };
  const stamped = Object.freeze({ ...report, stamp: gate4Sha256(report) });
  assertSecretFree(stamped, apiKey);
  return stamped;
}

export async function writeXaiMnemonicInventory(report, outputFile, apiKey = null) {
  assertSecretFree(report, apiKey);
  const output = resolve(outputFile);
  await mkdir(dirname(output), { recursive: true });
  await writeFile(output, JSON.stringify(report, null, 2) + '\n', 'utf8');
  return output;
}

