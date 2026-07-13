/**
 * Probe system prompt size without calling the network.
 * Mirrors agent.mjs composition for offline tests.
 */
import { registryPromptCatalog } from '../src/registry.mjs';
import { formatExamplesForPrompt } from '../src/agent/examples.mjs';

export function systemPromptLength(registry) {
  const catalog = registryPromptCatalog(registry);
  const text = [
    'You are the Mapcog v3.1 symbolic-world compiler.',
    formatExamplesForPrompt(),
    'Registry catalog:',
    catalog,
  ].join('\n');
  return text.length;
}
