import { generatedSystemPrompt } from './prompt/generator.mjs';

export const XAI_MODEL = 'grok-4.3';
const XAI_RESPONSES_URL = 'https://api.x.ai/v1/responses';
const XAI_ATTEMPT_TIMEOUT_MS = 60000;
const MODEL_EDGE_ARTIFACTS = /^[\s\u200B\u2060\uFEFF]+|[\s\u200B\u2060\uFEFF]+$/gu;
const WHOLE_SOURCE_FENCE = /^\x60{3}(?:mcg|spatiallang)?[ \t]*\r?\n([\s\S]*?)\r?\n\x60{3}$/iu;
const WHOLE_JSON_FENCE = /^\x60{3}json[ \t]*\r?\n([\s\S]*?)\r?\n\x60{3}$/iu;

export function normalizeModelSource(source) {
  if (typeof source !== 'string') return source;
  let normalized = source.normalize('NFC').replace(MODEL_EDGE_ARTIFACTS, '');
  const fenced = WHOLE_SOURCE_FENCE.exec(normalized);
  if (fenced) normalized = fenced[1].replace(MODEL_EDGE_ARTIFACTS, '');
  normalized = normalized.replace(/^SpatialLang\s*:\s*(?=W\s)/iu, '');
  return normalized.replace(MODEL_EDGE_ARTIFACTS, '');
}

export const normalizeModelMtl = normalizeModelSource;

export function buildSystemPrompt(registry, profile = 'BUILD') {
  return generatedSystemPrompt(registry, profile);
}

const OUTPUT_SCHEMA = {
  type: 'object',
  additionalProperties: false,
  properties: {
    title: { type: 'string', minLength: 1, maxLength: 80 },
    summary: { type: 'string', minLength: 1, maxLength: 300 },
    source: { type: 'string', minLength: 1, maxLength: 2048 },
    warnings: {
      type: 'array',
      maxItems: 8,
      items: { type: 'string', maxLength: 240 },
    },
  },
  required: ['title', 'summary', 'source', 'warnings'],
};

function extractOutputText(payload) {
  for (const item of payload.output ?? []) {
    if (item.type !== 'message') continue;
    for (const content of item.content ?? []) {
      if (content.type === 'output_text' && typeof content.text === 'string') return content.text;
    }
  }
  throw new Error('xAI response did not contain output_text');
}

function responseUsage(payload) {
  return payload.usage
    ? {
        inputTokens: payload.usage.input_tokens ?? null,
        outputTokens: payload.usage.output_tokens ?? null,
        totalTokens: payload.usage.total_tokens ?? null,
        cachedTokens: payload.usage.input_tokens_details?.cached_tokens ?? null,
        costUsdTicks: payload.usage.cost_in_usd_ticks ?? null,
      }
    : null;
}

function structuredOutputError(payload, outputText, cause) {
  const status = String(payload.status ?? 'unknown').replace(/[^A-Za-z0-9_-]/gu, '').slice(0, 40) || 'unknown';
  const reason = String(payload.incomplete_details?.reason ?? '').replace(/[^A-Za-z0-9_-]/gu, '').slice(0, 80);
  const causeMessage = String(cause?.message ?? 'schema mismatch').replace(/[\r\n]/gu, ' ').slice(0, 120);
  const characters = typeof outputText === 'string' ? outputText.length : 0;
  const detail = 'status=' + status + (reason ? ', reason=' + reason : '') + ', outputCharacters=' + characters;
  const error = new Error('Grok returned an unreadable structured response (' + detail + '; ' + causeMessage + ')');
  error.code = status === 'incomplete' ? 'XAI_INCOMPLETE' : 'XAI_INVALID_OUTPUT';
  error.usage = responseUsage(payload);
  return error;
}

export function parseGrokStructuredOutput(payload) {
  let outputText = '';
  try {
    if (payload.status && payload.status !== 'completed') throw new Error('response was not completed');
    outputText = extractOutputText(payload).trim();
    const fenced = WHOLE_JSON_FENCE.exec(outputText);
    if (fenced) outputText = fenced[1].trim();
    const result = JSON.parse(outputText);
    if (
      !result ||
      typeof result !== 'object' ||
      typeof result.title !== 'string' ||
      typeof result.summary !== 'string' ||
      typeof result.source !== 'string' ||
      !Array.isArray(result.warnings) ||
      result.warnings.some((warning) => typeof warning !== 'string')
    ) {
      throw new Error('structured response did not match the expected shape');
    }
    return result;
  } catch (cause) {
    throw structuredOutputError(payload, outputText, cause);
  }
}

export async function generateSpatialLangWithGrok({
  apiKey,
  prompt,
  registry,
  traceId,
  validationFeedback = null,
  profile = 'BUILD',
}) {
  if (!apiKey) {
    const error = new Error('XAI_API_KEY is not configured');
    error.code = 'AGENT_NOT_CONFIGURED';
    throw error;
  }
  if (typeof prompt !== 'string' || prompt.trim().length < 3) {
    const error = new Error('Scene description must contain at least three characters');
    error.code = 'INVALID_PROMPT';
    throw error;
  }
  if (prompt.length > 8000) {
    const error = new Error('Scene description exceeds the 8,000-character limit');
    error.code = 'INVALID_PROMPT';
    throw error;
  }

  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), XAI_ATTEMPT_TIMEOUT_MS);
  try {
    const userContent = validationFeedback
      ? [
          'Generate a fresh document from the scene brief below.',
          'A prior independent draft was rejected by the deterministic validator:',
          validationFeedback.code + ' - ' + validationFeedback.message,
          ...(validationFeedback.repairLine ? ['Machine repair line: ' + validationFeedback.repairLine] : []),
          'Reconstruct from the brief and obey the grammar exactly. Do not quote or recover the prior draft.',
          'Scene brief:',
          prompt.trim(),
        ].join('\n')
      : prompt.trim();
    const response = await fetch(XAI_RESPONSES_URL, {
      method: 'POST',
      headers: {
        Authorization: 'Bearer ' + apiKey,
        'Content-Type': 'application/json',
        'X-Client-Request-Id': traceId,
      },
      body: JSON.stringify({
        model: XAI_MODEL,
        store: false,
        reasoning: { effort: 'low' },
        max_output_tokens: 3000,
        input: [
          { role: 'system', content: buildSystemPrompt(registry, profile) },
          { role: 'user', content: userContent },
        ],
        text: {
          format: {
            type: 'json_schema',
            name: 'spatiallang_scene',
            strict: true,
            schema: OUTPUT_SCHEMA,
          },
        },
      }),
      signal: controller.signal,
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) {
      const message = payload?.error?.message || 'xAI request failed with status ' + response.status;
      const error = new Error(message);
      error.code = 'XAI_' + response.status;
      throw error;
    }
    let result;
    try {
      result = parseGrokStructuredOutput(payload);
    } catch (error) {
      error.zeroDataRetention = response.headers.get('x-zero-data-retention') === 'true';
      throw error;
    }
    return {
      ...result,
      source: normalizeModelSource(result.source),
      model: payload.model ?? XAI_MODEL,
      responseId: payload.id ?? null,
      usage: responseUsage(payload),
      zeroDataRetention: response.headers.get('x-zero-data-retention') === 'true',
    };
  } catch (error) {
    if (error.name === 'AbortError') {
      const timeoutError = new Error('Grok request timed out after 60 seconds');
      timeoutError.code = 'XAI_TIMEOUT';
      throw timeoutError;
    }
    throw error;
  } finally {
    clearTimeout(timeout);
  }
}

export const generateMtlWithGrok = generateSpatialLangWithGrok;
