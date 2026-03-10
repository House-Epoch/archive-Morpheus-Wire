/**
 * Claude CLI client — spawns `claude` CLI subprocess for LLM calls.
 * Drop-in replacement for grok.ts: same `chat()` and `chatJSON()` interface.
 */
import { spawn } from 'child_process';
import type { ModelTier } from './model-router.js';
import { getModelId } from './model-router.js';

// ─── Types (compatible with GrokResponse/GrokOptions) ────────────

export interface LLMResponse {
  content: string;
  usage: {
    promptTokens: number;
    completionTokens: number;
    totalTokens: number;
  };
  model: string;
}

export interface LLMOptions {
  temperature?: number;
  maxTokens?: number;
  jsonMode?: boolean;
  model?: ModelTier;
}

export interface ChatMessage {
  role: 'system' | 'user' | 'assistant';
  content: string;
}

// Keep backward-compatible aliases
export type GrokResponse = LLMResponse;
export type GrokOptions = LLMOptions;

// ─── Active model tier (can be changed per-call) ─────────────────

let defaultTier: ModelTier = 'sonnet';

export function setDefaultTier(tier: ModelTier): void {
  defaultTier = tier;
}

// ─── Core: spawn claude CLI ──────────────────────────────────────

function runClaude(prompt: string, modelId: string, maxTokens: number): Promise<string> {
  return new Promise((resolve, reject) => {
    const args = [
      '--print',
      '--model', modelId,
      '--max-tokens', String(maxTokens),
    ];

    const child = spawn('claude', args, {
      stdio: ['pipe', 'pipe', 'pipe'],
      shell: true,
    });

    let stdout = '';
    let stderr = '';

    child.stdout.on('data', (data: Buffer) => { stdout += data.toString(); });
    child.stderr.on('data', (data: Buffer) => { stderr += data.toString(); });

    child.on('close', (code) => {
      if (code !== 0) {
        reject(new Error(`Claude CLI exited with code ${code}: ${stderr.trim()}`));
        return;
      }
      resolve(stdout.trim());
    });

    child.on('error', (err) => {
      reject(new Error(`Failed to spawn claude CLI: ${err.message}. Is claude installed?`));
    });

    // Write prompt to stdin
    child.stdin.write(prompt);
    child.stdin.end();
  });
}

// ─── Chat interface ──────────────────────────────────────────────

/**
 * Send a chat completion via Claude CLI.
 * Messages are flattened into a single prompt (system + user context).
 */
export async function chat(
  messages: ChatMessage[],
  options: LLMOptions = {}
): Promise<LLMResponse> {
  const { maxTokens = 4096, model } = options;
  const tier = model ?? defaultTier;
  const modelId = getModelId(tier);

  // Flatten messages into a prompt
  const prompt = flattenMessages(messages);

  const content = await runClaude(prompt, modelId, maxTokens);

  if (!content) {
    throw new Error('Empty response from Claude CLI');
  }

  // Claude CLI doesn't report usage, estimate from content
  const estimatedPromptTokens = Math.ceil(prompt.length / 4);
  const estimatedCompletionTokens = Math.ceil(content.length / 4);

  return {
    content,
    usage: {
      promptTokens: estimatedPromptTokens,
      completionTokens: estimatedCompletionTokens,
      totalTokens: estimatedPromptTokens + estimatedCompletionTokens,
    },
    model: modelId,
  };
}

function flattenMessages(messages: ChatMessage[]): string {
  const parts: string[] = [];
  for (const msg of messages) {
    if (msg.role === 'system') {
      parts.push(`<system>\n${msg.content}\n</system>`);
    } else if (msg.role === 'user') {
      parts.push(msg.content);
    } else if (msg.role === 'assistant') {
      parts.push(`<assistant>\n${msg.content}\n</assistant>`);
    }
  }
  return parts.join('\n\n');
}

// ─── JSON repair (carried forward from grok.ts) ─────────────────

function repairJSON(raw: string): string {
  let s = raw.trim();

  // Strip markdown code fences if present
  if (s.startsWith('```')) {
    s = s.replace(/^```(?:json)?\n?/, '').replace(/\n?```$/, '');
  }

  // Find the first { or [ to strip any preamble text
  const firstBrace = s.indexOf('{');
  const firstBracket = s.indexOf('[');
  const starts: number[] = [];
  if (firstBrace >= 0) starts.push(firstBrace);
  if (firstBracket >= 0) starts.push(firstBracket);
  if (starts.length > 0) {
    s = s.slice(Math.min(...starts));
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

// ─── ChatJSON interface ──────────────────────────────────────────

/**
 * Send a system + user prompt and get back parsed JSON.
 * Includes JSON repair for truncated output and retry on parse failure.
 */
export async function chatJSON<T>(
  systemPrompt: string,
  userPrompt: string,
  options: LLMOptions = {},
  _retryCount = 0
): Promise<{ data: T; usage: LLMResponse['usage'] }> {
  // Add JSON instruction to system prompt
  const jsonSystemPrompt = `${systemPrompt}\n\nIMPORTANT: Respond with valid JSON only. No markdown, no explanation, no preamble — just the JSON object.`;

  const response = await chat(
    [
      { role: 'system', content: jsonSystemPrompt },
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
      throw new Error(
        `Failed to parse JSON from Claude after retry. Raw output starts with: ${response.content.slice(0, 200)}...`
      );
    }
  }
}

// ─── Connection test ─────────────────────────────────────────────

export async function testConnection(): Promise<void> {
  console.log('Testing Claude CLI connection...');
  console.log(`Default tier: ${defaultTier}`);
  console.log(`Model: ${getModelId(defaultTier)}`);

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
      `Tokens (est): ${response.usage.promptTokens} prompt + ${response.usage.completionTokens} completion = ${response.usage.totalTokens} total`
    );
    console.log('Claude CLI connection successful.');
  } catch (error) {
    console.error('Claude CLI connection failed:', error);
    process.exit(1);
  }
}
