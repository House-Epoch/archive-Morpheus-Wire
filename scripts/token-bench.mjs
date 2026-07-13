import { loadRegistry } from '../src/registry.mjs';
import { measurePromptCatalog, assertFiveExamplesPresent, runMnemonicGate } from '../src/agent/token-bench.mjs';
import { measureContextBenchmarks, assertContextBenchmarks } from '../src/agent/context-bench.mjs';

assertFiveExamplesPresent();
const registry = await loadRegistry();
const mnemonic = runMnemonicGate(registry);
const contexts = measureContextBenchmarks(registry);
assertContextBenchmarks(contexts);
const report = measurePromptCatalog(registry);
console.log(
  JSON.stringify(
    {
      tokenBench: report,
      mnemonicGate: {
        totalMnemonics: mnemonic.totalMnemonics,
        namespaces: mnemonic.namespaces,
        byTokenizer: Object.fromEntries(
          Object.entries(mnemonic.byTokenizer).map(([id, b]) => [
            id,
            {
              models: b.models,
              singleTokenCount: b.singleTokenCount,
              multiTokenCount: b.multiTokenCount,
            },
          ]),
        ),
      },
      contextGate: contexts.summary,
    },
    null,
    2,
  ),
);
