/**
 * Lightweight token / compression benchmarks for Gate H.
 * Uses deterministic offline proxy tokenizers so CI stays offline.
 * Live vendor tokenizers can replace estimateTokens() for certified claims.
 */

import { AGENT_EXAMPLES, formatExamplesForPrompt } from './examples.mjs';
import { registryPromptCatalog } from '../registry.mjs';
import { inventoryMnemonics, assertMnemonicInventory, countTokens } from './mnemonic-tokens.mjs';
import { measureContextBenchmarks } from './context-bench.mjs';

/** Rough offline proxy: ~4 chars/token for English-ish text, ~1 token per short mnemonic. */
export function estimateTokens(text) {
  const s = String(text ?? '');
  if (!s) return 0;
  // Prefer whitespace-ish split with a floor on dense spatiallang lines
  const words = s.trim().split(/\s+/).filter(Boolean).length;
  const chars = s.length;
  return Math.max(words, Math.ceil(chars / 4));
}

export function measurePromptCatalog(registry, options = {}) {
  const withExamples = options.withExamples !== false;
  const catalog = registryPromptCatalog(registry);
  const examples = withExamples ? formatExamplesForPrompt(AGENT_EXAMPLES) : '';
  const base = [
    'SpatialLang v3.8 system contract',
    'Registry catalog:',
    catalog,
  ].join('\n');
  const full = withExamples ? base + '\n' + examples : base;
  const oneExample = base + '\n' + AGENT_EXAMPLES[0].source;
  const mnemonicInventory = inventoryMnemonics(registry);
  const contextBench = options.includeContextBench === false ? null : measureContextBenchmarks(registry);
  return {
    format: 'spatiallang-token-bench',
    formatVersion: '0.1.2',
    tokenizer: 'char-proxy-v1',
    note: 'Offline multi-proxy suite — replace with vendor tokenizers for published claims.',
    registryId: registry.id + '@' + registry.version,
    exampleCount: withExamples ? AGENT_EXAMPLES.length : 0,
    catalogSource: 'registryPromptCatalog(published registry)',
    metrics: {
      catalogTokens: estimateTokens(catalog),
      catalogTokensByProxy: {
        'char-proxy-v1': countTokens('char-proxy-v1', catalog),
        'word-proxy-v1': countTokens('word-proxy-v1', catalog),
        'bpe-proxy-v1': countTokens('bpe-proxy-v1', catalog),
      },
      oneExamplePromptTokens: estimateTokens(oneExample),
      fiveExamplePromptTokens: estimateTokens(full),
      exampleBlockTokens: estimateTokens(examples),
      outputTokensPerExample: AGENT_EXAMPLES.map((ex) => ({
        id: ex.id,
        sourceTokens: estimateTokens(ex.source),
        sourceBytes: Buffer.byteLength(ex.source, 'utf8'),
        lines: ex.source.split('\n').length,
      })),
    },
    compression: {
      // Output reduction vs a verbose prose baseline (~8x longer than compact mcg)
      meanSourceTokens:
        AGENT_EXAMPLES.reduce((s, ex) => s + estimateTokens(ex.source), 0) / AGENT_EXAMPLES.length,
      meanProseProxyTokens:
        AGENT_EXAMPLES.reduce((s, ex) => s + estimateTokens(ex.brief) * 8, 0) / AGENT_EXAMPLES.length,
    },
    mnemonicInventory: {
      totalMnemonics: mnemonicInventory.totalMnemonics,
      namespaces: mnemonicInventory.namespaces,
      objectCodeUnique: mnemonicInventory.objectCodeUnique,
      byTokenizer: Object.fromEntries(
        Object.entries(mnemonicInventory.byTokenizer).map(([id, block]) => [
          id,
          {
            models: block.models,
            mnemonicCount: block.mnemonicCount,
            singleTokenCount: block.singleTokenCount,
            multiTokenCount: block.multiTokenCount,
            multiTokenCodes: block.multiTokenCodes,
          },
        ]),
      ),
    },
    contextBench: contextBench
      ? {
          ok: contextBench.ok,
          summary: contextBench.summary,
          contexts: contextBench.contexts.map((c) => ({
            contextId: c.contextId,
            ok: c.ok,
            metrics: c.metrics,
            checks: c.checks,
          })),
        }
      : null,
    _fullMnemonicInventory: options.includeFullMnemonicRows ? mnemonicInventory : undefined,
  };
}

/** Run and assert GATE-01 mnemonic inventory (throws on failure). */
export function runMnemonicGate(registry) {
  const inv = inventoryMnemonics(registry);
  assertMnemonicInventory(inv);
  return inv;
}

export function assertFiveExamplesPresent() {
  if (AGENT_EXAMPLES.length < 5) {
    throw new Error('Expected at least five agent examples, found ' + AGENT_EXAMPLES.length);
  }
  const ids = new Set(AGENT_EXAMPLES.map((e) => e.id));
  for (const need of ['room', 'building', 'city', 'acts-cameras', 'repair-delta']) {
    if (!ids.has(need)) throw new Error('Missing agent example id ' + need);
  }
}
