/**
 * World Synthesis — Populate world_params Template Fields
 * ========================================================
 * Uses available evidence at this pipeline stage:
 *   - entity_registry (from Discover/Resolve)
 *   - graph_signals (from Source Graph)
 *   - temporal_positions, scene_copresence, dialogue_stats (from Source Graph)
 *   - Raw story text (for direct evidence extraction)
 *
 * Runs BEFORE Enrich Profile — world_params fields provide context
 * for the specialized profile agent prompts.
 *
 * 25 fixed template fields — one template, no custom tables.
 * Only fills empty fields. Existing values are preserved.
 *
 * All LLM calls fire concurrently for maximum speed.
 * No hard character cap — LLM decides appropriate length.
 * Cost: ~$0.01-0.03 per script.
 */

import type Database from 'better-sqlite3';
import { chat } from '../api/claude-cli.js';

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
  /** world_params column name */
  column: string;
  /** Display label */
  label: string;
  /** Prompt for LLM — what to produce */
  prompt: string;
  /** Which evidence function to call */
  evidenceKey: string;
}

/**
 * All 25 world_params columns mapped to their synthesis prompts.
 * Grouped by UI section for readability.
 */
const WORLD_FIELDS: WorldFieldDef[] = [
  // ── Principles ──────────────────────────────────────────
  { column: 'principles', label: 'Principles', prompt: 'Core rules/laws governing this world? Comma-separated short phrases.', evidenceKey: 'principles' },

  // ── Technology ──────────────────────────────────────────
  { column: 'tech_level', label: 'Tech Level', prompt: 'Technology level? e.g., "medieval", "near-future", "contemporary". Short phrase.', evidenceKey: 'technology' },
  { column: 'tech_notable', label: 'Notable Tech', prompt: 'Notable technologies or inventions mentioned? Comma-separated.', evidenceKey: 'technology' },

  // ── Customs & Appearance ─────────────────────────────────
  { column: 'clothing', label: 'Clothing', prompt: 'Clothing styles mentioned or implied? Comma-separated.', evidenceKey: 'customs' },
  { column: 'traditions', label: 'Traditions', prompt: 'Cultural traditions or customs? Comma-separated short phrases.', evidenceKey: 'customs' },
  { column: 'social_norms', label: 'Social Norms', prompt: 'Social behavior norms? Comma-separated.', evidenceKey: 'customs' },

  // ── Civics ──────────────────────────────────────────────
  { column: 'governance', label: 'Governance', prompt: 'Political/governance system? Short phrase.', evidenceKey: 'civics' },
  { column: 'laws', label: 'Laws', prompt: 'Notable laws or rules? Comma-separated.', evidenceKey: 'civics' },
  { column: 'social_structure', label: 'Social Structure', prompt: 'Social hierarchy? Short phrase.', evidenceKey: 'civics' },

  // ── Geography ───────────────────────────────────────────
  { column: 'geography', label: 'Geography', prompt: 'Overall geographic context? Short phrase.', evidenceKey: 'geography' },
  { column: 'regions', label: 'Regions', prompt: 'Named regions or areas? Comma-separated.', evidenceKey: 'geography' },
  { column: 'climate', label: 'Climate', prompt: 'Climate and weather? Short phrase.', evidenceKey: 'geography' },

  // ── Calendar ────────────────────────────────────────────
  { column: 'calendar_system', label: 'Calendar', prompt: 'Timekeeping system? Short phrase. e.g., "modern Gregorian" or "unknown"', evidenceKey: 'calendar' },
  { column: 'current_period', label: 'Current Period', prompt: 'When does the story take place? Short phrase.', evidenceKey: 'calendar' },

  // ── Conflict ────────────────────────────────────────────
  { column: 'central_conflict', label: 'Central Conflict', prompt: 'Central conflict? Short phrase.', evidenceKey: 'conflict' },
  { column: 'conflict_factions', label: 'Conflict Factions', prompt: 'Major sides in conflict? Comma-separated.', evidenceKey: 'conflict' },
  { column: 'conflict_stakes', label: 'Conflict Stakes', prompt: 'What is at stake? Short phrase.', evidenceKey: 'conflict' },

  // ── Tone & Genre ────────────────────────────────────────
  { column: 'genre', label: 'Genre', prompt: 'Genre? Comma-separated.', evidenceKey: 'tone' },
  { column: 'tone', label: 'Tone', prompt: 'Overall tone? Short phrase.', evidenceKey: 'tone' },
  { column: 'themes', label: 'Themes', prompt: 'Major themes? Comma-separated.', evidenceKey: 'tone' },

  // ── Physiology ──────────────────────────────────────────
  { column: 'species', label: 'Species', prompt: 'Species/races present? Comma-separated.', evidenceKey: 'physiology' },
  { column: 'species_traits', label: 'Species Traits', prompt: 'Distinctive species traits? Short phrase.', evidenceKey: 'physiology' },
  { column: 'aging_rules', label: 'Aging Rules', prompt: 'How aging works? Short phrase.', evidenceKey: 'physiology' },
  { column: 'lifespans', label: 'Lifespans', prompt: 'Typical lifespans? Short phrase.', evidenceKey: 'physiology' },

  // ── History ─────────────────────────────────────────────
  { column: 'historical_events', label: 'Historical Events', prompt: 'Key historical/backstory events? Comma-separated.', evidenceKey: 'history' },
];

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
 * Uses: entity_registry, graph_signals, temporal, copresence, dialogue + story text.
 * Does NOT use entity_profiles (not populated yet).
 */
function gatherEvidence(db: Database.Database, scriptText: string): EvidenceBundle {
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

  // ─── Load entity registry ─────────────────────────────
  const entities = new Map<string, { type: string; mentionCount: number }>();
  try {
    const rows = db.prepare('SELECT entity_name, entity_type, mention_count FROM entity_registry').all() as Array<{
      entity_name: string; entity_type: string; mention_count: number;
    }>;
    for (const r of rows) {
      entities.set(r.entity_name, { type: r.entity_type, mentionCount: r.mention_count });
    }
  } catch { /* table may not exist */ }

  // Separate by type
  const characters = Array.from(entities.entries()).filter(([, v]) => v.type === 'character').map(([k]) => k);
  const locations = Array.from(entities.entries()).filter(([, v]) => v.type === 'location').map(([k]) => k);
  const factions = Array.from(entities.entries()).filter(([, v]) => v.type === 'faction').map(([k]) => k);
  const props = Array.from(entities.entries()).filter(([, v]) => v.type === 'prop').map(([k]) => k);

  // ─── Load graph signals ───────────────────────────────
  let graphTop: Array<{ entity_name: string; pagerank: number; community_id: string; importance_composite: number }> = [];
  try {
    graphTop = db.prepare(
      'SELECT entity_name, pagerank, community_id, importance_composite FROM graph_signals ORDER BY importance_composite DESC LIMIT 20'
    ).all() as typeof graphTop;
  } catch { /* no graph */ }

  // ─── Load communities ────────────────────────────────
  const communities = new Map<string, string[]>();
  try {
    const rows = db.prepare(
      'SELECT entity_name, community_id FROM graph_signals WHERE community_id IS NOT NULL AND community_id != \'none\' ORDER BY community_id, importance_composite DESC'
    ).all() as Array<{ entity_name: string; community_id: string }>;
    for (const r of rows) {
      if (!communities.has(r.community_id)) communities.set(r.community_id, []);
      communities.get(r.community_id)!.push(r.entity_name);
    }
  } catch { /* no graph */ }

  // ─── Load betweenness bridges ─────────────────────────
  let bridges: Array<{ entity_name: string; betweenness: number }> = [];
  try {
    bridges = db.prepare(
      'SELECT entity_name, betweenness FROM graph_signals WHERE betweenness > 0.01 ORDER BY betweenness DESC LIMIT 5'
    ).all() as typeof bridges;
  } catch { /* no graph */ }

  // ─── Load temporal data ───────────────────────────────
  let temporal: Array<{ entity_name: string; entity_type: string; first_segment: string; peak_segment: string; presence_ratio: number }> = [];
  try {
    temporal = db.prepare(
      'SELECT entity_name, entity_type, first_segment, peak_segment, presence_ratio FROM temporal_positions ORDER BY presence_ratio DESC LIMIT 15'
    ).all() as typeof temporal;
  } catch { /* no temporal */ }

  // ─── Load scene copresence ────────────────────────────
  let copresence: Array<{ structure_title: string; entity_name: string; entity_type: string; mention_count: number }> = [];
  try {
    copresence = db.prepare(
      'SELECT structure_title, entity_name, entity_type, mention_count FROM scene_copresence ORDER BY mention_count DESC LIMIT 30'
    ).all() as typeof copresence;
  } catch { /* no copresence */ }

  // ─── Load dialogue stats ──────────────────────────────
  let dialogueStats: Array<{ entity_name: string; line_count: number; word_count: number; unique_addressees: number }> = [];
  try {
    dialogueStats = db.prepare(
      'SELECT entity_name, line_count, word_count, unique_addressees FROM dialogue_stats ORDER BY line_count DESC LIMIT 10'
    ).all() as typeof dialogueStats;
  } catch { /* no dialogue */ }

  // ─── Extract story excerpts for each evidence category ──
  // Take strategic snippets from the script for direct evidence
  const scriptLen = scriptText.length;
  const openingSnippet = scriptText.slice(0, Math.min(2000, scriptLen));
  const midSnippet = scriptText.slice(Math.max(0, Math.floor(scriptLen * 0.4)), Math.min(scriptLen, Math.floor(scriptLen * 0.4) + 1500));
  const climaxSnippet = scriptText.slice(Math.max(0, Math.floor(scriptLen * 0.75)), Math.min(scriptLen, Math.floor(scriptLen * 0.75) + 1500));

  // ═══════════════════════════════════════════════════════════
  // Assemble evidence per category
  // ═══════════════════════════════════════════════════════════

  // PRINCIPLES — community structure, central characters, story patterns
  {
    const parts: string[] = [];
    if (graphTop.length > 0) {
      parts.push('Most important entities: ' + graphTop.slice(0, 10).map(g =>
        `${g.entity_name}(${entities.get(g.entity_name)?.type ?? '?'})`
      ).join(', '));
    }
    if (factions.length > 0) parts.push('Factions: ' + factions.join(', '));
    parts.push(`Story opening:\n${openingSnippet.slice(0, 800)}`);
    bundle.principles = parts.join('\n') || 'No evidence';
  }

  // TECHNOLOGY — props, story context
  {
    const parts: string[] = [];
    if (props.length > 0) parts.push('Named objects/props: ' + props.join(', '));
    parts.push(`Story excerpt:\n${openingSnippet.slice(0, 600)}`);
    bundle.technology = parts.join('\n') || 'No evidence';
  }

  // CUSTOMS — characters, dialogue patterns, story context
  {
    const parts: string[] = [];
    if (dialogueStats.length > 0) {
      parts.push('Dialogue patterns: ' + dialogueStats.slice(0, 5).map(d =>
        `${d.entity_name}(${d.line_count}lines)`
      ).join(', '));
    }
    parts.push(`Story excerpt:\n${midSnippet.slice(0, 600)}`);
    bundle.customs = parts.join('\n') || 'No evidence';
  }

  // CIVICS — factions, communities, power hierarchy
  {
    const parts: string[] = [];
    if (factions.length > 0) parts.push('Factions: ' + factions.join(', '));
    if (graphTop.length > 0) {
      parts.push('Power ranking: ' + graphTop.slice(0, 8).map(g => g.entity_name).join(', '));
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

  // GEOGRAPHY — locations, scene titles
  {
    const parts: string[] = [];
    if (locations.length > 0) parts.push('Locations: ' + locations.join(', '));
    // Scene titles from copresence
    const sceneTitles = new Set(copresence.map(c => c.structure_title).filter(Boolean));
    if (sceneTitles.size > 0) parts.push('Scene titles: ' + Array.from(sceneTitles).join(', '));
    parts.push(`Story excerpt:\n${openingSnippet.slice(0, 500)}`);
    bundle.geography = parts.join('\n') || 'No evidence';
  }

  // CALENDAR — temporal positioning, story context
  {
    const parts: string[] = [];
    if (temporal.length > 0) {
      parts.push('Temporal anchors:');
      for (const t of temporal.filter(t => t.entity_type === 'character').slice(0, 5)) {
        parts.push(`  ${t.entity_name}: first=${t.first_segment}, peak=${t.peak_segment}, span=${(t.presence_ratio * 100).toFixed(0)}%`);
      }
    }
    parts.push(`Story opening:\n${openingSnippet.slice(0, 400)}`);
    bundle.calendar = parts.join('\n') || 'No evidence';
  }

  // CONFLICT — bridges, communities, faction opposition, climax text
  {
    const parts: string[] = [];
    if (bridges.length > 0) {
      parts.push('Conflict bridges: ' + bridges.map(b => `${b.entity_name}(${b.betweenness.toFixed(3)})`).join(', '));
    }
    if (factions.length > 0) parts.push('Factions: ' + factions.join(', '));
    if (graphTop.length > 0) {
      parts.push('Central characters: ' + graphTop.filter(g => entities.get(g.entity_name)?.type === 'character').slice(0, 5).map(g => g.entity_name).join(', '));
    }
    parts.push(`Story climax excerpt:\n${climaxSnippet.slice(0, 600)}`);
    bundle.conflict = parts.join('\n') || 'No evidence';
  }

  // TONE — dialogue patterns, scene context
  {
    const parts: string[] = [];
    if (dialogueStats.length > 0) {
      parts.push('Dialogue hubs: ' + dialogueStats.slice(0, 5).map(d =>
        `${d.entity_name}(${d.line_count}L,${d.unique_addressees}addr)`
      ).join(', '));
    }
    parts.push(`Story excerpt:\n${openingSnippet.slice(0, 600)}`);
    parts.push(`Mid-story excerpt:\n${midSnippet.slice(0, 400)}`);
    bundle.tone = parts.join('\n') || 'No evidence';
  }

  // PHYSIOLOGY — character entities, story context
  {
    const parts: string[] = [];
    if (characters.length > 0) parts.push('Characters: ' + characters.slice(0, 15).join(', '));
    parts.push(`Story excerpt:\n${openingSnippet.slice(0, 500)}`);
    bundle.physiology = parts.join('\n') || 'No evidence';
  }

  // HISTORY — temporal arcs, opening/climax text
  {
    const parts: string[] = [];
    if (temporal.length > 0) {
      for (const t of temporal.filter(t => t.entity_type === 'character').slice(0, 5)) {
        parts.push(`${t.entity_name}: enters=${t.first_segment}, peaks=${t.peak_segment}`);
      }
    }
    parts.push(`Story opening:\n${openingSnippet.slice(0, 400)}`);
    parts.push(`Story climax:\n${climaxSnippet.slice(0, 400)}`);
    bundle.history = parts.join('\n') || 'No evidence';
  }

  return bundle;
}

// ─── Clean Output ────────────────────────────────────────────

function cleanLabel(raw: string): string {
  let text = raw.trim();

  // Strip agent role headers (emoji + bold name + separator line)
  // These bleed in when Claude CLI inherits CLAUDE.md context
  text = text.replace(/^[💜🔴🟢🟡🔵🟠⚪🟣⚫📈]\s*\*{0,2}[A-Z][A-Z0-9_ -]*\*{0,2}\s*━*\s*\n?/gm, '');
  text = text.replace(/^━+\s*\n?/gm, '');
  text = text.trim();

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
  text = text.replace(/^[-•]\s*/, '');

  // First line only
  text = text.split('\n')[0].trim();

  // Remove trailing punctuation
  text = text.replace(/[,;:\s]+$/, '');

  // Strip "unknown" responses — LLM should always infer
  if (/^(unknown|not evident|not described|none|n\/a)$/i.test(text)) {
    text = 'not yet inferred';
  }

  return text || 'not yet inferred';
}

// ─── Main Pipeline ───────────────────────────────────────────

/**
 * Run World Synthesis.
 * Populates world_params template using graph evidence + story text.
 * Must run AFTER Source Graph and BEFORE Enrich Profile.
 *
 * @param db - Database with entity_registry, graph_signals, etc.
 * @param scriptText - Raw story text for direct evidence extraction
 */
export async function runWorldSynthesis(
  db: Database.Database,
  scriptText: string,
  options: { temperature?: number } = {}
): Promise<WorldSynthesisResult> {
  const { temperature = 0.2 } = options;
  const startTime = Date.now();

  console.log(`\n${'═'.repeat(60)}`);
  console.log('WORLD SYNTHESIS — Populate world_params Template');
  console.log(`${'═'.repeat(60)}\n`);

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

  // ─── Ensure world_params table + row exists ──────────────
  {
    // Create table with all 25 columns if it doesn't exist
    const columns = WORLD_FIELDS.map(f => `${f.column} TEXT`).join(', ');
    db.exec(`CREATE TABLE IF NOT EXISTS world_params (id INTEGER PRIMARY KEY, ${columns})`);
    const existing = db.prepare('SELECT id FROM world_params WHERE id = 1').get();
    if (!existing) {
      db.prepare('INSERT INTO world_params (id) VALUES (1)').run();
    }
  }

  // ─── Load current world_params to find empty fields ─────
  const currentRow = db.prepare('SELECT * FROM world_params WHERE id = 1').get() as Record<string, unknown> | undefined;
  if (!currentRow) {
    console.log('  Error: Cannot read world_params row');
    result.totalDurationMs = Date.now() - startTime;
    return result;
  }

  // Determine which fields need filling (NULL or empty)
  const emptyFields: WorldFieldDef[] = [];
  const populatedFields: string[] = [];

  for (const field of WORLD_FIELDS) {
    const val = currentRow[field.column];
    if (val && String(val).trim().length > 0) {
      populatedFields.push(field.column);
      result.fieldsSkipped++;
    } else {
      emptyFields.push(field);
    }
  }

  console.log(`  [1/3] Template scan:`);
  console.log(`    Already populated: ${populatedFields.length} fields`);
  if (populatedFields.length > 0) {
    console.log(`      ${populatedFields.join(', ')}`);
  }
  console.log(`    Need filling: ${emptyFields.length} fields`);
  if (emptyFields.length === 0) {
    console.log(`\n  All fields already populated. Nothing to do.`);
    result.totalDurationMs = Date.now() - startTime;
    return result;
  }
  console.log();

  // ─── Gather evidence from graph + story text ─────────────
  console.log('  [2/3] Gathering evidence (graph signals + story text)...');
  const evidence = gatherEvidence(db, scriptText);

  // Show evidence availability
  const evidenceKeys = Object.entries(evidence)
    .map(([k, v]) => `${k}: ${v === 'No evidence' ? '✗' : `${v.split('\n').length} lines`}`)
    .join(' | ');
  console.log(`    ${evidenceKeys}`);
  console.log();

  // ─── Load entity roster for system prompt context ────────
  const entities = new Map<string, { type: string; mentionCount: number }>();
  try {
    const eRows = db.prepare('SELECT entity_name, entity_type, mention_count FROM entity_registry').all() as Array<{
      entity_name: string; entity_type: string; mention_count: number;
    }>;
    for (const r of eRows) entities.set(r.entity_name, { type: r.entity_type, mentionCount: r.mention_count });
  } catch { /* ok */ }

  // ─── Fire concurrent LLM calls ──────────────────────────
  console.log(`  [3/3] Synthesizing ${emptyFields.length} fields via LLM (concurrent)...\n`);

  const updates: Array<{ column: string; value: string }> = [];

  const promises = emptyFields.map(async (field) => {
    const evidenceText = evidence[field.evidenceKey as keyof EvidenceBundle] ?? 'No evidence';

    // Skip if no evidence at all for this category
    if (evidenceText === 'No evidence') {
      console.log(`    ${field.label.padEnd(20)} skipped (no evidence)`);
      result.fieldsSkipped++;
      return;
    }

    try {
      // Build a context-rich roster summary for the system prompt
      const entitySummaryParts: string[] = [];
      const charList = Array.from(entities.entries()).filter(([, v]) => v.type === 'character').slice(0, 10).map(([k]) => k);
      const locList = Array.from(entities.entries()).filter(([, v]) => v.type === 'location').slice(0, 8).map(([k]) => k);
      const facList = Array.from(entities.entries()).filter(([, v]) => v.type === 'faction').slice(0, 5).map(([k]) => k);
      if (charList.length > 0) entitySummaryParts.push(`Characters: ${charList.join(', ')}`);
      if (locList.length > 0) entitySummaryParts.push(`Locations: ${locList.join(', ')}`);
      if (facList.length > 0) entitySummaryParts.push(`Factions: ${facList.join(', ')}`);
      const entityRoster = entitySummaryParts.length > 0
        ? `\n\nKNOWN ENTITIES IN THIS STORY:\n${entitySummaryParts.join('\n')}`
        : '';

      const response = await chat(
        [
          {
            role: 'system' as const,
            content: `You are a creative world-building writer compiling a story bible for a screenplay.

TASK: You are given structured evidence about a story — entity lists, graph analysis, story excerpts, and narrative data. Use this evidence as INSPIRATION to write a natural-language description of one specific world-building attribute: "${field.label}". Do NOT echo raw data, entity lists, or graph scores back — synthesize everything into prose that reads like a world bible entry.${entityRoster}

RULES:
- Output ONLY the description. No labels, no preamble, no reasoning.
- Write in natural prose — as if describing this world to another writer who needs to understand it.
- Be concise but vivid. A few well-chosen phrases that capture the essence.
- NEVER output "unknown", "not evident", "none", or "n/a". Always produce a value.
- If evidence is thin, INFER creatively from genre conventions, character behavior, technology described, social dynamics, or story tone.
- Do NOT reference graph scores, pagerank, community IDs, importance rankings, or any technical metadata — those are analysis tools, not world-building content.
- Do NOT list entity names as if answering a database query — describe the world itself.

STYLE: ${field.prompt}`,
          },
          {
            role: 'user' as const,
            content: `=== EVIDENCE: ${field.label.toUpperCase()} ===\n${evidenceText}\n\n=== QUESTION ===\nFor this story's world: ${field.prompt}`,
          },
        ] as any,
        { temperature, maxTokens: 128 }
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

  // ─── Update world_params (per-column for schema drift tolerance) ──
  for (const u of updates) {
    try {
      db.prepare(`UPDATE world_params SET ${u.column} = ? WHERE id = 1`).run(u.value);
    } catch (err) {
      // Column may not exist in older DBs — add it dynamically
      try {
        db.exec(`ALTER TABLE world_params ADD COLUMN ${u.column} TEXT`);
        db.prepare(`UPDATE world_params SET ${u.column} = ? WHERE id = 1`).run(u.value);
      } catch {
        result.errors.push(`${u.column}: column not available`);
      }
    }
  }

  // ─── Summary ────────────────────────────────────────────
  result.totalDurationMs = Date.now() - startTime;

  console.log(`\n${'═'.repeat(60)}`);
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
  console.log(`${'═'.repeat(60)}\n`);

  return result;
}
