/**
 * Local LLM — Qwen 0.5B ONNX Wrapper
 * ====================================
 * Embedded local inference via @huggingface/transformers.
 * No Ollama, no external servers — runs ONNX in-process.
 *
 * Mirrors the grok.ts API shape:
 *   localChat()     ↔ chat()
 *   localChatJSON() ↔ chatJSON()
 *   localClassify() — bonus (zero-shot prompt pattern)
 *
 * Constraints:
 *   - Singleton pipeline (one ONNX session at a time)
 *   - Serialized access via promise queue
 *   - q4 quantized (~500MB download, ~2GB runtime)
 *   - CPU inference: 20-40 tok/sec on modern hardware
 */

import type { TextGenerationPipeline } from '@huggingface/transformers';

// ─── Constants ─────────────────────────────────────────────

const DEFAULT_MODEL_ID = 'onnx-community/Qwen2.5-0.5B-Instruct';
const DEFAULT_DTYPE = 'q4' as const;

/** Supported quantization types */
type DType = 'q4' | 'q8' | 'fp16' | 'fp32' | 'auto';
const DEFAULT_MAX_NEW_TOKENS = 256;
const DEFAULT_TEMPERATURE = 0.3;

// ─── Types ─────────────────────────────────────────────────

export interface ChatMessage {
  role: 'system' | 'user' | 'assistant';
  content: string;
}

export interface LocalChatOptions {
  maxNewTokens?: number;
  temperature?: number;
  doSample?: boolean;
  repetitionPenalty?: number;
  topP?: number;
}

export interface LocalResponse {
  content: string;
  tokensGenerated: number;
  durationMs: number;
}

export interface ModelOptions {
  modelId?: string;
  cacheDir?: string;
  dtype?: DType;
  /** Progress callback during model download */
  onProgress?: (progress: ProgressInfo) => void;
}

export interface ProgressInfo {
  status: string;
  file?: string;
  progress?: number;
  loaded?: number;
  total?: number;
}

export interface ModelInfo {
  modelId: string;
  status: 'not-loaded' | 'loading' | 'ready' | 'error';
  dtype: string;
  cachePath: string;
  error?: string;
}

// ─── Singleton State ───────────────────────────────────────

let pipeline: TextGenerationPipeline | null = null;
let modelInfo: ModelInfo = {
  modelId: DEFAULT_MODEL_ID,
  status: 'not-loaded',
  dtype: DEFAULT_DTYPE,
  cachePath: '',
};

/** Promise queue for serialized access */
let inferenceQueue: Promise<unknown> = Promise.resolve();

// ─── Model Lifecycle ───────────────────────────────────────

/**
 * Initialize the Qwen 0.5B model.
 * Downloads on first run (~500MB), cached for subsequent runs.
 */
export async function initModel(options: ModelOptions = {}): Promise<void> {
  if (pipeline) {
    console.log('  Model already loaded.');
    return;
  }

  const {
    modelId = DEFAULT_MODEL_ID,
    dtype = DEFAULT_DTYPE,
    onProgress,
  } = options;

  const cacheDir = options.cacheDir || getCacheDir();

  modelInfo = {
    modelId,
    status: 'loading',
    dtype,
    cachePath: cacheDir,
  };

  try {
    // Dynamic import to avoid loading ONNX runtime at module level
    const { pipeline: createPipeline, env } = await import('@huggingface/transformers');

    // Configure cache directory
    env.cacheDir = cacheDir;
    // Disable remote model check when cached (faster startup)
    env.allowLocalModels = true;

    console.log(`  Model: ${modelId}`);
    console.log(`  Quantization: ${dtype}`);
    console.log(`  Cache: ${cacheDir}`);

    // Create text generation pipeline
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const pipelineOptions: Record<string, any> = {
      dtype: dtype as string,
      device: 'cpu',
    };
    if (onProgress) {
      pipelineOptions.progress_callback = (progress: Record<string, unknown>) => {
        onProgress({
          status: (progress.status as string) ?? 'unknown',
          file: progress.file as string | undefined,
          progress: progress.progress as number | undefined,
          loaded: progress.loaded as number | undefined,
          total: progress.total as number | undefined,
        });
      };
    }
    // Use 'any' cast to bypass overly complex union type in transformers.js typings
    pipeline = (await (createPipeline as Function)(
      'text-generation',
      modelId,
      pipelineOptions
    )) as TextGenerationPipeline;

    modelInfo.status = 'ready';
    console.log('  Model loaded successfully.');
  } catch (error) {
    modelInfo.status = 'error';
    modelInfo.error = error instanceof Error ? error.message : String(error);
    throw new Error(`Failed to load model ${modelId}: ${modelInfo.error}`);
  }
}

/**
 * Check if the model is loaded and ready.
 */
export function isModelReady(): boolean {
  return pipeline !== null && modelInfo.status === 'ready';
}

/**
 * Get current model info.
 */
export function getModelInfo(): ModelInfo {
  return { ...modelInfo };
}

/**
 * Dispose the model and free memory.
 */
export async function disposeModel(): Promise<void> {
  if (pipeline) {
    // Wait for any pending inference to complete
    await inferenceQueue;

    try {
      // Dispose the pipeline if it has a dispose method
      if ('dispose' in pipeline && typeof pipeline.dispose === 'function') {
        await pipeline.dispose();
      }
    } catch {
      // Ignore disposal errors
    }

    pipeline = null;
    modelInfo.status = 'not-loaded';

    // Hint GC
    if (typeof global.gc === 'function') {
      global.gc();
    }
  }
}

// ─── Inference Functions ───────────────────────────────────

/**
 * Send chat messages to the local Qwen model.
 * Access is serialized — concurrent calls queue automatically.
 */
export async function localChat(
  messages: ChatMessage[],
  options: LocalChatOptions = {}
): Promise<LocalResponse> {
  if (!pipeline) {
    throw new Error('Model not loaded. Call initModel() first.');
  }

  const {
    maxNewTokens = DEFAULT_MAX_NEW_TOKENS,
    temperature = DEFAULT_TEMPERATURE,
    doSample = temperature > 0,
    repetitionPenalty = 1.1,
    topP = 0.9,
  } = options;

  // Enqueue this inference call (serialized access)
  const result = new Promise<LocalResponse>((resolve, reject) => {
    inferenceQueue = inferenceQueue.then(async () => {
      try {
        const start = Date.now();

        // The transformers.js pipeline supports chat message format directly
        const output = await pipeline!(messages as unknown as string, {
          max_new_tokens: maxNewTokens,
          temperature: doSample ? temperature : undefined,
          do_sample: doSample,
          repetition_penalty: repetitionPenalty,
          top_p: doSample ? topP : undefined,
          return_full_text: false,
        });

        const durationMs = Date.now() - start;

        // Extract generated text from pipeline output
        let content = '';
        if (Array.isArray(output) && output.length > 0) {
          const first = output[0];
          if (typeof first === 'object' && first !== null) {
            if ('generated_text' in first) {
              const generated = first.generated_text;
              if (typeof generated === 'string') {
                content = generated;
              } else if (Array.isArray(generated)) {
                // Chat format returns array of messages
                const lastMsg = generated[generated.length - 1];
                if (typeof lastMsg === 'object' && lastMsg !== null && 'content' in lastMsg) {
                  content = String(lastMsg.content);
                }
              }
            }
          }
        }

        content = content.trim();

        // Rough token estimate: ~4 chars per token for English
        const tokensGenerated = Math.ceil(content.length / 4);

        resolve({ content, tokensGenerated, durationMs });
      } catch (error) {
        reject(error);
      }
    });
  });

  return result;
}

/**
 * Send a system + user prompt and get back parsed JSON.
 * Includes JSON repair for malformed model output.
 */
export async function localChatJSON<T>(
  systemPrompt: string,
  userPrompt: string,
  options: LocalChatOptions = {}
): Promise<{ data: T; durationMs: number }> {
  // Append JSON instruction to system prompt
  const jsonSystemPrompt = systemPrompt +
    '\n\nIMPORTANT: Respond with ONLY valid JSON. No markdown, no explanation, no code fences.';

  const response = await localChat(
    [
      { role: 'system', content: jsonSystemPrompt },
      { role: 'user', content: userPrompt },
    ],
    { ...options, maxNewTokens: options.maxNewTokens ?? 512 }
  );

  try {
    const data = JSON.parse(response.content) as T;
    return { data, durationMs: response.durationMs };
  } catch {
    // Try repairing the JSON
    try {
      const repaired = repairJSON(response.content);
      const data = JSON.parse(repaired) as T;
      return { data, durationMs: response.durationMs };
    } catch {
      throw new Error(
        `Failed to parse JSON from local model. Raw output: ${response.content.slice(0, 300)}...`
      );
    }
  }
}

/**
 * Classify text into one of the given labels.
 * Uses a prompt pattern (not a separate classification pipeline).
 */
export async function localClassify(
  text: string,
  labels: string[]
): Promise<{ label: string; confidence: number; durationMs: number }> {
  const labelList = labels.join(', ');

  const response = await localChat(
    [
      {
        role: 'system',
        content: `You are a text classifier. Classify the given text into exactly ONE of these categories: ${labelList}. Respond with ONLY the category name, nothing else.`,
      },
      {
        role: 'user',
        content: text,
      },
    ],
    { maxNewTokens: 32, temperature: 0.1 }
  );

  // Find which label best matches the response
  const responseLower = response.content.toLowerCase().trim();
  let bestLabel = labels[0];
  let bestScore = 0;

  for (const label of labels) {
    if (responseLower === label.toLowerCase()) {
      bestLabel = label;
      bestScore = 1.0;
      break;
    }
    if (responseLower.includes(label.toLowerCase())) {
      const score = label.length / response.content.length;
      if (score > bestScore) {
        bestLabel = label;
        bestScore = Math.min(0.9, score);
      }
    }
  }

  // If no match found, default to first label with low confidence
  if (bestScore === 0) {
    bestLabel = labels[0];
    bestScore = 0.3;
  }

  return {
    label: bestLabel,
    confidence: bestScore,
    durationMs: response.durationMs,
  };
}

// ─── JSON Repair ───────────────────────────────────────────

/**
 * Attempt to repair truncated or malformed JSON.
 * Mirrors the repairJSON logic from grok.ts.
 */
function repairJSON(raw: string): string {
  let s = raw.trim();

  // Strip markdown code fences if present
  if (s.startsWith('```')) {
    s = s.replace(/^```(?:json)?\n?/, '').replace(/\n?```$/, '');
  }

  // Try to find the first { or [ as the JSON start
  const firstBrace = s.indexOf('{');
  const firstBracket = s.indexOf('[');
  if (firstBrace === -1 && firstBracket === -1) {
    throw new Error('No JSON structure found');
  }
  const jsonStart = (firstBrace === -1) ? firstBracket
    : (firstBracket === -1) ? firstBrace
    : Math.min(firstBrace, firstBracket);
  s = s.slice(jsonStart);

  // Count brackets and braces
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

  if (inString) s += '"';
  while (brackets > 0) { s += ']'; brackets--; }
  while (braces > 0) { s += '}'; braces--; }

  // Fix trailing commas
  s = s.replace(/,\s*([}\]])/g, '$1');

  return s;
}

// ─── Utility ───────────────────────────────────────────────

/**
 * Get default cache directory.
 */
function getCacheDir(): string {
  return process.env.LUCIDLINES_MODEL_CACHE || '.cache/models';
}
