export const TOKENIZER_VERSION = 'morpheus-char4-v1';
export const DEFAULT_MAX_ITEMS = 24;
export const DEFAULT_MAX_CHARACTERS = 16000;
export const DEFAULT_MAX_TOKENS = 4000;

/**
 * Deterministically estimates token count from any JSON-serializable value.
 */
export function estimateTokens(value) {
  if (value === null || value === undefined) return 0;
  const text = typeof value === 'string' ? value : JSON.stringify(value);
  if (!text) return 0;
  return Math.ceil(text.length / 4);
}

/**
 * Estimates character length of a string or JSON-serializable object.
 */
export function estimateCharacters(value) {
  if (value === null || value === undefined) return 0;
  return typeof value === 'string' ? value.length : JSON.stringify(value).length;
}

/**
 * Normalizes context budget bounds with explicit defaults.
 */
export function normalizeContextBudget(budget = {}) {
  const maxItems = Number.isInteger(budget.maxItems) && budget.maxItems > 0
    ? budget.maxItems
    : DEFAULT_MAX_ITEMS;
  const maxCharacters = Number.isInteger(budget.maxCharacters) && budget.maxCharacters > 0
    ? budget.maxCharacters
    : DEFAULT_MAX_CHARACTERS;
  const maxTokens = Number.isInteger(budget.maxTokens) && budget.maxTokens > 0
    ? budget.maxTokens
    : DEFAULT_MAX_TOKENS;

  return Object.freeze({
    tokenizerVersion: TOKENIZER_VERSION,
    maxItems,
    maxCharacters,
    maxTokens,
  });
}

/**
 * Tracks running budget usage and produces an immutable budget accounting summary.
 */
export function createBudgetTracker(budgetConfig = {}) {
  const limits = normalizeContextBudget(budgetConfig);
  let usedItems = 0;
  let usedCharacters = 0;
  let usedTokens = 0;

  return {
    limits,
    canFit(item) {
      const chars = estimateCharacters(item);
      const tokens = estimateTokens(item);
      return (
        usedItems + 1 <= limits.maxItems
        && usedCharacters + chars <= limits.maxCharacters
        && usedTokens + tokens <= limits.maxTokens
      );
    },
    consume(item) {
      const chars = estimateCharacters(item);
      const tokens = estimateTokens(item);
      usedItems += 1;
      usedCharacters += chars;
      usedTokens += tokens;
      return { chars, tokens };
    },
    snapshot({ omittedCount = 0, requiredOmittedCount = 0, deeperReadHandles = [] } = {}) {
      return Object.freeze({
        tokenizerVersion: limits.tokenizerVersion,
        maxItems: limits.maxItems,
        maxCharacters: limits.maxCharacters,
        maxTokens: limits.maxTokens,
        usedItems,
        usedCharacters,
        usedTokens,
        remainingTokens: Math.max(0, limits.maxTokens - usedTokens),
        omittedCount,
        requiredOmittedCount,
        truncated: omittedCount > 0,
        complete: omittedCount === 0,
        deeperReadHandles: [...deeperReadHandles],
      });
    },
  };
}
