/**
 * Grok Entity Consensus — 3-parallel LLM extraction with 2/3 voting.
 *
 * Modeled after project-greenlight's ingestion.py consensus pattern.
 *
 * Fires 3 independent Grok calls with the same prompt, parses each
 * response into entity lists, then keeps only entities whose names
 * appear in at least 2 of the 3 reports. This filters hallucinated
 * entities while retaining high-recall on real ones.
 *
 * Output feeds directly into the resolve pipeline / graph builder.
 */

import { chatJSON } from '../../api/grok.js';
import type { PipelineLogger } from '../../lib/pipeline-logger.js';

// ─── Types ───────────────────────────────────────────────────────────────────

export interface ConsensusEntity {
  name: string;
  entityType: 'character' | 'location' | 'faction' | 'prop';
  /** How many of the 3 reports included this entity (2 or 3). */
  votes: number;
  /** Role / description hint from the first agreeing report. */
  hint?: string;
}

interface GrokEntityReport {
  characters: Array<{ name: string; role?: string }>;
  locations: Array<{ name: string; type?: string }>;
  factions: Array<{ name: string }>;
  props: Array<{ name: string; significance?: string }>;
}

// ─── Prompt ──────────────────────────────────────────────────────────────────

const SYSTEM_PROMPT = `You are an expert script analyst. Extract ALL named entities from the provided script excerpt.

Rules:
- Characters: Named people/beings who speak, act, or are referenced by name. Include aliases.
- Locations: Named places (cities, buildings, rooms, planets, regions).
- Factions: Named organizations, companies, groups, armies, guilds.
- Props: Named significant objects (weapons, vehicles, artifacts, documents).

IMPORTANT:
- Only include entities that are EXPLICITLY named in the text.
- Do NOT infer or hallucinate entities that aren't mentioned.
- Do NOT include pronouns, generic descriptors ("the man"), or common nouns.
- Character names should use their most complete form (e.g. "Dr. Watanabe" not just "Watanabe").

Output valid JSON with this exact structure:
{
  "characters": [{"name": "...", "role": "protagonist|antagonist|supporting|mentioned"}],
  "locations": [{"name": "...", "type": "interior|exterior|region|celestial"}],
  "factions": [{"name": "..."}],
  "props": [{"name": "...", "significance": "plot|character|atmospheric"}]
}`;

// ─── Consensus Logic ─────────────────────────────────────────────────────────

/** Normalize a name for voting comparison. */
function normalizeForVote(name: string): string {
  return name.toLowerCase().trim().replace(/\s+/g, ' ');
}

/**
 * Run 3 parallel Grok extractions and return entities with >= 2/3 consensus.
 *
 * @param scriptText - The script text (will be truncated to ~8K chars for prompt budget)
 * @param logger     - Pipeline logger for progress tracking
 * @returns Array of consensus entities
 */
export async function extractEntitiesConsensus(
  scriptText: string,
  logger: PipelineLogger,
): Promise<ConsensusEntity[]> {
  // Truncate script to fit prompt budget (~8K chars keeps us under token limits)
  const excerpt = scriptText.length > 8000
    ? scriptText.slice(0, 4000) + '\n\n[...middle truncated...]\n\n' + scriptText.slice(-4000)
    : scriptText;

  const userPrompt = `Extract all named entities from this script:\n\n${excerpt}`;

  logger.info('grok_consensus', 'Launching 3 parallel Grok entity extractions');

  // Fire 3 calls in parallel
  const results = await Promise.allSettled([
    chatJSON<GrokEntityReport>(SYSTEM_PROMPT, userPrompt, { temperature: 0.4, maxTokens: 4096 }),
    chatJSON<GrokEntityReport>(SYSTEM_PROMPT, userPrompt, { temperature: 0.5, maxTokens: 4096 }),
    chatJSON<GrokEntityReport>(SYSTEM_PROMPT, userPrompt, { temperature: 0.6, maxTokens: 4096 }),
  ]);

  // Collect parsed reports
  const reports: GrokEntityReport[] = [];
  let totalTokens = 0;

  for (let i = 0; i < results.length; i++) {
    const r = results[i];
    if (r.status === 'fulfilled') {
      reports.push(r.value.data);
      totalTokens += r.value.usage.totalTokens;
      logger.debug('grok_consensus', `Report ${i + 1} succeeded`, {
        characters: r.value.data.characters?.length ?? 0,
        locations: r.value.data.locations?.length ?? 0,
        factions: r.value.data.factions?.length ?? 0,
        props: r.value.data.props?.length ?? 0,
      });
    } else {
      logger.warn('grok_consensus', `Report ${i + 1} failed: ${r.reason}`);
    }
  }

  logger.info('grok_consensus', `${reports.length}/3 reports returned`, { totalTokens });

  // Need at least 2 reports for consensus
  if (reports.length < 2) {
    logger.warn('grok_consensus', 'Insufficient reports for consensus — falling back to empty');
    return [];
  }

  // ── Vote counting ────────────────────────────────────────────────────────

  // Track: normalized_name → { votes, entityType, firstEntry }
  type VoteEntry = {
    votes: number;
    entityType: ConsensusEntity['entityType'];
    name: string;       // original casing from first occurrence
    hint?: string;
  };

  const voteMap = new Map<string, VoteEntry>();

  function tally(
    report: GrokEntityReport,
    entityType: ConsensusEntity['entityType'],
    items: Array<{ name: string; role?: string; type?: string; significance?: string }> | undefined,
  ) {
    if (!items) return;
    for (const item of items) {
      if (!item.name || item.name.trim().length < 2) continue;
      const key = `${entityType}::${normalizeForVote(item.name)}`;
      const existing = voteMap.get(key);
      if (existing) {
        existing.votes++;
      } else {
        voteMap.set(key, {
          votes: 1,
          entityType,
          name: item.name.trim(),
          hint: item.role ?? item.type ?? item.significance,
        });
      }
    }
  }

  for (const report of reports) {
    tally(report, 'character', report.characters);
    tally(report, 'location', report.locations);
    tally(report, 'faction', report.factions);
    tally(report, 'prop', report.props);
  }

  // ── Filter: keep only 2/3 consensus ──────────────────────────────────────

  const threshold = 2;
  const consensus: ConsensusEntity[] = [];

  for (const entry of voteMap.values()) {
    if (entry.votes >= threshold) {
      consensus.push({
        name: entry.name,
        entityType: entry.entityType,
        votes: entry.votes,
        hint: entry.hint,
      });
    }
  }

  // Sort by votes desc, then alphabetical
  consensus.sort((a, b) => b.votes - a.votes || a.name.localeCompare(b.name));

  logger.info('grok_consensus', 'Consensus complete', {
    totalCandidates: voteMap.size,
    consensusEntities: consensus.length,
    rejected: voteMap.size - consensus.length,
    entities: consensus.map(e => ({ name: e.name, type: e.entityType, votes: e.votes })),
  });

  return consensus;
}
