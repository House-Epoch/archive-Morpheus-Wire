import { generateSpatialLangWithGrok } from './agent.mjs';
import { compileSpatialLang, SpatialLangSemanticError } from './mtl/compiler.mjs';
import { SpatialLangSyntaxError } from './mtl/parser.mjs';
import { AgentSecurityError, assertSafeAgentSource, scanUserPrompt } from './agent/adversarial.mjs';

export const MAX_GENERATION_ATTEMPTS = 3;
const VALIDATION_RETRY_WARNING = 'Grok regenerated after the deterministic SpatialLang validator rejected an earlier draft.';
const PROVIDER_RETRY_WARNING = 'Grok retried after an incomplete or unreadable structured response.';
const RETRYABLE_PROVIDER_ERRORS = new Set([
  'XAI_INVALID_OUTPUT',
  'XAI_INCOMPLETE',
  'XAI_TIMEOUT',
  'XAI_500',
  'XAI_502',
  'XAI_503',
  'XAI_504',
]);

function aggregateUsage(records, attempts) {
  if (records.length !== attempts || records.some((usage) => !usage)) return null;
  const fields = ['inputTokens', 'outputTokens', 'totalTokens', 'cachedTokens', 'costUsdTicks'];
  const total = {};
  for (const field of fields) {
    const values = records.map((usage) => usage[field]);
    total[field] = values.every((value) => typeof value === 'number' && Number.isFinite(value))
      ? values.reduce((sum, value) => sum + value, 0)
      : null;
  }
  total.attempts = attempts;
  return total;
}

function decorateAgent(agent, usageRecords, retentionRecords, attempts, retryWarning) {
  return {
    ...agent,
    warnings: retryWarning ? [retryWarning, ...(agent.warnings ?? [])] : agent.warnings ?? [],
    usage: aggregateUsage(usageRecords, attempts),
    generationAttempts: attempts,
    zeroDataRetention: retentionRecords.length > 0 && retentionRecords.every(Boolean),
  };
}

function escapeRegExp(value) {
  return String(value).replace(/[.*+?^${}()|[\]\\]/gu, '\\$&');
}

/**
 * Three failed E! repairs terminate deterministically.  When the validator
 * supplied sugg=, the engine may make that one substitution and must expose it
 * on the result; no silent correction and no unbounded loop.
 */
function applyEngineSuggestion(source, error) {
  const suggestion = error?.suggestion ?? /(?:^|\s)sugg=([^\s]+)/u.exec(error?.repairLine ?? '')?.[1];
  if (!suggestion || !error?.site?.startsWith('P:')) return null;
  const id = error.site.slice(2);
  const pattern = new RegExp('(^|\\n)([ \\t]*(?:D[ \\t]+add[ \\t]+)?P[ \\t]+)([^ \\t\\r\\n]+)([ \\t]+' + escapeRegExp(id) + '(?:[ \\t]|$))', 'u');
  const match = pattern.exec(source);
  if (!match) return null;
  const correctedSource = source.slice(0, match.index) + match[1] + match[2] + suggestion + match[4] + source.slice(match.index + match[0].length);
  return {
    source: correctedSource,
    site: error.site,
    from: match[3],
    to: suggestion,
    repairLine: error.repairLine,
    loud: true,
  };
}

export class AgentValidationError extends Error {
  constructor(cause, agent) {
    super(cause.message, { cause });
    this.name = 'AgentValidationError';
    this.code = cause.code;
    this.repairLine = cause.repairLine;
    this.agent = agent;
  }
}

export async function generateValidatedScene({
  apiKey,
  prompt,
  registry,
  traceId,
  generate = generateSpatialLangWithGrok,
}) {
  const usageRecords = [];
  const retentionRecords = [];
  let validationFeedback = null;
  let retryWarning = null;
  const promptRisk = scanUserPrompt(prompt);

  for (let attempt = 1; attempt <= MAX_GENERATION_ATTEMPTS; attempt += 1) {
    let agent;
    try {
      agent = await generate({
        apiKey,
        prompt,
        registry,
        traceId: attempt === 1 ? traceId : traceId + '-retry-' + attempt,
        validationFeedback,
      });
    } catch (error) {
      if (error.usage) usageRecords.push(error.usage);
      if (typeof error.zeroDataRetention === 'boolean') retentionRecords.push(error.zeroDataRetention);
      if (attempt < MAX_GENERATION_ATTEMPTS && RETRYABLE_PROVIDER_ERRORS.has(error.code)) {
        retryWarning = PROVIDER_RETRY_WARNING;
        validationFeedback = null;
        continue;
      }
      throw error;
    }
    usageRecords.push(agent.usage);
    retentionRecords.push(agent.zeroDataRetention);

    try {
      // Security scan before compile — never execute hostile model payloads.
      assertSafeAgentSource(agent.source);
      // Strip any model-claimed spatial query answers; engine recompute only (MCG-AGENT-NO-TRUST-QUERY).
      const safeAgent = {
        ...agent,
        queryResults: undefined,
        queries: undefined,
        spatialAnswers: undefined,
      };
      const compiled = compileSpatialLang(safeAgent.source, registry);
      // compiled.scene.queries are always from runSpatialQuery after geometry finalization.
      const decorated = decorateAgent(safeAgent, usageRecords, retentionRecords, attempt, retryWarning);
      if (promptRisk.risky) {
        decorated.warnings = [
          'User prompt flagged for injection-like content; output still locally validated.',
          ...(decorated.warnings ?? []),
        ];
        decorated.promptRiskFlags = promptRisk.flags;
      }
      decorated.queryPolicy = 'engine-only';
      return {
        agent: decorated,
        compiled,
        queryPolicy: 'engine-only',
      };
    } catch (error) {
      if (error instanceof AgentSecurityError) {
        if (attempt === MAX_GENERATION_ATTEMPTS) {
          throw new AgentValidationError(
            error,
            decorateAgent(agent, usageRecords, retentionRecords, attempt, retryWarning),
          );
        }
        retryWarning = VALIDATION_RETRY_WARNING;
        validationFeedback = {
          code: error.code,
          message: String(error.message).slice(0, 500),
          repairLine: error.repairLine,
        };
        continue;
      }
      if (!(error instanceof SpatialLangSyntaxError) && !(error instanceof SpatialLangSemanticError)) throw error;
      if (attempt === MAX_GENERATION_ATTEMPTS) {
        const substitution = applyEngineSuggestion(agent.source, error);
        if (substitution) {
          try {
            assertSafeAgentSource(substitution.source);
            const compiled = compileSpatialLang(substitution.source, registry);
            const decorated = decorateAgent(
              { ...agent, source: substitution.source },
              usageRecords,
              retentionRecords,
              attempt,
              retryWarning,
            );
            decorated.warnings = [
              'ENGINE SUBSTITUTION after three failed E! repairs: ' + substitution.site + ' ' + substitution.from + '→' + substitution.to + '.',
              ...(decorated.warnings ?? []),
            ];
            decorated.engineSubstitution = substitution;
            decorated.queryPolicy = 'engine-only';
            return { agent: decorated, compiled, queryPolicy: 'engine-only', engineSubstitution: substitution };
          } catch {
            // If the deterministic substitution does not produce a valid world,
            // surface the original hard failure; never attempt another repair.
          }
        }
        throw new AgentValidationError(
          error,
          decorateAgent(agent, usageRecords, retentionRecords, attempt, retryWarning),
        );
      }
      retryWarning = VALIDATION_RETRY_WARNING;
      validationFeedback = {
        code: error.code,
        message: String(error.message).slice(0, 500),
        repairLine: error.repairLine,
      };
    }
  }

  throw new Error('Generation attempt invariant failed');
}
