import type Database from 'better-sqlite3';
import {
  extractField,
  extractEntityList,
  extractFieldFromEvidence,
  runConcurrent,
} from './field-extractor.js';
import { deduplicateNames } from './name-dedup.js';
import { grabEntityContext, contextSummary, type EntityContext } from './context-grabber.js';
import {
  insertProject,
  insertWorldParams,
  insertCharacter,
  insertCharacterRelationship,
  insertLocation,
  insertFaction,
  insertFactionRelationship,
  insertProp,
  insertNarrative,
  insertPlotPoint,
  insertStructure,
  insertEntityMention,
  insertCoOccurrence,
  updateImportanceScore,
  logExtraction,
} from '../context/db.js';

const CONCURRENCY = 5;

interface UsageAcc {
  promptTokens: number;
  completionTokens: number;
  totalTokens: number;
}

function addUsage(acc: UsageAcc, u: { promptTokens: number; completionTokens: number; totalTokens: number }) {
  acc.promptTokens += u.promptTokens;
  acc.completionTokens += u.completionTokens;
  acc.totalTokens += u.totalTokens;
}

// ─── Phase 1: World Parameters ─────────────────────────────────────

const WORLD_FIELDS: Array<{ col: string; field: string; instruction: string; maxTokens?: number }> = [
  { col: 'principles', field: 'World Principles', instruction: 'Core rules, laws, or principles governing this world. Comma-separated list.', maxTokens: 128 },
  { col: 'tech_level', field: 'Technology Level', instruction: 'Overall technology level (e.g., medieval, modern, futuristic, mixed).', maxTokens: 32 },
  { col: 'tech_notable', field: 'Notable Technologies', instruction: 'Specific technologies, inventions, or tech elements mentioned. Comma-separated.', maxTokens: 128 },
  { col: 'clothing', field: 'Clothing Styles', instruction: 'Clothing styles, dress codes, or fashion norms. Comma-separated.', maxTokens: 64 },
  { col: 'traditions', field: 'Cultural Traditions', instruction: 'Customs, rituals, traditions, cultural practices. Comma-separated.', maxTokens: 128 },
  { col: 'social_norms', field: 'Social Norms', instruction: 'Social behavior norms, etiquette, taboos. Comma-separated.', maxTokens: 64 },
  { col: 'governance', field: 'Governance System', instruction: 'Political or governance system (democracy, empire, council, etc.).', maxTokens: 64 },
  { col: 'laws', field: 'Notable Laws', instruction: 'Key laws, rules, or regulations. Comma-separated.', maxTokens: 64 },
  { col: 'social_structure', field: 'Social Structure', instruction: 'Class system, hierarchy, caste structure.', maxTokens: 64 },
  { col: 'geography', field: 'Geography', instruction: 'Overall geographic setting description.', maxTokens: 128 },
  { col: 'regions', field: 'Regions', instruction: 'Named regions, areas, planets, continents. Comma-separated.', maxTokens: 64 },
  { col: 'climate', field: 'Climate', instruction: 'Climate and weather patterns.', maxTokens: 64 },
  { col: 'calendar_system', field: 'Calendar System', instruction: 'Timekeeping or calendar system used.', maxTokens: 32 },
  { col: 'current_period', field: 'Current Time Period', instruction: 'When the story takes place (era, year, season).', maxTokens: 32 },
  { col: 'central_conflict', field: 'Central Conflict', instruction: 'The main conflict driving the story.', maxTokens: 128 },
  { col: 'conflict_factions', field: 'Conflict Factions', instruction: 'Major sides or parties in the conflict. Comma-separated.', maxTokens: 64 },
  { col: 'conflict_stakes', field: 'Conflict Stakes', instruction: 'What is at stake in the central conflict.', maxTokens: 128 },
  { col: 'genre', field: 'Genre', instruction: 'Genre(s) of the story. Comma-separated.', maxTokens: 32 },
  { col: 'tone', field: 'Tone', instruction: 'Overall tone (dark, hopeful, comedic, etc.).', maxTokens: 32 },
  { col: 'themes', field: 'Themes', instruction: 'Major themes explored. Comma-separated.', maxTokens: 64 },
  { col: 'species', field: 'Species/Races', instruction: 'All species or races present. Comma-separated names.', maxTokens: 64 },
  { col: 'species_traits', field: 'Species Biological Traits', instruction: 'For each species, list distinctive physical/biological traits. Format: "Species: trait1, trait2, trait3" per line.', maxTokens: 256 },
  { col: 'aging_rules', field: 'Aging/Lifespan Rules', instruction: 'How organisms age, lifespan differences between species.', maxTokens: 64 },
  { col: 'lifespans', field: 'Lifespans', instruction: 'Expected lifespans for each species mentioned.', maxTokens: 64 },
  { col: 'historical_events', field: 'Key Historical Events', instruction: 'Major past events shaping the current world. One per line.', maxTokens: 256 },
];

async function extractWorldParams(db: Database.Database, scriptText: string): Promise<{ worldContext: string; usage: UsageAcc }> {
  const usage: UsageAcc = { promptTokens: 0, completionTokens: 0, totalTokens: 0 };
  const params: Record<string, string | null> = {};
  const start = Date.now();

  console.log(`  World Params: ${WORLD_FIELDS.length} fields concurrently...`);

  const tasks = WORLD_FIELDS.map((f) => async () => {
    const result = await extractField(scriptText, f.field, f.instruction, undefined, f.maxTokens);
    addUsage(usage, result.usage);
    params[f.col] = result.value === 'N/A' ? null : result.value;
    return { col: f.col, value: result.value };
  });

  await runConcurrent(tasks, CONCURRENCY);
  insertWorldParams(db, params);

  const duration = Date.now() - start;
  logExtraction(db, 'world-params', 1, usage.totalTokens, duration);
  console.log(`  Done: ${Object.values(params).filter(v => v).length}/${WORLD_FIELDS.length} fields | ${usage.totalTokens} tokens | ${(duration / 1000).toFixed(1)}s`);

  // Build context string for downstream phases
  const worldContext = Object.entries(params)
    .filter(([, v]) => v)
    .map(([k, v]) => `${k}: ${v}`)
    .join('\n');

  return { worldContext, usage };
}

// ─── Phase 2+: Entity Extraction (with dedup + context grabs) ──────

interface EntityFieldDef {
  col: string;
  field: string;
  instruction: string;
  /** Max response tokens for this field. Short fields get less budget. */
  maxTokens?: number;
}

const CHARACTER_FIELDS: EntityFieldDef[] = [
  { col: 'aliases', field: 'Aliases', instruction: 'Other names, nicknames, or titles. Comma-separated.', maxTokens: 64 },
  { col: 'role', field: 'Role', instruction: 'Story role (Protagonist, Antagonist, Supporting, Mentor, etc.).', maxTokens: 32 },
  { col: 'species', field: 'Species', instruction: 'Species or race. Must match world species if non-human.', maxTokens: 32 },
  { col: 'age', field: 'Age', instruction: 'Age or age description.', maxTokens: 32 },
  { col: 'gender', field: 'Gender', instruction: 'Gender.', maxTokens: 16 },
  { col: 'appearance', field: 'Appearance', instruction: 'Physical appearance description. Include species-specific traits if non-human.', maxTokens: 128 },
  { col: 'distinguishing_features', field: 'Distinguishing Features', instruction: 'Unique physical features. Comma-separated.', maxTokens: 64 },
  { col: 'clothing', field: 'Clothing', instruction: 'Typical clothing or outfit.', maxTokens: 64 },
  { col: 'personality', field: 'Personality', instruction: 'Core personality traits. Comma-separated.', maxTokens: 64 },
  { col: 'motivations', field: 'Motivations', instruction: 'What drives this character. Comma-separated.', maxTokens: 64 },
  { col: 'fears', field: 'Fears', instruction: 'Fears or anxieties. Comma-separated.', maxTokens: 64 },
  { col: 'flaws', field: 'Flaws', instruction: 'Character flaws. Comma-separated.', maxTokens: 64 },
  { col: 'skills', field: 'Skills', instruction: 'Abilities and skills. Comma-separated.', maxTokens: 64 },
  { col: 'speech_pattern', field: 'Speech Pattern', instruction: 'How they talk — formal, casual, accent, verbal tics.', maxTokens: 64 },
  { col: 'arc_start', field: 'Arc Start', instruction: 'Who they are at the beginning of the story.', maxTokens: 128 },
  { col: 'arc_end', field: 'Arc End', instruction: 'Who they become by the end.', maxTokens: 128 },
];

const LOCATION_FIELDS: EntityFieldDef[] = [
  { col: 'type', field: 'Type', instruction: 'Type of location (city, building, planet, room, etc.).', maxTokens: 32 },
  { col: 'visual', field: 'Visual Description', instruction: 'What it looks like.', maxTokens: 128 },
  { col: 'atmosphere', field: 'Atmosphere', instruction: 'Mood, feeling, ambiance.', maxTokens: 64 },
  { col: 'significance', field: 'Significance', instruction: 'Why this location matters to the story.', maxTokens: 128 },
  { col: 'inhabitants', field: 'Inhabitants', instruction: 'Characters or groups found here. Comma-separated names.', maxTokens: 64 },
];

const FACTION_FIELDS: EntityFieldDef[] = [
  { col: 'type', field: 'Type', instruction: 'Type (organization, gang, government, company, etc.).', maxTokens: 32 },
  { col: 'goal_public', field: 'Public Goal', instruction: 'What they publicly claim to want.', maxTokens: 128 },
  { col: 'goal_hidden', field: 'Hidden Goal', instruction: 'What they actually want (if different from public).', maxTokens: 128 },
  { col: 'leader', field: 'Leader', instruction: 'Who leads this faction.', maxTokens: 32 },
  { col: 'members', field: 'Members', instruction: 'Named characters who belong. Comma-separated.', maxTokens: 64 },
  { col: 'territories', field: 'Territories', instruction: 'Locations controlled or claimed. Comma-separated.', maxTokens: 64 },
  { col: 'theme', field: 'Theme', instruction: 'Visual or thematic identity.', maxTokens: 64 },
];

const PROP_FIELDS: EntityFieldDef[] = [
  { col: 'type', field: 'Type', instruction: 'Type (weapon, vehicle, artifact, document, etc.).', maxTokens: 32 },
  { col: 'description', field: 'Description', instruction: 'What it looks like.', maxTokens: 128 },
  { col: 'significance', field: 'Significance', instruction: 'Why it matters to the story.', maxTokens: 128 },
  { col: 'history', field: 'History', instruction: 'Origin or backstory.', maxTokens: 128 },
];

/**
 * Extract entities with dedup + context grabs.
 * Flow:
 *   1. LLM discovers raw names (1 API call, uses fitScript)
 *   2. Programmatic dedup merges obvious duplicates (0 API calls)
 *   3. Context grabber finds mentions in script (0 API calls)
 *   4. Field-fill uses evidence blocks instead of full script (cheap API calls)
 */
async function extractEntities(
  db: Database.Database,
  scriptText: string,
  worldContext: string,
  entityType: string,
  tableName: string,
  fields: EntityFieldDef[],
  listInstruction: string,
  insertFn: (db: Database.Database, row: Record<string, string | null>) => void,
): Promise<{ count: number; usage: UsageAcc; names: string[]; contexts: Map<string, EntityContext>; idMap: Map<string, string> }> {
  const usage: UsageAcc = { promptTokens: 0, completionTokens: 0, totalTokens: 0 };
  const start = Date.now();

  // Step 1: Discover entity names (1 LLM call)
  console.log(`  ${entityType}: discovering...`);
  const { names: rawNames, usage: listUsage } = await extractEntityList(scriptText, entityType, listInstruction, worldContext);
  addUsage(usage, listUsage);

  // Step 2: Programmatic dedup (0 LLM calls)
  const { canonical: names, mergeMap, mergeLog } = deduplicateNames(rawNames);
  if (mergeLog.length > 0) {
    console.log(`  ${entityType}: dedup merged ${mergeLog.length} names → ${names.length} canonical`);
    for (const m of mergeLog) console.log(`    ↳ "${m.from}" → "${m.into}" (${m.reason})`);
  } else {
    console.log(`  ${entityType}: ${names.length} names (no duplicates)`);
  }

  // Step 3: Context grabs (0 LLM calls)
  // Build alias map from merge info
  const aliasMap = new Map<string, string[]>();
  for (const [from, to] of mergeMap) {
    const existing = aliasMap.get(to) ?? [];
    existing.push(from);
    aliasMap.set(to, existing);
  }

  const contexts = new Map<string, EntityContext>();
  for (const name of names) {
    const aliases = aliasMap.get(name) ?? [];
    contexts.set(name, grabEntityContext(scriptText, name, aliases));
  }
  console.log(`  ${entityType}: ${contextSummary(contexts)}`);

  // Step 4: Fill fields using evidence blocks (cheap LLM calls)
  console.log(`  ${entityType}: filling ${names.length} × ${fields.length} fields...`);
  const idMap = new Map<string, string>();
  for (const name of names) {
    const ctx = contexts.get(name)!;
    const id = `${tableName.slice(0, 3)}_${String(names.indexOf(name) + 1).padStart(3, '0')}`;
    idMap.set(name, id);
    const row: Record<string, string | null> = { id, name };

    const fieldTasks = fields.map((f) => async () => {
      const result = await extractFieldFromEvidence(
        ctx.evidenceBlock, entityType, name, f.field, f.instruction, worldContext, f.maxTokens
      );
      addUsage(usage, result.usage);
      row[f.col] = result.value === 'N/A' ? null : result.value;
    });

    await runConcurrent(fieldTasks, CONCURRENCY);
    insertFn(db, row);
  }

  const duration = Date.now() - start;
  logExtraction(db, tableName, names.length, usage.totalTokens, duration);
  console.log(`  ${entityType}: ${names.length} entities | ${usage.totalTokens} tokens | ${(duration / 1000).toFixed(1)}s`);

  return { count: names.length, usage, names, contexts, idMap };
}

// ─── Relationship Extraction ────────────────────────────────────────

/**
 * Extract relationships for a set of entities using their evidence blocks.
 * Uses 1 LLM call per entity to discover relationships with known entities.
 */
async function extractRelationships(
  db: Database.Database,
  entityType: 'character' | 'faction',
  names: string[],
  idMap: Map<string, string>,
  contexts: Map<string, EntityContext>,
  entityRoster: string,
  worldContext: string,
  insertRelFn: (db: Database.Database, entityId: string, target: string, type: string, desc?: string) => void,
): Promise<{ count: number; usage: UsageAcc }> {
  const usage: UsageAcc = { promptTokens: 0, completionTokens: 0, totalTokens: 0 };
  const start = Date.now();

  console.log(`  ${entityType} relationships: extracting for ${names.length} entities...`);

  const tasks = names.map((name) => async () => {
    const ctx = contexts.get(name);
    if (!ctx || ctx.mentionCount === 0) return;

    const result = await extractFieldFromEvidence(
      ctx.evidenceBlock, entityType, name,
      'Relationships',
      `List this ${entityType}'s key relationships with other characters, factions, or groups. One per line. Format: "target_name | relationship_type | brief description". Relationship types: ally, enemy, mentor, student, rival, partner, member, leader, parent, child, sibling, lover, subordinate, employer, betrayer, protector, friend.`,
      `${worldContext}\n\nKNOWN ENTITIES:\n${entityRoster}`,
      256
    );
    addUsage(usage, result.usage);

    const entityId = idMap.get(name)!;
    const lines = result.value.split('\n')
      .map((l) => l.replace(/^\d+\.\s*/, '').trim())
      .filter((l) => l && l !== 'N/A');

    for (const line of lines) {
      const parts = line.split('|').map((p) => p.trim());
      if (parts.length >= 2) {
        insertRelFn(db, entityId, parts[0], parts[1], parts[2] ?? undefined);
      }
    }
  });

  await runConcurrent(tasks, CONCURRENCY);

  const duration = Date.now() - start;
  const relCount = (db.prepare(
    `SELECT COUNT(*) as c FROM ${entityType}_relationships`
  ).get() as { c: number }).c;
  logExtraction(db, `${entityType}-relationships`, relCount, usage.totalTokens, duration);
  console.log(`  ${entityType} relationships: ${relCount} edges | ${usage.totalTokens} tokens | ${(duration / 1000).toFixed(1)}s`);

  return { count: relCount, usage };
}

// ─── Graph Data (mention counts + co-occurrences) ──────────────────

/**
 * Store mention counts and detect co-occurrences from context grabs.
 * Zero API cost — purely programmatic from already-computed data.
 */
function buildGraphData(
  db: Database.Database,
  allContexts: Array<{ type: string; contexts: Map<string, EntityContext>; idMap: Map<string, string> }>,
  scriptText: string,
) {
  console.log(`  Graph: storing mention counts...`);

  // Step 1: Store mention counts for all entities
  for (const { type, contexts, idMap } of allContexts) {
    for (const [name, ctx] of contexts) {
      const id = idMap.get(name);
      if (!id) continue;
      insertEntityMention(db, id, type, name, ctx.mentionCount, ctx.grabs.length, ctx.estimatedTokens);
    }
  }

  // Step 2: Detect co-occurrences (entities appearing in same text window)
  console.log(`  Graph: detecting co-occurrences...`);
  const allEntities: Array<{ name: string; type: string; offsets: number[] }> = [];

  for (const { type, contexts } of allContexts) {
    for (const [name, ctx] of contexts) {
      // Get character offsets of all mentions
      const offsets: number[] = [];
      const lowerScript = scriptText.toLowerCase();
      const lowerName = name.toLowerCase();
      let pos = 0;
      while (pos < lowerScript.length) {
        const idx = lowerScript.indexOf(lowerName, pos);
        if (idx === -1) break;
        offsets.push(idx);
        pos = idx + 1;
      }
      if (offsets.length > 0) {
        allEntities.push({ name, type, offsets });
      }
    }
  }

  // Find pairs that co-occur within 400 chars (~100 tokens) of each other
  const CO_OCCUR_WINDOW = 400;
  const pairCounts = new Map<string, { a: string; typeA: string; b: string; typeB: string; count: number; sampleOffset: number }>();

  for (let i = 0; i < allEntities.length; i++) {
    for (let j = i + 1; j < allEntities.length; j++) {
      const a = allEntities[i];
      const b = allEntities[j];
      if (a.name === b.name) continue;

      let count = 0;
      let sampleOffset = -1;
      for (const offA of a.offsets) {
        for (const offB of b.offsets) {
          if (Math.abs(offA - offB) <= CO_OCCUR_WINDOW) {
            count++;
            if (sampleOffset === -1) sampleOffset = Math.min(offA, offB);
          }
        }
      }

      if (count >= 2) { // Minimum 2 co-occurrences to count
        const key = [a.name, b.name].sort().join('|||');
        pairCounts.set(key, { a: a.name, typeA: a.type, b: b.name, typeB: b.type, count, sampleOffset });
      }
    }
  }

  // Store co-occurrences
  for (const pair of pairCounts.values()) {
    const sample = pair.sampleOffset >= 0
      ? scriptText.slice(pair.sampleOffset, pair.sampleOffset + 200).trim()
      : undefined;
    insertCoOccurrence(db, pair.a, pair.typeA, pair.b, pair.typeB, pair.count, sample);
  }

  // Step 3: Compute importance scores
  console.log(`  Graph: computing importance scores...`);
  // Simple importance: 40% mention count + 30% co-occurrence count + 30% relationship count
  const mentionRows = db.prepare('SELECT * FROM entity_mentions').all() as Array<{
    entity_id: string; entity_name: string; mention_count: number;
  }>;

  // Get max mention count for normalization
  const maxMentions = Math.max(1, ...mentionRows.map((r) => r.mention_count));

  for (const row of mentionRows) {
    const coOccCount = (db.prepare(
      `SELECT COALESCE(SUM(co_occurrence_count), 0) as total FROM entity_co_occurrences WHERE entity_a = ? OR entity_b = ?`
    ).get(row.entity_name, row.entity_name) as { total: number }).total;

    const relCount = (db.prepare(
      `SELECT COUNT(*) as c FROM character_relationships WHERE character_id = ? UNION ALL SELECT COUNT(*) as c FROM faction_relationships WHERE faction_id = ?`
    ).all(row.entity_id, row.entity_id) as Array<{ c: number }>).reduce((sum, r) => sum + r.c, 0);

    const mentionScore = row.mention_count / maxMentions;
    const coOccScore = Math.min(1, coOccCount / 20); // Cap at 20 co-occurrences
    const relScore = Math.min(1, relCount / 10); // Cap at 10 relationships

    const importance = mentionScore * 0.4 + coOccScore * 0.3 + relScore * 0.3;
    updateImportanceScore(db, row.entity_id, Math.round(importance * 100) / 100);
  }

  const totalMentions = mentionRows.length;
  const totalCoOccs = pairCounts.size;
  console.log(`  Graph: ${totalMentions} entities tracked | ${totalCoOccs} co-occurrence pairs`);
}

// ─── Narrative Extraction (special — has plot points) ───────────────

/**
 * Build a compact entity roster from all extracted entity names.
 * This gives narrative discovery grounded knowledge of WHO/WHERE/WHAT exists.
 */
function buildEntityRoster(
  characters: string[],
  locations: string[],
  factions: string[],
  props: string[],
): string {
  const sections: string[] = [];
  if (characters.length > 0) sections.push(`CHARACTERS: ${characters.join(', ')}`);
  if (locations.length > 0) sections.push(`LOCATIONS: ${locations.join(', ')}`);
  if (factions.length > 0) sections.push(`FACTIONS: ${factions.join(', ')}`);
  if (props.length > 0) sections.push(`PROPS: ${props.join(', ')}`);
  return sections.join('\n');
}

async function extractNarratives(
  db: Database.Database,
  scriptText: string,
  worldContext: string,
  entityRoster: string,
): Promise<{ count: number; usage: UsageAcc }> {
  const usage: UsageAcc = { promptTokens: 0, completionTokens: 0, totalTokens: 0 };
  const start = Date.now();

  // Combine world context with entity roster for grounded discovery
  const fullContext = `${worldContext}\n\nEXTRACTED ENTITIES:\n${entityRoster}`;

  console.log(`  Narratives: discovering (with entity context)...`);
  const { names: rawNames, usage: listUsage } = await extractEntityList(
    scriptText, 'narrative threads/story arcs',
    'Identify distinct narrative threads involving the extracted characters, locations, and factions. Include main plot, major subplots, and key thematic threads. Each thread should involve specific characters or factions — not abstract concepts.',
    fullContext
  );
  addUsage(usage, listUsage);

  // Dedup narrative names
  const { canonical: names, mergeLog } = deduplicateNames(rawNames);
  if (mergeLog.length > 0) {
    console.log(`  Narratives: dedup merged ${mergeLog.length} → ${names.length} canonical`);
  }
  console.log(`  Narratives: found ${names.length} — filling fields...`);

  // Context grabs for narratives
  const contexts = new Map<string, EntityContext>();
  for (const name of names) {
    contexts.set(name, grabEntityContext(scriptText, name));
  }

  for (let i = 0; i < names.length; i++) {
    const name = names[i];
    const id = `nar_${String(i + 1).padStart(3, '0')}`;
    const ctx = contexts.get(name)!;

    // Extract description, type, status, and plot points concurrently
    const [descResult, typeResult, statusResult, plotResult] = await Promise.all([
      extractFieldFromEvidence(ctx.evidenceBlock, 'narrative', name, 'Description', 'What is this story thread about? Reference specific characters and locations.', fullContext, 128),
      extractFieldFromEvidence(ctx.evidenceBlock, 'narrative', name, 'Type', 'Is this a main plot, subplot, or thematic thread? Answer: main, subplot, or thematic.', fullContext, 16),
      extractFieldFromEvidence(ctx.evidenceBlock, 'narrative', name, 'Status', 'Is this thread resolved, still open, or abandoned by the end? Answer: open, resolved, or abandoned.', fullContext, 16),
      extractFieldFromEvidence(ctx.evidenceBlock, 'narrative', name, 'Plot Points', 'List the key plot points in order, one per line. Reference character names.', fullContext, 256),
    ]);

    addUsage(usage, descResult.usage);
    addUsage(usage, typeResult.usage);
    addUsage(usage, statusResult.usage);
    addUsage(usage, plotResult.usage);

    insertNarrative(db, {
      id,
      name,
      description: descResult.value === 'N/A' ? null : descResult.value,
      type: typeResult.value === 'N/A' ? null : typeResult.value.toLowerCase(),
      status: statusResult.value === 'N/A' ? null : statusResult.value.toLowerCase(),
    });

    // Parse and insert plot points
    const points = plotResult.value.split('\n')
      .map((line) => line.replace(/^\d+\.\s*/, '').trim())
      .filter((p) => p && p !== 'N/A');

    for (let j = 0; j < points.length; j++) {
      insertPlotPoint(db, id, j + 1, points[j]);
    }
  }

  const duration = Date.now() - start;
  logExtraction(db, 'narratives', names.length, usage.totalTokens, duration);
  console.log(`  Narratives: ${names.length} threads | ${usage.totalTokens} tokens | ${(duration / 1000).toFixed(1)}s`);

  return { count: names.length, usage };
}

// ─── Structure Extraction ───────────────────────────────────────────

async function extractStructure(
  db: Database.Database,
  scriptText: string,
  worldContext: string,
): Promise<{ count: number; usage: UsageAcc }> {
  const usage: UsageAcc = { promptTokens: 0, completionTokens: 0, totalTokens: 0 };
  const start = Date.now();

  console.log(`  Structure: extracting...`);
  const result = await extractField(
    scriptText,
    'Story Structure',
    `List every structural division in order. One per line. Format: "type | title | summary"
Types: series, season, episode, act, scene.
Example: "episode | Pilot | The team assembles for the first time"`,
    worldContext
  );
  addUsage(usage, result.usage);

  const lines = result.value.split('\n')
    .map((l) => l.replace(/^\d+\.\s*/, '').trim())
    .filter((l) => l && l !== 'N/A');

  for (let i = 0; i < lines.length; i++) {
    const parts = lines[i].split('|').map((p) => p.trim());
    insertStructure(db, {
      id: `str_${String(i + 1).padStart(3, '0')}`,
      type: parts[0] ?? 'scene',
      title: parts[1] ?? `Section ${i + 1}`,
      idx: i + 1,
      parent_id: null,
      summary: parts[2] ?? null,
      narratives: null,
      characters: null,
      locations: null,
    });
  }

  const duration = Date.now() - start;
  logExtraction(db, 'structure', lines.length, usage.totalTokens, duration);
  console.log(`  Structure: ${lines.length} nodes | ${usage.totalTokens} tokens | ${(duration / 1000).toFixed(1)}s`);

  return { count: lines.length, usage };
}

// ─── Main Pipeline ──────────────────────────────────────────────────

export async function runDbPipeline(
  db: Database.Database,
  scriptText: string,
  projectName: string,
  sourceFile: string,
): Promise<void> {
  const totalUsage: UsageAcc = { promptTokens: 0, completionTokens: 0, totalTokens: 0 };
  const pipelineStart = Date.now();

  insertProject(db, projectName, sourceFile);

  // Phase 1: World Parameters (all fields concurrent — still uses fitScript for these)
  console.log('\n[Phase 1] World Parameters');
  const { worldContext, usage: wpUsage } = await extractWorldParams(db, scriptText);
  addUsage(totalUsage, wpUsage);

  // Phase 2+3: Locations & Factions (parallel, with dedup + context grabs)
  console.log('\n[Phase 2+3] Locations & Factions (parallel)');
  const [locResult, facResult] = await Promise.all([
    extractEntities(db, scriptText, worldContext, 'locations', 'locations', LOCATION_FIELDS,
      'Include every named place, setting, or area mentioned.', insertLocation),
    extractEntities(db, scriptText, worldContext, 'factions/organizations/groups', 'factions', FACTION_FIELDS,
      'Include organizations, families, teams, companies, governments.', insertFaction),
  ]);
  addUsage(totalUsage, locResult.usage);
  addUsage(totalUsage, facResult.usage);

  // Phase 4: Characters (bounded by world species, with dedup + context grabs)
  console.log('\n[Phase 4] Characters');
  const charResult = await extractEntities(db, scriptText, worldContext, 'characters', 'characters', CHARACTER_FIELDS,
    'Include every named or clearly identifiable character. IMPORTANT: character species and appearance must match world species traits.',
    insertCharacter);
  addUsage(totalUsage, charResult.usage);

  // Phase 5: Props (with dedup + context grabs)
  console.log('\n[Phase 5] Props');
  const propResult = await extractEntities(db, scriptText, worldContext, 'significant props/objects/items', 'props', PROP_FIELDS,
    'Only include objects with RECURRING story significance — weapons, vehicles, artifacts, key documents. Skip mundane items that appear once.',
    insertProp);
  addUsage(totalUsage, propResult.usage);

  // Phase 6: Relationships (uses evidence blocks from entity phases)
  console.log('\n[Phase 6] Relationships');
  const entityRoster = buildEntityRoster(
    charResult.names, locResult.names, facResult.names, propResult.names
  );
  const [charRelResult, facRelResult] = await Promise.all([
    extractRelationships(db, 'character', charResult.names, charResult.idMap, charResult.contexts, entityRoster, worldContext, insertCharacterRelationship),
    extractRelationships(db, 'faction', facResult.names, facResult.idMap, facResult.contexts, entityRoster, worldContext, insertFactionRelationship),
  ]);
  addUsage(totalUsage, charRelResult.usage);
  addUsage(totalUsage, facRelResult.usage);

  // Phase 7: Graph Data (mention counts + co-occurrences — zero API cost)
  console.log('\n[Phase 7] Graph Data');
  buildGraphData(db, [
    { type: 'character', contexts: charResult.contexts, idMap: charResult.idMap },
    { type: 'location', contexts: locResult.contexts, idMap: locResult.idMap },
    { type: 'faction', contexts: facResult.contexts, idMap: facResult.idMap },
    { type: 'prop', contexts: propResult.contexts, idMap: propResult.idMap },
  ], scriptText);

  // Phase 8: Structure (independent)
  console.log('\n[Phase 8] Structure');
  const strResult = await extractStructure(db, scriptText, worldContext);
  addUsage(totalUsage, strResult.usage);

  // Phase 9: Narratives (AFTER entities — uses entity roster for grounded discovery)
  console.log('\n[Phase 9] Narratives (with entity context)');
  const narResult = await extractNarratives(db, scriptText, worldContext, entityRoster);
  addUsage(totalUsage, narResult.usage);

  const totalDuration = Date.now() - pipelineStart;
  // Grok 4-1-Fast: $0.20/1M input, $0.50/1M output (doubles past 128K context)
  const cost = (totalUsage.promptTokens / 1_000_000) * 0.20 + (totalUsage.completionTokens / 1_000_000) * 0.50;

  console.log(`\n========================================`);
  console.log(`World Bible populated!`);
  console.log(`  Characters: ${charResult.count}`);
  console.log(`  Locations: ${locResult.count}`);
  console.log(`  Factions: ${facResult.count}`);
  console.log(`  Props: ${propResult.count}`);
  console.log(`  Char Relationships: ${charRelResult.count}`);
  console.log(`  Faction Relationships: ${facRelResult.count}`);
  console.log(`  Narratives: ${narResult.count}`);
  console.log(`  Structure: ${strResult.count}`);
  console.log(`  Total tokens: ${totalUsage.totalTokens.toLocaleString()}`);
  console.log(`  Est. cost: $${cost.toFixed(4)}`);
  console.log(`  Duration: ${(totalDuration / 1000).toFixed(1)}s`);
  console.log(`========================================`);
}
