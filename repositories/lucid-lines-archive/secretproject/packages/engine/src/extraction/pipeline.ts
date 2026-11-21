import { chatJSON, type GrokResponse } from '../api/claude-cli.js';
import { PHASE_PROMPTS, PHASE_ORDER, type PhaseName } from './prompts.js';
import { dedup } from './dedup.js';
import {
  WorldParamsSchema,
  CharacterSchema,
  LocationSchema,
  FactionSchema,
  PropSchema,
  NarrativeSchema,
  StructureNodeSchema,
  type WorldParams,
  type Character,
  type Location,
  type Faction,
  type Prop,
  type Narrative,
  type StructureNode,
} from '../types/entities.js';
import type { WorldBible } from '../types/index.js';
import { z } from 'zod';

export interface PipelineOptions {
  /** Which phases to run (default: all 7) */
  phases?: PhaseName[];
  /** Max tokens for API responses */
  maxTokens?: number;
  /** Callback after each phase completes */
  onPhaseComplete?: (phase: PhaseName, durationMs: number, usage: GrokResponse['usage']) => void;
}

interface PhaseAccumulator {
  worldParams?: WorldParams;
  locations: Location[];
  factions: Faction[];
  characters: Character[];
  props: Prop[];
  narratives: Narrative[];
  structure: StructureNode[];
  totalUsage: { promptTokens: number; completionTokens: number; totalTokens: number };
}

/**
 * Build a summary of all prior phase results for context injection.
 */
function buildPriorContext(acc: PhaseAccumulator): string {
  const parts: string[] = [];

  if (acc.worldParams) {
    parts.push(`WORLD PARAMETERS:\n${JSON.stringify(acc.worldParams, null, 2)}`);
  }
  if (acc.locations.length > 0) {
    const summary = acc.locations.map((l) => `- ${l.identity.name} (${l.identity.type}): ${l.significance}`);
    parts.push(`LOCATIONS:\n${summary.join('\n')}`);
  }
  if (acc.factions.length > 0) {
    const summary = acc.factions.map((f) => `- ${f.identity.name} (${f.identity.type}): ${f.goals.public}`);
    parts.push(`FACTIONS:\n${summary.join('\n')}`);
  }
  if (acc.characters.length > 0) {
    const summary = acc.characters.map((c) =>
      `- ${c.identity.name} (${c.identity.role}, ${c.identity.species ?? 'Human'}): ${c.psychology.personality}`
    );
    parts.push(`CHARACTERS:\n${summary.join('\n')}`);
  }
  if (acc.props.length > 0) {
    const summary = acc.props.map((p) => `- ${p.identity.name} (${p.identity.type}): ${p.significance}`);
    parts.push(`PROPS:\n${summary.join('\n')}`);
  }
  if (acc.narratives.length > 0) {
    const summary = acc.narratives.map((n) => `- ${n.name} (${n.type}): ${n.description}`);
    parts.push(`NARRATIVES:\n${summary.join('\n')}`);
  }

  return parts.join('\n\n');
}

/**
 * Validate and parse extracted data for a phase.
 */
/**
 * Extract the array of entities from raw API output, trying common key patterns.
 */
function extractArray(raw: unknown, ...keys: string[]): unknown[] {
  if (Array.isArray(raw)) return raw;
  if (raw && typeof raw === 'object') {
    const obj = raw as Record<string, unknown>;
    for (const key of keys) {
      if (Array.isArray(obj[key])) return obj[key] as unknown[];
    }
    // Try first array-valued key
    for (const val of Object.values(obj)) {
      if (Array.isArray(val)) return val;
    }
  }
  return [];
}

/**
 * Validate phase output. Uses lenient parsing — accepts raw data on failure.
 * Filters out non-object entries from arrays (malformed model output).
 */
function validatePhase(phase: PhaseName, raw: unknown): unknown {
  if (phase === 'world-params') {
    // World params is a single object, not an array
    try {
      return WorldParamsSchema.passthrough().parse(raw);
    } catch (err) {
      console.warn(`  Zod validation warning for ${phase}:`,
        err instanceof z.ZodError ? err.issues.slice(0, 5).map(i => `${i.path.join('.')}: ${i.message}`).join(', ') : err);
      return raw; // raw world params still useful even without strict validation
    }
  }

  // For array phases, extract the array and filter to valid objects only
  const keyMap: Record<string, string[]> = {
    'locations': ['locations'],
    'factions': ['factions'],
    'characters': ['characters'],
    'props': ['props'],
    'narratives': ['narratives'],
    'structure': ['structure'],
  };

  const arr = extractArray(raw, ...(keyMap[phase] ?? [phase]));
  // Filter: only keep actual objects (skip strings, nulls, numbers from malformed output)
  const objects = arr.filter((item): item is Record<string, unknown> =>
    item !== null && typeof item === 'object' && !Array.isArray(item)
  );

  if (objects.length < arr.length) {
    console.warn(`  Filtered ${arr.length - objects.length} non-object entries from ${phase} output`);
  }

  return objects;
}

/**
 * Run the 7-phase trickle-down extraction pipeline.
 *
 * Each phase receives:
 * 1. The script text
 * 2. All prior phase outputs as bounding context
 *
 * Order: World Params → Locations → Factions → Characters → Props → Narratives → Structure
 */
export async function runPipeline(
  scriptText: string,
  projectName: string,
  sourceFile: string,
  options: PipelineOptions = {}
): Promise<WorldBible> {
  const phases = options.phases ?? PHASE_ORDER;
  const maxTokens = options.maxTokens ?? 32768;

  const acc: PhaseAccumulator = {
    locations: [],
    factions: [],
    characters: [],
    props: [],
    narratives: [],
    structure: [],
    totalUsage: { promptTokens: 0, completionTokens: 0, totalTokens: 0 },
  };

  for (const phase of phases) {
    const phaseConfig = PHASE_PROMPTS[phase];
    const priorContext = buildPriorContext(acc);

    console.log(`\n  Phase: ${phase}...`);
    const start = Date.now();

    const userPrompt = phase === 'world-params'
      ? (phaseConfig.user as (s: string) => string)(scriptText)
      : (phaseConfig.user as (s: string, c: string) => string)(scriptText, priorContext);

    const { data, usage } = await chatJSON<unknown>(
      phaseConfig.system,
      userPrompt,
      { maxTokens, temperature: 0.2 }
    );

    const durationMs = Date.now() - start;

    // Accumulate usage
    acc.totalUsage.promptTokens += usage.promptTokens;
    acc.totalUsage.completionTokens += usage.completionTokens;
    acc.totalUsage.totalTokens += usage.totalTokens;

    // Validate and store
    const validated = validatePhase(phase, data);

    switch (phase) {
      case 'world-params':
        acc.worldParams = validated as WorldParams;
        break;
      case 'locations':
        acc.locations = dedup(validated as Location[]);
        break;
      case 'factions':
        acc.factions = dedup(validated as Faction[]);
        break;
      case 'characters':
        acc.characters = dedup(validated as Character[]);
        break;
      case 'props':
        acc.props = dedup(validated as Prop[]);
        break;
      case 'narratives':
        acc.narratives = dedup(validated as Narrative[]);
        break;
      case 'structure':
        acc.structure = validated as StructureNode[];
        break;
    }

    const entityCount = phase === 'world-params' ? 1 : (validated as unknown[]).length;
    console.log(`  Done: ${entityCount} entities | ${usage.totalTokens} tokens | ${(durationMs / 1000).toFixed(1)}s`);

    options.onPhaseComplete?.(phase, durationMs, usage);
  }

  return {
    projectName,
    sourceFile,
    extractedAt: new Date().toISOString(),
    worldParams: acc.worldParams!,
    locations: acc.locations,
    factions: acc.factions,
    characters: acc.characters,
    props: acc.props,
    narratives: acc.narratives,
    structure: acc.structure,
    totalUsage: {
      ...acc.totalUsage,
      totalCost: estimateCost(acc.totalUsage),
    },
  };
}

/**
 * Rough cost estimate for Grok 4-1-Fast.
 * Pricing: ~$0.03/1K input, ~$0.10/1K output (approximate)
 */
function estimateCost(usage: { promptTokens: number; completionTokens: number }): number {
  return (usage.promptTokens / 1000) * 0.03 + (usage.completionTokens / 1000) * 0.10;
}
