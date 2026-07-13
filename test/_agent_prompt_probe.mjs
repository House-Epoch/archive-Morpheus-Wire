/**
 * Probe system prompt size without calling the network.
 * Uses the same generated BUILD profile as agent.mjs without calling a model.
 */
import { generatedSystemPrompt } from '../src/prompt/generator.mjs';

export function systemPromptLength(registry) {
  return generatedSystemPrompt(registry, 'BUILD').length;
}
