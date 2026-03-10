import { chat, type GrokResponse } from '../api/claude-cli.js';

/**
 * Estimate token count (~4 chars per token for English).
 */
function estimateTokens(text: string): number {
  return Math.ceil(text.length / 4);
}

/**
 * Truncate script to fit within a token budget, keeping the most relevant content.
 * For small scripts, returns as-is. For large scripts, takes beginning + end.
 */
function fitScript(scriptText: string, maxTokens = 16000): string {
  const est = estimateTokens(scriptText);
  if (est <= maxTokens) return scriptText;

  const maxChars = maxTokens * 4;
  const headChars = Math.floor(maxChars * 0.7);
  const tailChars = maxChars - headChars;
  return scriptText.slice(0, headChars) + '\n\n[...middle section omitted for brevity...]\n\n' + scriptText.slice(-tailChars);
}

/**
 * Extract a single field value from a script using one focused API call.
 * Returns a short text string — never truncates.
 */
export async function extractField(
  scriptText: string,
  field: string,
  instruction: string,
  priorContext?: string,
  maxTokens = 1024
): Promise<{ value: string; usage: GrokResponse['usage'] }> {
  const contextBlock = priorContext ? `\nCONTEXT FROM PRIOR EXTRACTION:\n${priorContext}\n` : '';
  const fitted = fitScript(scriptText);

  const response = await chat(
    [
      {
        role: 'system',
        content: `You are a story analyst. Extract the requested field from the script.
Return ONLY the field value as plain text. Be concise — 1-3 sentences or a comma-separated list.
If the information is not present in the script, return "N/A".
Do not include the field name, labels, or any JSON formatting.`,
      },
      {
        role: 'user',
        content: `${contextBlock}\nSCRIPT:\n${fitted}\n\n---\nExtract: ${field}\nInstruction: ${instruction}`,
      },
    ],
    { maxTokens, temperature: 0.1 }
  );

  return { value: response.content.trim(), usage: response.usage };
}

/**
 * Extract a list of entity names from a script.
 * Returns an array of names.
 */
export async function extractEntityList(
  scriptText: string,
  entityType: string,
  instruction: string,
  priorContext?: string
): Promise<{ names: string[]; usage: GrokResponse['usage'] }> {
  const contextBlock = priorContext ? `\nCONTEXT FROM PRIOR EXTRACTION:\n${priorContext}\n` : '';
  const fitted = fitScript(scriptText);

  const response = await chat(
    [
      {
        role: 'system',
        content: `You are a story analyst. List all ${entityType} found in this script.
Return ONLY a numbered list, one per line. Format: "1. Name"
Include every ${entityType} mentioned or clearly implied.
Do not include descriptions — just names.`,
      },
      {
        role: 'user',
        content: `${contextBlock}\nSCRIPT:\n${fitted}\n\n---\nList all ${entityType}. ${instruction}`,
      },
    ],
    { maxTokens: 1024, temperature: 0.1 }
  );

  const names = response.content
    .split('\n')
    .map((line) => line.replace(/^\d+\.\s*/, '').trim())
    .filter((name) => name && name !== 'N/A');

  return { names, usage: response.usage };
}

/**
 * Extract a specific field for a specific entity.
 * Uses world context instead of full script to minimize token usage.
 */
export async function extractEntityField(
  scriptText: string,
  entityType: string,
  entityName: string,
  field: string,
  instruction: string,
  priorContext?: string
): Promise<{ value: string; usage: GrokResponse['usage'] }> {
  const contextBlock = priorContext ? `\nWORLD CONTEXT:\n${priorContext}\n` : '';
  const fitted = fitScript(scriptText);

  const response = await chat(
    [
      {
        role: 'system',
        content: `You are a story analyst. Extract one specific field for one specific ${entityType}.
Return ONLY the field value as plain text. Be concise — 1-3 sentences or a comma-separated list.
If not present in the script, return "N/A".
No labels, no JSON, no field names — just the value.`,
      },
      {
        role: 'user',
        content: `${contextBlock}\nSCRIPT:\n${fitted}\n\n---\n${entityType}: "${entityName}"\nField: ${field}\nInstruction: ${instruction}`,
      },
    ],
    { maxTokens: 512, temperature: 0.1 }
  );

  return { value: response.content.trim(), usage: response.usage };
}

/**
 * Extract a specific field using EVIDENCE BLOCK instead of full script.
 * This is the optimized path — context grabs provide ~500-2K tokens
 * instead of 16K+ tokens of raw script.
 */
export async function extractFieldFromEvidence(
  evidenceBlock: string,
  entityType: string,
  entityName: string,
  field: string,
  instruction: string,
  worldContext?: string,
  maxTokens = 512
): Promise<{ value: string; usage: GrokResponse['usage'] }> {
  const contextBlock = worldContext ? `\nWORLD CONTEXT:\n${worldContext}\n` : '';

  const response = await chat(
    [
      {
        role: 'system',
        content: `You are a story analyst. You are given excerpts from a script showing mentions of a specific ${entityType}. Extract the requested field based on what the excerpts reveal.
Return ONLY the field value as plain text. Be concise — 1-3 sentences or a comma-separated list.
If not evident from the excerpts, return "N/A".
No labels, no JSON, no field names — just the value.`,
      },
      {
        role: 'user',
        content: `${contextBlock}\n${evidenceBlock}\n\n---\n${entityType}: "${entityName}"\nField: ${field}\nInstruction: ${instruction}`,
      },
    ],
    { maxTokens, temperature: 0.1 }
  );

  return { value: response.content.trim(), usage: response.usage };
}

/**
 * Run multiple extraction calls concurrently with a concurrency limit.
 */
export async function runConcurrent<T>(
  tasks: Array<() => Promise<T>>,
  concurrency = 5
): Promise<T[]> {
  const results: T[] = [];
  const executing = new Set<Promise<void>>();

  for (const task of tasks) {
    const p = task().then((result) => {
      results.push(result);
    });
    const wrapped = p.then(() => { executing.delete(wrapped); });
    executing.add(wrapped);

    if (executing.size >= concurrency) {
      await Promise.race(executing);
    }
  }

  await Promise.all(executing);
  return results;
}
