import { chatJSON } from '../../api/grok.js';

export type VerifiableEntityType = 'character' | 'location' | 'faction' | 'prop' | 'world';

export interface EntityVerificationSeed {
  name: string;
  entityType: VerifiableEntityType;
  mentionCount: number;
  confidence: number;
  aliases: string[];
}

export interface EntityVerificationDecision {
  name: string;
  valid: boolean;
  correctedType: VerifiableEntityType | 'noise';
  confidence: number;
  reasoning: string;
  sampledMentions: number;
}

const SYSTEM_PROMPT = `You validate candidate narrative entities for a fiction extraction pipeline.

You will be given:
- candidate name
- current guessed type
- mention count
- up to 10 short local mention windows

Your job:
1. decide whether the candidate is a real recurring entity or just extraction noise
2. if valid, assign the best type from: character, location, faction, prop, world
3. if invalid, return correctedType = noise

Rules:
- Reject single capitalized words that are just time words, adverbs, transitions, headers, emphasis, or generic prose fragments.
- Reject words that only act like grammar or narration fragments.
- Keep names that clearly behave like people, places, organizations/groups, or repeated concrete objects.
- "faction" means a named organization, group, coalition, guild, company, government, or species-level collective.
- "world" should be rare; use it only for setting-wide entities, not normal places or factions.
- Judge only from the evidence windows provided.

Return JSON only:
{
  "valid": boolean,
  "correctedType": "character" | "location" | "faction" | "prop" | "world" | "noise",
  "confidence": number,
  "reasoning": string
}`;

interface TokenSpan {
  text: string;
  start: number;
  end: number;
}

interface MentionSample {
  offset: number;
  length: number;
}

function hashString(input: string): number {
  let hash = 2166136261;
  for (let i = 0; i < input.length; i += 1) {
    hash ^= input.charCodeAt(i);
    hash = Math.imul(hash, 16777619);
  }
  return hash >>> 0;
}

function mulberry32(seed: number): () => number {
  let state = seed >>> 0;
  return () => {
    state += 0x6D2B79F5;
    let t = state;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function tokenizeWithOffsets(text: string): TokenSpan[] {
  const matches = [...text.matchAll(/\S+/g)];
  return matches.map((match) => ({
    text: match[0],
    start: match.index ?? 0,
    end: (match.index ?? 0) + match[0].length,
  }));
}

function findMentionOffsets(text: string, needle: string): number[] {
  if (!needle.trim()) return [];
  const escaped = needle.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const pattern = new RegExp(`(^|[^a-z0-9])(${escaped})(?=$|[^a-z0-9])`, 'gi');
  const offsets: number[] = [];

  for (const match of text.matchAll(pattern)) {
    const matchIndex = match.index ?? 0;
    const boundary = match[1] ?? '';
    offsets.push(matchIndex + boundary.length);
  }

  return offsets;
}

function findTokenIndex(spans: TokenSpan[], charOffset: number): number {
  let low = 0;
  let high = spans.length - 1;

  while (low <= high) {
    const mid = Math.floor((low + high) / 2);
    const span = spans[mid];
    if (charOffset < span.start) {
      high = mid - 1;
    } else if (charOffset >= span.end) {
      low = mid + 1;
    } else {
      return mid;
    }
  }

  return Math.max(0, Math.min(spans.length - 1, low));
}

function chooseSampleOffsets(offsets: number[], maxSamples: number, seedKey: string): number[] {
  if (offsets.length <= maxSamples) return offsets;

  const rng = mulberry32(hashString(seedKey));
  const chosen = new Set<number>();
  while (chosen.size < maxSamples) {
    const idx = Math.floor(rng() * offsets.length);
    chosen.add(offsets[idx]);
  }

  return [...chosen].sort((a, b) => a - b);
}

export function buildEntityVerificationSamples(
  text: string,
  entityName: string,
  aliases: string[] = [],
  maxSamples: number = 10,
  windowTokens: number = 20,
): string[] {
  const tokenSpans = tokenizeWithOffsets(text);
  if (tokenSpans.length === 0) return [];

  const searchTerms = [...new Set([entityName, ...aliases].map((value) => value.trim()).filter(Boolean))];
  const mentionSamples = searchTerms
    .flatMap((term) => findMentionOffsets(text, term).map((offset) => ({ offset, length: term.length } satisfies MentionSample)))
    .filter((sample, index, all) => all.findIndex((other) => other.offset === sample.offset) === index)
    .sort((a, b) => a.offset - b.offset);
  const sampledOffsets = chooseSampleOffsets(mentionSamples.map((sample) => sample.offset), maxSamples, `${entityName}:${mentionSamples.length}`);
  const sampledMentions = sampledOffsets
    .map((offset) => mentionSamples.find((sample) => sample.offset === offset))
    .filter((sample): sample is MentionSample => Boolean(sample));

  return sampledMentions.map((mention) => {
    const startToken = findTokenIndex(tokenSpans, mention.offset);
    const endToken = findTokenIndex(tokenSpans, mention.offset + mention.length);
    const from = Math.max(0, startToken - windowTokens);
    const to = Math.min(tokenSpans.length, endToken + windowTokens + 1);
    return tokenSpans.slice(from, to).map((token) => token.text).join(' ');
  });
}

export async function verifyEntitiesWithGrok(
  text: string,
  seeds: EntityVerificationSeed[],
): Promise<EntityVerificationDecision[]> {
  const tasks = seeds.map(async (seed) => {
    const samples = buildEntityVerificationSamples(text, seed.name, seed.aliases, 10, 20);
    if (samples.length === 0) {
      return {
        name: seed.name,
        valid: true,
        correctedType: seed.entityType,
        confidence: Math.max(0.5, seed.confidence),
        reasoning: 'No local samples found; kept original type',
        sampledMentions: 0,
      } satisfies EntityVerificationDecision;
    }

    const userPrompt = [
      `Candidate: ${seed.name}`,
      `Current type: ${seed.entityType}`,
      `Mention count: ${seed.mentionCount}`,
      `Aliases: ${seed.aliases.length > 0 ? seed.aliases.join(', ') : '(none)'}`,
      '',
      'Evidence windows:',
      ...samples.map((sample, index) => `${index + 1}. ${sample}`),
    ].join('\n');

    const { data } = await chatJSON<{
      valid: boolean;
      correctedType: VerifiableEntityType | 'noise';
      confidence: number;
      reasoning: string;
    }>(SYSTEM_PROMPT, userPrompt, {
      temperature: 0.1,
      maxTokens: 300,
    });

    return {
      name: seed.name,
      valid: data.valid,
      correctedType: data.correctedType,
      confidence: data.confidence,
      reasoning: data.reasoning,
      sampledMentions: samples.length,
    } satisfies EntityVerificationDecision;
  });

  const settled = await Promise.allSettled(tasks);
  const decisions: EntityVerificationDecision[] = [];

  settled.forEach((result, index) => {
    if (result.status === 'fulfilled') {
      decisions.push(result.value);
      return;
    }

    const seed = seeds[index];
    decisions.push({
      name: seed.name,
      valid: true,
      correctedType: seed.entityType,
      confidence: seed.confidence,
      reasoning: `Verifier fallback: ${result.reason instanceof Error ? result.reason.message : 'Unknown error'}`,
      sampledMentions: 0,
    });
  });

  return decisions;
}
