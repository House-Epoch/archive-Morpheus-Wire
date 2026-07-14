import { generatedSystemPrompt } from './prompt/generator.mjs';

export const XAI_MODEL = 'grok-4.3';
const XAI_RESPONSES_URL = 'https://api.x.ai/v1/responses';
// Rich granular authoring is the product goal: these ceilings exist to catch
// runaway responses, not to shape output. Never lower them to save tokens.
export const AGENT_REQUEST_LIMITS = Object.freeze({
  promptCharacters: 8000,
  sourceCharacters: 65536,
  maxOutputTokens: 24000,
  attemptTimeoutMs: 240000,
  reasoningEffort: 'high',
});
const MODEL_EDGE_ARTIFACTS = /^[\s\u200B\u2060\uFEFF]+|[\s\u200B\u2060\uFEFF]+$/gu;
const WHOLE_SOURCE_FENCE = /^\x60{3}(?:mcg|spatiallang|mtl)?[ \t]*\r?\n([\s\S]*?)\r?\n\x60{3}$/iu;
const WHOLE_JSON_FENCE = /^\x60{3}json[ \t]*\r?\n([\s\S]*?)\r?\n\x60{3}$/iu;
const STATEMENT_LINE = /^[ \t]*(?:W|P|R|L|C|X|A|K|M|D|Q)\b/u;
const WORLD_HEADER_LINE = /^[ \t]*W\b/u;

/**
 * Strip model wrappers and extract a compile-ready SpatialLang document.
 * Tolerates preamble, markdown fences, few-shot NL/END markers, and
 * double-escaped newlines without inventing codes or geometry.
 */
export function normalizeModelSource(source) {
  if (typeof source !== 'string') return source;
  let normalized = source.normalize('NFC').replace(MODEL_EDGE_ARTIFACTS, '');

  // Some providers/models emit literal "\n" sequences instead of newlines.
  if (!normalized.includes('\n') && /\\n/.test(normalized)) {
    normalized = normalized.replace(/\\r\\n/g, '\n').replace(/\\n/g, '\n').replace(/\\t/g, '\t');
  }

  const wholeFence = WHOLE_SOURCE_FENCE.exec(normalized);
  if (wholeFence) {
    normalized = wholeFence[1].replace(MODEL_EDGE_ARTIFACTS, '');
  } else {
    // Partial fences: drop opening/closing fence lines if present.
    normalized = normalized
      .replace(/^\s*\x60{3}(?:mcg|spatiallang|mtl)?[ \t]*\r?\n/iu, '')
      .replace(/\r?\n\x60{3}[ \t]*\s*$/u, '');
  }

  normalized = normalized
    .replace(/^(?:SpatialLang|Mapcog|MapCog|MTL|MCG)\s*:\s*/iu, '')
    .replace(MODEL_EDGE_ARTIFACTS, '');

  const rawLines = normalized.split(/\r?\n/);
  const start = rawLines.findIndex((line) => WORLD_HEADER_LINE.test(line));
  if (start < 0) {
    return normalized.replace(MODEL_EDGE_ARTIFACTS, '').trim();
  }

  const cleaned = [];
  for (let i = start; i < rawLines.length; i += 1) {
    const line = rawLines[i];
    const trimmed = line.trim();
    if (!trimmed) {
      if (cleaned.length) cleaned.push('');
      continue;
    }
    if (/^END\b/iu.test(trimmed)) break;
    if (/^NL\b/iu.test(trimmed)) continue;
    if (/^\x60{3}/u.test(trimmed)) break;
    if (STATEMENT_LINE.test(line) || trimmed.startsWith('#')) {
      cleaned.push(line.replace(/^[ \t]+/u, ''));
      continue;
    }
    // Trailing prose after a valid document — stop rather than feed it to the parser.
    if (cleaned.length) break;
  }

  return cleaned.join('\n').replace(MODEL_EDGE_ARTIFACTS, '').trim();
}

export const normalizeModelMtl = normalizeModelSource;

/**
 * Fix frequent model slips that the grammar rejects hard, without inventing geometry.
 * Example: `R bed id` → `R bed() id` for known zero-arg assembly rules.
 */
export function repairCommonAgentSyntax(source, registry) {
  if (typeof source !== 'string' || !registry) return source;
  const rulesByCode = registry.rulesByCode instanceof Map
    ? registry.rulesByCode
    : new Map((registry.rules ?? []).map((rule) => [rule.code, rule]));

  return source
    .split(/\r?\n/)
    .map((line) => {
      const match = /^([ \t]*R[ \t]+)([a-z][a-z0-9]*)([ \t]+)([A-Za-z0-9_.*@].*)$/u.exec(line);
      if (!match) return line;
      const [, prefix, code, space, rest] = match;
      if (rest.startsWith('(')) return line;
      const rule = rulesByCode.get(code);
      if (!rule) return line;
      // Only auto-close empty call forms for rules that do not require modifiers.
      if (rule.mandatoryModifier) return line;
      return prefix + code + '()' + space + rest;
    })
    .join('\n');
}

export function buildSystemPrompt(registry, profile = 'BUILD') {
  return generatedSystemPrompt(registry, profile);
}

const OUTPUT_SCHEMA = {
  type: 'object',
  additionalProperties: false,
  properties: {
    title: { type: 'string', minLength: 1, maxLength: 80 },
    summary: { type: 'string', minLength: 1, maxLength: 300 },
    source: {
      type: 'string',
      minLength: 1,
      maxLength: AGENT_REQUEST_LIMITS.sourceCharacters,
      description:
        'SpatialLang document only. Must begin with a W world header (W seed=… u=m tod=…). No markdown, no prose, no NL/END markers.',
    },
    warnings: {
      type: 'array',
      maxItems: 8,
      items: { type: 'string', maxLength: 240 },
    },
  },
  required: ['title', 'summary', 'source', 'warnings'],
};

const STRUCTURED_OUTPUT_CONTRACT = [
  'Return JSON with title, summary, source, and warnings.',
  'The source field is a SpatialLang document only: first non-empty line MUST be a W world header like "W seed=42 u=m tod=day scope=building".',
  'Do not put markdown fences, NL/END few-shot labels, explanations, or URLs in source.',
  'title and summary are short English labels for the UI; they must never appear inside source.',
].join(' ');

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
  if (prompt.length > AGENT_REQUEST_LIMITS.promptCharacters) {
    const error = new Error('Scene description exceeds the 8,000-character limit');
    error.code = 'INVALID_PROMPT';
    throw error;
  }

  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), AGENT_REQUEST_LIMITS.attemptTimeoutMs);
  try {
    const userContent = validationFeedback
      ? [
          'Generate a fresh document from the scene brief below.',
          STRUCTURED_OUTPUT_CONTRACT,
          'A prior independent draft was rejected by the deterministic validator:',
          'Error code: ' + validationFeedback.code,
          'Description: ' + (validationFeedback.description ?? validationFeedback.message),
          ...(validationFeedback.site ? ['Error site: ' + validationFeedback.site] : []),
          ...(validationFeedback.lineNumber ? ['Offending line number: ' + validationFeedback.lineNumber] : []),
          ...(validationFeedback.suggestion ? ['Validator suggestion: ' + validationFeedback.suggestion] : []),
          ...(validationFeedback.repairLine ? ['Machine repair line: ' + validationFeedback.repairLine] : []),
          'Fix the described failure, reconstruct from the brief, and obey the grammar exactly. Do not quote or recover the prior draft.',
          'Scene brief:',
          prompt.trim(),
        ].join('\n')
      : [STRUCTURED_OUTPUT_CONTRACT, 'Scene brief:', prompt.trim()].join('\n');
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
        reasoning: { effort: AGENT_REQUEST_LIMITS.reasoningEffort },
        max_output_tokens: AGENT_REQUEST_LIMITS.maxOutputTokens,
        input: [
          {
            role: 'system',
            content: buildSystemPrompt(registry, profile) + '\n\n' + STRUCTURED_OUTPUT_CONTRACT,
          },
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
      source: repairCommonAgentSyntax(normalizeModelSource(result.source), registry),
      model: payload.model ?? XAI_MODEL,
      responseId: payload.id ?? null,
      usage: responseUsage(payload),
      zeroDataRetention: response.headers.get('x-zero-data-retention') === 'true',
    };
  } catch (error) {
    if (error.name === 'AbortError') {
      const timeoutError = new Error(
        'Grok request timed out after ' + Math.round(AGENT_REQUEST_LIMITS.attemptTimeoutMs / 1000) + ' seconds',
      );
      timeoutError.code = 'XAI_TIMEOUT';
      throw timeoutError;
    }
    throw error;
  } finally {
    clearTimeout(timeout);
  }
}

export const generateMtlWithGrok = generateSpatialLangWithGrok;
