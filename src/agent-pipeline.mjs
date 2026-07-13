import { generateMapcogWithGrok } from './agent.mjs';
import { compileMapcog, MapcogSemanticError } from './mtl/compiler.mjs';
import { MapcogSyntaxError } from './mtl/parser.mjs';
import { AgentSecurityError, assertSafeAgentSource, scanUserPrompt } from './agent/adversarial.mjs';

const MAX_GENERATION_ATTEMPTS = 2;
const VALIDATION_RETRY_WARNING = 'Grok regenerated once after the deterministic Mapcog validator rejected the first draft.';
const PROVIDER_RETRY_WARNING = 'Grok retried once after an incomplete or unreadable structured response.';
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
  generate = generateMapcogWithGrok,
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
        traceId: attempt === 1 ? traceId : traceId + '-retry',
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
      const compiled = compileMapcog(safeAgent.source, registry);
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
      if (!(error instanceof MapcogSyntaxError) && !(error instanceof MapcogSemanticError)) throw error;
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
    }
  }

  throw new Error('Generation attempt invariant failed');
}
