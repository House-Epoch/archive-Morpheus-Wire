/**
 * World Synthesis — 25-Field World Parameter Generation
 * =====================================================
 * Ported from Glyph Breadcrumb RAG: archived/poc/src/profile/world-synthesis.ts
 *
 * Uses available evidence to populate a 25-field world template:
 *   - Entity roster (from Discover/Resolve pipeline)
 *   - Graph centrality signals
 *   - Dialogue patterns
 *   - Story text excerpts at 0%, 40%, 75% positions
 *
 * Runs BEFORE entity enrichment — world_params fields provide context
 * for the wave-based profile prompts.
 *
 * All LLM calls fire concurrently for maximum speed.
 * Adapted to use Drizzle ORM + Grok chatJSON client.
 */

import type { NodePgDatabase } from 'drizzle-orm/node-postgres';
import { eq, desc, isNotNull, ne, asc } from 'drizzle-orm';
import { chat } from '../../api/grok.js';
import * as schema from '../../db/schema.js';

// ─── Types ─────────────────────────────────────────────────

export interface WorldSynthesisResult {
  fieldsPopulated: number;
  fieldsSkipped: number;
  totalFields: number;
  totalTokens: number;
  promptTokens: number;
  completionTokens: number;
  totalDurationMs: number;
  errors: string[];
}

// ─── Template Field Definitions ─────────────────────────────

interface WorldFieldDef {
  /** world_context column name (camelCase for Drizzle) */
  column: string;
  /** Display label */
  label: string;
  /** Prompt for LLM — what to produce */
  prompt: string;
  /** Which evidence category to use */
  evidenceKey: string;
}

/**
 * All 25 world parameter fields mapped to their synthesis prompts.
 * Grouped by category for readability.
 *
 * The existing world_context table in Lucid Lines has columns:
 *   era, culture, clothingNorms, architectureStyle, colorPalette,
 *   lightingStyle, mood, technologyLevel, technologyItems, infrastructure,
 *   biome, climate, floraDesc, naturalMood
 *
 * We map the 25 POC fields into these existing columns plus rawJson overflow.
 */
const WORLD_FIELDS: WorldFieldDef[] = [
  // Principles (stored in rawJson)
  { column: 'principles', label: 'Principles', prompt: 'Core rules/laws governing this world? Comma-separated short phrases.', evidenceKey: 'principles' },

  // Technology
  { column: 'technologyLevel', label: 'Tech Level', prompt: 'Technology level? e.g., "medieval", "near-future", "contemporary". Short phrase.', evidenceKey: 'technology' },
  { column: 'technologyItems', label: 'Notable Tech', prompt: 'Notable technologies or inventions mentioned? Comma-separated.', evidenceKey: 'technology' },

  // Customs & Appearance
  { column: 'clothingNorms', label: 'Clothing', prompt: 'Clothing styles mentioned or implied? Comma-separated.', evidenceKey: 'customs' },
  { column: 'traditions', label: 'Traditions', prompt: 'Cultural traditions or customs? Comma-separated short phrases.', evidenceKey: 'customs' },
  { column: 'socialNorms', label: 'Social Norms', prompt: 'Social behavior norms? Comma-separated.', evidenceKey: 'customs' },

  // Civics
  { column: 'governance', label: 'Governance', prompt: 'Political/governance system? Short phrase.', evidenceKey: 'civics' },
  { column: 'laws', label: 'Laws', prompt: 'Notable laws or rules? Comma-separated.', evidenceKey: 'civics' },
  { column: 'socialStructure', label: 'Social Structure', prompt: 'Social hierarchy? Short phrase.', evidenceKey: 'civics' },

  // Geography
  { column: 'biome', label: 'Geography', prompt: 'Overall geographic context? Short phrase.', evidenceKey: 'geography' },
  { column: 'regions', label: 'Regions', prompt: 'Named regions or areas? Comma-separated.', evidenceKey: 'geography' },
  { column: 'climate', label: 'Climate', prompt: 'Climate and weather? Short phrase.', evidenceKey: 'geography' },

  // Calendar
  { column: 'calendarSystem', label: 'Calendar', prompt: 'Timekeeping system? Short phrase.', evidenceKey: 'calendar' },
  { column: 'era', label: 'Current Period', prompt: 'When does the story take place? Short phrase.', evidenceKey: 'calendar' },

  // Conflict
  { column: 'centralConflict', label: 'Central Conflict', prompt: 'Central conflict? Short phrase.', evidenceKey: 'conflict' },
  { column: 'conflictFactions', label: 'Conflict Factions', prompt: 'Major sides in conflict? Comma-separated.', evidenceKey: 'conflict' },
  { column: 'conflictStakes', label: 'Conflict Stakes', prompt: 'What is at stake? Short phrase.', evidenceKey: 'conflict' },

  // Tone & Genre
  { column: 'genre', label: 'Genre', prompt: 'Genre? Comma-separated.', evidenceKey: 'tone' },
  { column: 'mood', label: 'Tone', prompt: 'Overall tone? Short phrase.', evidenceKey: 'tone' },
  { column: 'themes', label: 'Themes', prompt: 'Major themes? Comma-separated.', evidenceKey: 'tone' },

  // Physiology
  { column: 'species', label: 'Species', prompt: 'Species/races present? Comma-separated.', evidenceKey: 'physiology' },
  { column: 'speciesTraits', label: 'Species Traits', prompt: 'Distinctive species traits? Short phrase.', evidenceKey: 'physiology' },
  { column: 'agingRules', label: 'Aging Rules', prompt: 'How aging works? Short phrase.', evidenceKey: 'physiology' },
  { column: 'lifespans', label: 'Lifespans', prompt: 'Typical lifespans? Short phrase.', evidenceKey: 'physiology' },

  // History
  { column: 'historicalEvents', label: 'Historical Events', prompt: 'Key historical/backstory events? Comma-separated.', evidenceKey: 'history' },
];

// Columns that exist on the world_context Drizzle table
const DRIZZLE_COLUMNS = new Set([
  'era', 'culture', 'clothingNorms', 'architectureStyle', 'colorPalette',
  'lightingStyle', 'mood', 'technologyLevel', 'technologyItems', 'infrastructure',
  'biome', 'climate', 'floraDesc', 'naturalMood',
]);

// ─── Evidence Gathering ──────────────────────────────────────

interface EvidenceBundle {
  principles: string;
  technology: string;
  customs: string;
  civics: string;
  geography: string;
  calendar: string;
  conflict: string;
  tone: string;
  physiology: string;
  history: string;
}

/**
 * Gather evidence from available data at this pipeline stage.
 * Uses Drizzle ORM to query entities, and story text for excerpts.
 */
async function gatherEvidence(
  db: NodePgDatabase<typeof schema>,
  sourceId: string,
  scriptText: string,
  entityList: Array<{ name: string; entityType: string; mentionCount: number }>,
  graphSignals: Array<{ entityName: string; importance: number; community?: string; betweenness?: number }>,
): Promise<EvidenceBundle> {
  const bundle: EvidenceBundle = {
    principles: '',
    technology: '',
    customs: '',
    civics: '',
    geography: '',
    calendar: '',
    conflict: '',
    tone: '',
    physiology: '',
    history: '',
  };

  // Separate entities by type
  const characters = entityList.filter(e => e.entityType === 'character').map(e => e.name);
  const locations = entityList.filter(e => e.entityType === 'location').map(e => e.name);
  const factions = entityList.filter(e => e.entityType === 'faction').map(e => e.name);
  const props = entityList.filter(e => e.entityType === 'prop').map(e => e.name);

  // Top entities by importance
  const graphTop = [...graphSignals].sort((a, b) => b.importance - a.importance).slice(0, 20);

  // Community clusters
  const communities = new Map<string, string[]>();
  for (const s of graphSignals) {
    if (s.community && s.community !== 'none') {
      if (!communities.has(s.community)) communities.set(s.community, []);
      communities.get(s.community)!.push(s.entityName);
    }
  }

  // High-betweenness bridges
  const bridges = graphSignals
    .filter(s => s.betweenness && s.betweenness > 0.01)
    .sort((a, b) => (b.betweenness ?? 0) - (a.betweenness ?? 0))
    .slice(0, 5);

  // Extract story excerpts at strategic positions (0%, 40%, 75%)
  const scriptLen = scriptText.length;
  const openingSnippet = scriptText.slice(0, Math.min(2000, scriptLen));
  const midSnippet = scriptText.slice(
    Math.max(0, Math.floor(scriptLen * 0.4)),
    Math.min(scriptLen, Math.floor(scriptLen * 0.4) + 1500),
  );
  const climaxSnippet = scriptText.slice(
    Math.max(0, Math.floor(scriptLen * 0.75)),
    Math.min(scriptLen, Math.floor(scriptLen * 0.75) + 1500),
  );

  // ═══ Assemble evidence per category ═══

  // PRINCIPLES
  {
    const parts: string[] = [];
    if (graphTop.length > 0) {
      parts.push('Most important entities: ' + graphTop.slice(0, 10).map(g => {
        const ent = entityList.find(e => e.name === g.entityName);
        return `${g.entityName}(${ent?.entityType ?? '?'})`;
      }).join(', '));
    }
    if (factions.length > 0) parts.push('Factions: ' + factions.join(', '));
    parts.push(`Story opening:\n${openingSnippet.slice(0, 800)}`);
    bundle.principles = parts.join('\n') || 'No evidence';
  }

  // TECHNOLOGY
  {
    const parts: string[] = [];
    if (props.length > 0) parts.push('Named objects/props: ' + props.join(', '));
    parts.push(`Story excerpt:\n${openingSnippet.slice(0, 600)}`);
    bundle.technology = parts.join('\n') || 'No evidence';
  }

  // CUSTOMS
  {
    const parts: string[] = [];
    parts.push(`Story excerpt:\n${midSnippet.slice(0, 600)}`);
    bundle.customs = parts.join('\n') || 'No evidence';
  }

  // CIVICS
  {
    const parts: string[] = [];
    if (factions.length > 0) parts.push('Factions: ' + factions.join(', '));
    if (graphTop.length > 0) {
      parts.push('Power ranking: ' + graphTop.slice(0, 8).map(g => g.entityName).join(', '));
    }
    let cIdx = 1;
    for (const [, members] of communities) {
      if (members.length > 1) {
        parts.push(`Cluster ${cIdx}: ${members.slice(0, 6).join(', ')}`);
        cIdx++;
      }
    }
    parts.push(`Story excerpt:\n${openingSnippet.slice(0, 500)}`);
    bundle.civics = parts.join('\n') || 'No evidence';
  }

  // GEOGRAPHY
  {
    const parts: string[] = [];
    if (locations.length > 0) parts.push('Locations: ' + locations.join(', '));
    parts.push(`Story excerpt:\n${openingSnippet.slice(0, 500)}`);
    bundle.geography = parts.join('\n') || 'No evidence';
  }

  // CALENDAR
  {
    const parts: string[] = [];
    parts.push(`Story opening:\n${openingSnippet.slice(0, 400)}`);
    bundle.calendar = parts.join('\n') || 'No evidence';
  }

  // CONFLICT
  {
    const parts: string[] = [];
    if (bridges.length > 0) {
      parts.push('Conflict bridges: ' + bridges.map(b => `${b.entityName}(${(b.betweenness ?? 0).toFixed(3)})`).join(', '));
    }
    if (factions.length > 0) parts.push('Factions: ' + factions.join(', '));
    if (graphTop.length > 0) {
      const topChars = graphTop
        .filter(g => entityList.find(e => e.name === g.entityName)?.entityType === 'character')
        .slice(0, 5).map(g => g.entityName);
      if (topChars.length > 0) parts.push('Central characters: ' + topChars.join(', '));
    }
    parts.push(`Story climax excerpt:\n${climaxSnippet.slice(0, 600)}`);
    bundle.conflict = parts.join('\n') || 'No evidence';
  }

  // TONE
  {
    const parts: string[] = [];
    parts.push(`Story excerpt:\n${openingSnippet.slice(0, 600)}`);
    parts.push(`Mid-story excerpt:\n${midSnippet.slice(0, 400)}`);
    bundle.tone = parts.join('\n') || 'No evidence';
  }

  // PHYSIOLOGY
  {
    const parts: string[] = [];
    if (characters.length > 0) parts.push('Characters: ' + characters.slice(0, 15).join(', '));
    parts.push(`Story excerpt:\n${openingSnippet.slice(0, 500)}`);
    bundle.physiology = parts.join('\n') || 'No evidence';
  }

  // HISTORY
  {
    const parts: string[] = [];
    parts.push(`Story opening:\n${openingSnippet.slice(0, 400)}`);
    parts.push(`Story climax:\n${climaxSnippet.slice(0, 400)}`);
    bundle.history = parts.join('\n') || 'No evidence';
  }

  return bundle;
}

// ─── Clean Output ────────────────────────────────────────────

function cleanLabel(raw: string): string {
  let text = raw.trim();

  // Strip preamble
  text = text.replace(/^(Based on[^:]*:\s*)/i, '');
  text = text.replace(/^(According to[^:]*:\s*)/i, '');
  text = text.replace(/^(The [^:]*:\s*)/i, '');
  text = text.replace(/^(Answer:\s*)/i, '');
  text = text.replace(/^(Here[^:]*:\s*)/i, '');

  // Strip quotes
  if (text.startsWith('"') && text.endsWith('"')) text = text.slice(1, -1);
  if (text.startsWith("'") && text.endsWith("'")) text = text.slice(1, -1);

  // Strip markdown
  text = text.replace(/\*\*/g, '').replace(/\*/g, '');
  text = text.replace(/^#+\s*/, '');
  text = text.replace(/^\d+\.\s*/, '');
  text = text.replace(/^[-\u2022]\s*/, '');

  // First line only
  text = text.split('\n')[0].trim();

  // Remove trailing punctuation
  text = text.replace(/[,;:\s]+$/, '');

  // Strip "unknown" responses
  if (/^(unknown|not evident|not described|none|n\/a)$/i.test(text)) {
    text = 'not yet inferred';
  }

  return text || 'not yet inferred';
}

// ─── Main Pipeline ───────────────────────────────────────────

/**
 * Run World Synthesis.
 * Populates world context using graph evidence + story text.
 * Must run AFTER entity discovery and BEFORE entity enrichment.
 *
 * @param db - Drizzle ORM database instance
 * @param sourceId - UUID of the source being processed
 * @param scriptText - Raw story text for direct evidence extraction
 * @param entities - Entity roster from discovery pipeline
 * @param graphSignals - Graph centrality signals (pagerank, community, betweenness)
 */
export async function runWorldSynthesis(
  db: NodePgDatabase<typeof schema>,
  sourceId: string,
  scriptText: string,
  entities: Array<{ name: string; entityType: string; mentionCount: number }>,
  graphSignals: Array<{ entityName: string; importance: number; community?: string; betweenness?: number }>,
  options: { temperature?: number } = {},
): Promise<WorldSynthesisResult> {
  const { temperature = 0.2 } = options;
  const startTime = Date.now();

  console.log(`\n${'='.repeat(60)}`);
  console.log('WORLD SYNTHESIS -- Populate world_context Template');
  console.log(`${'='.repeat(60)}\n`);

  const result: WorldSynthesisResult = {
    fieldsPopulated: 0,
    fieldsSkipped: 0,
    totalFields: WORLD_FIELDS.length,
    totalTokens: 0,
    promptTokens: 0,
    completionTokens: 0,
    totalDurationMs: 0,
    errors: [],
  };

  // ─── Load existing world_context row (if any) ───────────

  const existingRows = await db
    .select()
    .from(schema.worldContext)
    .where(eq(schema.worldContext.sourceId, sourceId))
    .limit(1);

  let existingRow = existingRows[0] ?? null;
  const existingRawJson = (existingRow?.rawJson as Record<string, string> | null) ?? {};

  // Determine which fields need filling
  const emptyFields: WorldFieldDef[] = [];
  const populatedFields: string[] = [];

  for (const field of WORLD_FIELDS) {
    let currentValue: string | null = null;

    if (DRIZZLE_COLUMNS.has(field.column) && existingRow) {
      currentValue = (existingRow as any)[field.column] as string | null;
    } else {
      currentValue = existingRawJson[field.column] ?? null;
    }

    if (currentValue && currentValue.trim().length > 0) {
      populatedFields.push(field.column);
      result.fieldsSkipped++;
    } else {
      emptyFields.push(field);
    }
  }

  console.log('  [1/3] Template scan:');
  console.log(`    Already populated: ${populatedFields.length} fields`);
  if (populatedFields.length > 0) {
    console.log(`      ${populatedFields.join(', ')}`);
  }
  console.log(`    Need filling: ${emptyFields.length} fields`);
  if (emptyFields.length === 0) {
    console.log('\n  All fields already populated. Nothing to do.');
    result.totalDurationMs = Date.now() - startTime;
    return result;
  }
  console.log();

  // ─── Gather evidence ──────────────────────────────────────

  console.log('  [2/3] Gathering evidence (entities + story text)...');
  const evidence = await gatherEvidence(db, sourceId, scriptText, entities, graphSignals);
  console.log();

  // ─── Build entity roster for system prompt context ────────

  const entitySummaryParts: string[] = [];
  const charList = entities.filter(e => e.entityType === 'character').slice(0, 10).map(e => e.name);
  const locList = entities.filter(e => e.entityType === 'location').slice(0, 8).map(e => e.name);
  const facList = entities.filter(e => e.entityType === 'faction').slice(0, 5).map(e => e.name);
  if (charList.length > 0) entitySummaryParts.push(`Characters: ${charList.join(', ')}`);
  if (locList.length > 0) entitySummaryParts.push(`Locations: ${locList.join(', ')}`);
  if (facList.length > 0) entitySummaryParts.push(`Factions: ${facList.join(', ')}`);
  const entityRoster = entitySummaryParts.length > 0
    ? `\n\nKNOWN ENTITIES IN THIS STORY:\n${entitySummaryParts.join('\n')}`
    : '';

  // ─── Fire concurrent LLM calls ──────────────────────────

  console.log(`  [3/3] Synthesizing ${emptyFields.length} fields via LLM (concurrent)...\n`);

  const updates: Array<{ column: string; value: string }> = [];

  const promises = emptyFields.map(async (field) => {
    const evidenceText = evidence[field.evidenceKey as keyof EvidenceBundle] ?? 'No evidence';

    if (evidenceText === 'No evidence') {
      console.log(`    ${field.label.padEnd(20)} skipped (no evidence)`);
      result.fieldsSkipped++;
      return;
    }

    try {
      const response = await chat(
        [
          {
            role: 'system' as const,
            content: `You are a creative world-building writer compiling a story bible for a screenplay.

TASK: You are given structured evidence about a story. Use this evidence as INSPIRATION to write a natural-language description of one specific world-building attribute: "${field.label}". Do NOT echo raw data or entity lists back -- synthesize everything into prose.${entityRoster}

RULES:
- Output ONLY the description. No labels, no preamble, no reasoning.
- Write in natural prose -- concise but vivid.
- NEVER output "unknown", "not evident", "none", or "n/a". Always produce a value.
- If evidence is thin, INFER creatively from genre conventions, character behavior, and story tone.
- Do NOT reference graph scores, pagerank, community IDs, or technical metadata.

STYLE: ${field.prompt}`,
          },
          {
            role: 'user' as const,
            content: `=== EVIDENCE: ${field.label.toUpperCase()} ===\n${evidenceText}\n\n=== QUESTION ===\nFor this story's world: ${field.prompt}`,
          },
        ],
        { temperature, maxTokens: 128 },
      );

      const value = cleanLabel(response.content);
      updates.push({ column: field.column, value });

      result.fieldsPopulated++;
      result.totalTokens += response.usage.totalTokens;
      result.promptTokens += response.usage.promptTokens;
      result.completionTokens += response.usage.completionTokens;

      console.log(`    ${field.label.padEnd(20)} ${value}`);
    } catch (error) {
      const errMsg = error instanceof Error ? error.message : String(error);
      result.errors.push(`${field.column}: ${errMsg}`);
      console.log(`    ${field.label.padEnd(20)} error: ${errMsg.slice(0, 50)}`);
    }
  });

  await Promise.all(promises);

  // ─── Persist results via Drizzle ──────────────────────────

  if (updates.length > 0) {
    // Split updates into Drizzle-column updates and rawJson overflow
    const drizzleUpdates: Record<string, string> = {};
    const jsonOverflow: Record<string, string> = { ...existingRawJson };

    for (const u of updates) {
      if (DRIZZLE_COLUMNS.has(u.column)) {
        drizzleUpdates[u.column] = u.value;
      } else {
        jsonOverflow[u.column] = u.value;
      }
    }

    if (existingRow) {
      // Update existing row
      const updatePayload: Record<string, any> = { ...drizzleUpdates, rawJson: jsonOverflow };
      await db
        .update(schema.worldContext)
        .set(updatePayload)
        .where(eq(schema.worldContext.id, existingRow.id));
    } else {
      // Insert new row
      const insertPayload: any = {
        sourceId,
        ...drizzleUpdates,
        rawJson: jsonOverflow,
      };
      await db.insert(schema.worldContext).values(insertPayload);
    }
  }

  // ─── Summary ────────────────────────────────────────────

  result.totalDurationMs = Date.now() - startTime;

  console.log(`\n${'='.repeat(60)}`);
  console.log('WORLD SYNTHESIS COMPLETE');
  console.log(`  Template: ${WORLD_FIELDS.length} total fields`);
  console.log(`  Populated: ${result.fieldsPopulated} fields`);
  console.log(`  Skipped: ${result.fieldsSkipped} fields (already filled or no evidence)`);
  console.log(`  Tokens: ${result.promptTokens} prompt + ${result.completionTokens} completion = ${result.totalTokens} total`);
  console.log(`  Duration: ${(result.totalDurationMs / 1000).toFixed(1)}s`);
  if (result.errors.length > 0) {
    console.log(`  Errors: ${result.errors.length}`);
    for (const e of result.errors.slice(0, 5)) {
      console.log(`    ${e}`);
    }
  }
  console.log(`${'='.repeat(60)}\n`);

  return result;
}
