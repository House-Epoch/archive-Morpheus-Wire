import { loadRegistry } from '../src/registry.mjs';
import { measurePromptCatalog, assertFiveExamplesPresent } from '../src/agent/token-bench.mjs';

assertFiveExamplesPresent();
const registry = await loadRegistry();
const report = measurePromptCatalog(registry);
console.log(JSON.stringify(report, null, 2));
