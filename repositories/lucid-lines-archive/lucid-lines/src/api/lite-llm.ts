/**
 * Lite LLM client — DeepSeek V4 Flash (OpenAI-compatible).
 *
 * Replaces the former lightweight Grok 4.1 Fast path for summaries,
 * enrichment batches, continuity, thread refine, etc.
 *
 * Env:
 *   DEEPSEEK_API or DEEPSEEK_API_KEY  — API key (required)
 *   LITE_LLM_MODEL                    — override model id (default deepseek-v4-flash)
 *   LITE_LLM_BASE_URL                 — override base URL
 */
import OpenAI from 'openai';
import type { ChatCompletionMessageParam } from 'openai/resources/chat/completions';

export const LITE_PROVIDER = 'deepseek' as const;
export const LITE_MODEL_DEFAULT = 'deepseek-v4-flash';
/** OpenAI SDK expects a /v1 base; DeepSeek serves OpenAI-compatible paths there. */
export const LITE_BASE_URL_DEFAULT = 'https://api.deepseek.com/v1';

export function getLiteModel(): string {
  return process.env.LITE_LLM_MODEL?.trim() || LITE_MODEL_DEFAULT;
}

export function getLiteBaseUrl(): string {
  return process.env.LITE_LLM_BASE_URL?.trim() || LITE_BASE_URL_DEFAULT;
}

/** Resolve DeepSeek API key (supports DEEPSEEK_API from project .env). */
export function getLiteApiKey(): string | undefined {
  const key =
    process.env.DEEPSEEK_API_KEY?.trim() ||
    process.env.DEEPSEEK_API?.trim() ||
    undefined;
  return key || undefined;
}

export function requireLiteApiKey(): string {
  const key = getLiteApiKey();
  if (!key) {
    throw new Error(
      'DEEPSEEK_API (or DEEPSEEK_API_KEY) not set. Add it to .env for DeepSeek V4 Flash.',
    );
  }
  return key;
}

export function hasLiteApiKey(): boolean {
  return Boolean(getLiteApiKey());
}

export function createLiteClient(apiKey?: string): OpenAI {
  return new OpenAI({
    apiKey: apiKey ?? requireLiteApiKey(),
    baseURL: getLiteBaseUrl(),
  });
}

export interface LiteChatResponse {
  content: string;
  usage: {
    promptTokens: number;
    completionTokens: number;
    totalTokens: number;
  };
  model: string;
}

export interface LiteChatOptions {
  temperature?: number;
  maxTokens?: number;
  jsonMode?: boolean;
}

/**
 * Chat completion via DeepSeek V4 Flash (or LITE_LLM_MODEL override).
 */
export async function liteChat(
  messages: ChatCompletionMessageParam[],
  options: LiteChatOptions = {},
): Promise<LiteChatResponse> {
  const client = createLiteClient();
  const { temperature = 0.3, maxTokens = 4096, jsonMode = false } = options;
  const model = getLiteModel();

  try {
    const response = await client.chat.completions.create({
      model,
      messages,
      temperature,
      max_tokens: maxTokens,
      ...(jsonMode && { response_format: { type: 'json_object' } }),
    });

    const choice = response.choices[0];
    if (!choice?.message?.content) {
      throw new Error('Empty response from lite LLM (DeepSeek)');
    }

    return {
      content: choice.message.content,
      usage: {
        promptTokens: response.usage?.prompt_tokens ?? 0,
        completionTokens: response.usage?.completion_tokens ?? 0,
        totalTokens: response.usage?.total_tokens ?? 0,
      },
      model: response.model,
    };
  } catch (error) {
    if (error instanceof OpenAI.RateLimitError) {
      console.error('Rate limited by DeepSeek API. Waiting 10s...');
      await new Promise((r) => setTimeout(r, 10_000));
      return liteChat(messages, options);
    }
    throw error;
  }
}

function repairJSON(raw: string): string {
  let s = raw.trim();

  if (s.startsWith('```')) {
    s = s.replace(/^```(?:json)?\n?/, '').replace(/\n?```$/, '');
  }

  let braces = 0;
  let brackets = 0;
  let inString = false;
  let escape = false;

  for (const ch of s) {
    if (escape) {
      escape = false;
      continue;
    }
    if (ch === '\\') {
      escape = true;
      continue;
    }
    if (ch === '"') {
      inString = !inString;
      continue;
    }
    if (inString) continue;
    if (ch === '{') braces++;
    if (ch === '}') braces--;
    if (ch === '[') brackets++;
    if (ch === ']') brackets--;
  }

  if (inString) s += '"';
  while (brackets > 0) {
    s += ']';
    brackets--;
  }
  while (braces > 0) {
    s += '}';
    braces--;
  }

  s = s.replace(/,\s*([}\]])/g, '$1');
  return s;
}

export async function liteChatJSON<T>(
  systemPrompt: string,
  userPrompt: string,
  options: LiteChatOptions = {},
  _retryCount = 0,
): Promise<{ data: T; usage: LiteChatResponse['usage'] }> {
  const response = await liteChat(
    [
      { role: 'system', content: systemPrompt },
      { role: 'user', content: userPrompt },
    ],
    { ...options, jsonMode: true },
  );

  try {
    const data = JSON.parse(response.content) as T;
    return { data, usage: response.usage };
  } catch {
    try {
      const repaired = repairJSON(response.content);
      const data = JSON.parse(repaired) as T;
      console.warn('  (JSON repaired — model output was truncated)');
      return { data, usage: response.usage };
    } catch {
      if (_retryCount < 1) {
        console.warn('  (JSON parse failed, retrying with more tokens...)');
        return liteChatJSON<T>(
          systemPrompt,
          userPrompt,
          { ...options, maxTokens: (options.maxTokens ?? 8192) * 2 },
          _retryCount + 1,
        );
      }
      throw new Error(
        `Failed to parse JSON from lite LLM after retry. Raw output starts with: ${response.content.slice(0, 200)}...`,
      );
    }
  }
}

/** Raw OpenAI-compatible chat/completions POST (for services not using the SDK). */
export async function liteChatCompletionsFetch(body: Record<string, unknown>): Promise<Response> {
  const apiKey = requireLiteApiKey();
  const base = getLiteBaseUrl().replace(/\/$/, '');
  // Accept either https://api.deepseek.com or .../v1
  const url = /\/v1$/.test(base)
    ? `${base}/chat/completions`
    : `${base}/v1/chat/completions`;

  const { model: bodyModel, ...rest } = body;
  return fetch(url, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Authorization: `Bearer ${apiKey}`,
    },
    body: JSON.stringify({
      ...rest,
      model: (typeof bodyModel === 'string' && bodyModel) ? bodyModel : getLiteModel(),
    }),
  });
}
