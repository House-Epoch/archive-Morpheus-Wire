/**
 * Lite LLM facade (legacy module path: api/grok).
 *
 * Historically backed by Grok 4.1 Fast (xAI). Now routes to DeepSeek V4 Flash
 * via api/lite-llm.ts. Import paths keep working; prefer api/lite-llm for new code.
 */
import type { ChatCompletionMessageParam } from 'openai/resources/chat/completions';
import {
  getLiteModel,
  getLiteBaseUrl,
  hasLiteApiKey,
  liteChat,
  liteChatJSON,
  type LiteChatOptions,
  type LiteChatResponse,
} from './lite-llm.js';

/** @deprecated Use LiteChatResponse — kept for existing call sites */
export type GrokResponse = LiteChatResponse;
/** @deprecated Use LiteChatOptions */
export type GrokOptions = LiteChatOptions;

/**
 * Send a chat completion to the configured lite model (DeepSeek V4 Flash).
 */
export async function chat(
  messages: ChatCompletionMessageParam[],
  options: GrokOptions = {},
): Promise<GrokResponse> {
  return liteChat(messages, options);
}

/**
 * System + user prompt → parsed JSON via lite model.
 */
export async function chatJSON<T>(
  systemPrompt: string,
  userPrompt: string,
  options: GrokOptions = {},
  _retryCount = 0,
): Promise<{ data: T; usage: GrokResponse['usage'] }> {
  return liteChatJSON<T>(systemPrompt, userPrompt, options, _retryCount);
}

/**
 * Simple connection test against DeepSeek V4 Flash.
 */
export async function testConnection(): Promise<void> {
  console.log('Testing lite LLM API connection (DeepSeek V4 Flash)...');
  console.log(`Endpoint: ${getLiteBaseUrl()}`);
  console.log(`Model: ${getLiteModel()}`);
  console.log(`Key configured: ${hasLiteApiKey() ? 'yes' : 'no'}`);

  try {
    const response = await chat(
      [
        { role: 'system', content: 'You are a helpful assistant.' },
        { role: 'user', content: 'Say "Connected!" and nothing else.' },
      ],
      { maxTokens: 16 },
    );

    console.log(`Response: ${response.content}`);
    console.log(
      `Tokens: ${response.usage.promptTokens} prompt + ${response.usage.completionTokens} completion = ${response.usage.totalTokens} total`,
    );
    console.log('API connection successful.');
  } catch (error) {
    console.error('API connection failed:', error);
    process.exit(1);
  }
}
