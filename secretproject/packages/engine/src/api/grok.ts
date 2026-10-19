import OpenAI from 'openai';
import type { ChatCompletionMessageParam } from 'openai/resources/chat/completions';
import type { ModelTier } from './model-router.js';

// xAI uses OpenAI-compatible API
const XAI_BASE_URL = 'https://api.x.ai/v1';
const MODEL = 'grok-4-1-fast';

export interface GrokResponse {
  content: string;
  usage: {
    promptTokens: number;
    completionTokens: number;
    totalTokens: number;
  };
  model: string;
}

export interface GrokOptions {
  temperature?: number;
  maxTokens?: number;
  jsonMode?: boolean;
  model?: ModelTier;
}

// Backward-compatible aliases (used by consumers that imported from claude-cli)
export type LLMResponse = GrokResponse;
export type LLMOptions = GrokOptions;
export interface ChatMessage {
  role: 'system' | 'user' | 'assistant';
  content: string;
}

// No-op: Grok always uses grok-4-1-fast regardless of tier
export function setDefaultTier(_tier: ModelTier): void {
  // Grok uses a single model; tier is ignored
}

function getClient(): OpenAI {
  const apiKey = process.env.XAI_API_KEY;
  if (!apiKey) {
    throw new Error(
      'XAI_API_KEY not set. Copy .env.example to .env and add your key.'
    );
  }
  return new OpenAI({
    apiKey,
    baseURL: XAI_BASE_URL,
  });
}

/**
 * Send a chat completion request to Grok 4-1-Fast.
 */
export async function chat(
  messages: ChatCompletionMessageParam[],
  options: GrokOptions = {}
): Promise<GrokResponse> {
  const client = getClient();
  const { temperature = 0.3, maxTokens = 4096, jsonMode = false } = options;

  try {
    const response = await client.chat.completions.create({
      model: MODEL,
      messages,
      temperature,
      max_tokens: maxTokens,
      ...(jsonMode && { response_format: { type: 'json_object' } }),
    });

    const choice = response.choices[0];
    if (!choice?.message?.content) {
      throw new Error('Empty response from Grok API');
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
      console.error('Rate limited by xAI API. Waiting 10s...');
      await new Promise((r) => setTimeout(r, 10_000));
      return chat(messages, options); // retry once
    }
    throw error;
  }
}

/**
 * Attempt to repair truncated or malformed JSON from model output.
 */
function repairJSON(raw: string): string {
  let s = raw.trim();

  // Strip markdown code fences if present
  if (s.startsWith('```')) {
    s = s.replace(/^```(?:json)?\n?/, '').replace(/\n?```$/, '');
  }

  // Count brackets and braces to detect truncation
  let braces = 0;
  let brackets = 0;
  let inString = false;
  let escape = false;

  for (const ch of s) {
    if (escape) { escape = false; continue; }
    if (ch === '\\') { escape = true; continue; }
    if (ch === '"') { inString = !inString; continue; }
    if (inString) continue;
    if (ch === '{') braces++;
    if (ch === '}') braces--;
    if (ch === '[') brackets++;
    if (ch === ']') brackets--;
  }

  // If we're still inside a string, close it
  if (inString) s += '"';

  // Close any unclosed brackets/braces
  while (brackets > 0) { s += ']'; brackets--; }
  while (braces > 0) { s += '}'; braces--; }

  // Fix trailing commas before closing brackets/braces
  s = s.replace(/,\s*([}\]])/g, '$1');

  return s;
}

/**
 * Send a system + user prompt and get back parsed JSON.
 * Includes JSON repair for truncated model output and retry on parse failure.
 */
export async function chatJSON<T>(
  systemPrompt: string,
  userPrompt: string,
  options: GrokOptions = {},
  _retryCount = 0
): Promise<{ data: T; usage: GrokResponse['usage'] }> {
  const response = await chat(
    [
      { role: 'system', content: systemPrompt },
      { role: 'user', content: userPrompt },
    ],
    { ...options, jsonMode: true }
  );

  try {
    const data = JSON.parse(response.content) as T;
    return { data, usage: response.usage };
  } catch {
    // Try repairing the JSON
    try {
      const repaired = repairJSON(response.content);
      const data = JSON.parse(repaired) as T;
      console.warn('  (JSON repaired — model output was truncated)');
      return { data, usage: response.usage };
    } catch {
      // Retry once with higher maxTokens
      if (_retryCount < 1) {
        console.warn('  (JSON parse failed, retrying with more tokens...)');
        return chatJSON<T>(
          systemPrompt,
          userPrompt,
          { ...options, maxTokens: (options.maxTokens ?? 8192) * 2 },
          _retryCount + 1
        );
      }
      throw new Error(`Failed to parse JSON from Grok after retry. Raw output starts with: ${response.content.slice(0, 200)}...`);
    }
  }
}

/**
 * Simple connection test.
 */
export async function testConnection(): Promise<void> {
  console.log('Testing Grok API connection...');
  console.log(`Endpoint: ${XAI_BASE_URL}`);
  console.log(`Model: ${MODEL}`);

  try {
    const response = await chat(
      [
        { role: 'system', content: 'You are a helpful assistant.' },
        { role: 'user', content: 'Say "Connected!" and nothing else.' },
      ],
      { maxTokens: 16 }
    );

    console.log(`Response: ${response.content}`);
    console.log(
      `Tokens: ${response.usage.promptTokens} prompt + ${response.usage.completionTokens} completion = ${response.usage.totalTokens} total`
    );
    console.log('API connection successful.');
  } catch (error) {
    console.error('API connection failed:', error);
    process.exit(1);
  }
}
