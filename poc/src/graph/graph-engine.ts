/**
 * Graph Engine — Modal Orchestrator
 * ===================================
 * Single engine, two modes:
 *   mode='source' → runs on raw ingested text + resolved entities (bootstrap, run-once)
 *   mode='canon'  → runs on authored project body (living graph, dirty tracking)
 *
 * Same algorithms (PageRank, centrality, communities, temporal, scene co-presence,
 * dialogue, importance). Different data source and storage context.
 *
 * Usage:
 *   const result = await runGraphEngine(db, scriptText, 'source');
 *   const result = await runGraphEngine(db, scriptText, 'canon');
 */

import type Database from 'better-sqlite3';
import type { GraphMode, Graph } from './types.js';
import { buildGraphFromDb, buildGraphFromCanon } from './builder.js';
import { rankedPageRank } from './pagerank.js';
import { computeBetweenness, computeDegreeCentrality } from './centrality.js';
import { detectCommunities, getCommunityList } from './community.js';
import { computeTemporalPositions, buildSegmentBoundaries } from './temporal.js';
import { computeSceneCopresence, getSceneSummaries } from './scene-presence.js';
import { computeImportance } from './importance.js';
import {
  insertGraphSignal, insertTemporalPosition, insertSceneCopresence,
  insertDialogueStat, insertDialogueEdge, insertEmotionEdge,
} from '../context/db.js';

export interface GraphEngineResult {
  mode: GraphMode;
  graph: Graph;
  nodeCount: number;
  edgeCount: number;
  signals: number;
  temporalCount: number;
  copresenceCount: number;
  dialogueLines: number;
  dialogueEdges: number;
}

/**
 * Run the full graph analysis pipeline in the specified mode.
 *
 * mode='source': Reads from entity_mentions + entity_co_occurrences (raw ingestion data).
 *                Bootstraps the project. Run once, disposable.
 *
 * mode='canon':  Reads from the same tables but populated with authored/reviewed data.
 *                Living graph. Dirty tracking applies here.
 *
 * Both modes run identical algorithms and store results with graph_mode tag.
 */
export async function runGraphEngine(
  db: Database.Database,
  scriptText: string,
  mode: GraphMode
): Promise<GraphEngineResult> {
  // Ensure graph tables exist
  db.exec(`
    CREATE TABLE IF NOT EXISTS graph_signals (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      entity_id TEXT NOT NULL, entity_name TEXT NOT NULL,
      pagerank REAL DEFAULT 0, betweenness REAL DEFAULT 0, degree_centrality REAL DEFAULT 0,
      community_id TEXT, importance_composite REAL DEFAULT 0,
      graph_mode TEXT NOT NULL DEFAULT 'source'
    );
    CREATE TABLE IF NOT EXISTS temporal_positions (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      entity_id TEXT, entity_name TEXT, entity_type TEXT,
      first_offset INTEGER, last_offset INTEGER, peak_offset INTEGER,
      presence_ratio REAL DEFAULT 0,
      first_segment TEXT, peak_segment TEXT, last_segment TEXT
    );
    CREATE TABLE IF NOT EXISTS scene_copresence (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      structure_id TEXT, structure_title TEXT,
      entity_id TEXT, entity_name TEXT, entity_type TEXT,
      mention_count INTEGER DEFAULT 0
    );
    CREATE TABLE IF NOT EXISTS dialogue_stats (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      entity_name TEXT, line_count INTEGER DEFAULT 0, word_count INTEGER DEFAULT 0,
      unique_addressees INTEGER DEFAULT 0, addressee_list TEXT
    );
    CREATE TABLE IF NOT EXISTS dialogue_edges (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      speaker TEXT, addressee TEXT, exchange_count INTEGER DEFAULT 1, sample_context TEXT
    );
  `);

  // Ensure co-occurrence table exists
  db.exec(`
    CREATE TABLE IF NOT EXISTS entity_co_occurrences (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      entity_a TEXT NOT NULL, entity_a_type TEXT NOT NULL,
      entity_b TEXT NOT NULL, entity_b_type TEXT NOT NULL,
      co_occurrence_count INTEGER DEFAULT 1,
      sample_context TEXT
    );
  `);

  // Clear previous data for this mode only
  db.prepare('DELETE FROM graph_signals WHERE graph_mode = ?').run(mode);
  // Temporal/copresence/dialogue — clear all (shared across modes for now)
  db.exec('DELETE FROM temporal_positions');
  db.exec('DELETE FROM scene_copresence');
  db.exec('DELETE FROM dialogue_stats');
  db.exec('DELETE FROM dialogue_edges');

  const scriptLength = scriptText.length;

  console.log(`\nGRAPH ENGINE — mode: ${mode.toUpperCase()}`);
  console.log(`${'='.repeat(60)}\n`);

  // ─── 0. Pre-compute: dialogue edges + co-occurrences ───
  // Parse dialogue BEFORE graph build so dialogue edges are available as graph edges
  const { parseDialogue, buildDialogueEdges: buildDEdges, buildDialogueStats } = await import('../discover/dialogue-parser.js');

  let knownChars: string[] = [];
  try {
    knownChars = (db.prepare('SELECT name FROM characters').all() as Array<{ name: string }>)
      .map((c) => c.name);
  } catch { /* table may not exist */ }
  if (knownChars.length === 0) {
    try {
      knownChars = (db.prepare("SELECT entity_name FROM entity_registry WHERE entity_type = 'character'").all() as Array<{ entity_name: string }>)
        .map((c) => c.entity_name);
    } catch { /* table may not exist */ }
  }

  const dialogueLines = parseDialogue(scriptText, knownChars);
  const dEdges = buildDEdges(dialogueLines);
  const dialogueStats = buildDialogueStats(dialogueLines, dEdges);

  // Store dialogue edges + stats (both modes — needed for graph edges)
  for (const stat of dialogueStats) {
    insertDialogueStat(db, stat.entityName, stat.lineCount, stat.wordCount,
      stat.uniqueAddressees, stat.addresseeList);
  }
  for (const edge of dEdges) {
    insertDialogueEdge(db, edge.speaker, edge.addressee, edge.exchangeCount, edge.sampleContext);
  }

  // ─── 0b. Compute emotion edges from dialogue (regex-based, free) ───
  db.exec('DELETE FROM emotion_edges');
  const emotionCount = computeEmotionEdges(db, dialogueLines, dEdges, scriptText);
  if (emotionCount > 0) {
    console.log(`  ${emotionCount} emotion edges computed from dialogue\n`);
  }

  // Compute co-occurrences from script text if table is empty
  const coCount = (db.prepare('SELECT COUNT(*) as c FROM entity_co_occurrences').get() as { c: number }).c;
  if (coCount === 0) {
    console.log('  Pre-computing co-occurrences from script text...');
    computeCoOccurrences(db, scriptText);
    const newCoCount = (db.prepare('SELECT COUNT(*) as c FROM entity_co_occurrences').get() as { c: number }).c;
    console.log(`  ${newCoCount} co-occurrence pairs found\n`);
  }

  // ─── 1. Build graph from DB data ────────────────────────
  const graph = mode === 'canon' ? buildGraphFromCanon(db) : buildGraphFromDb(db);
  console.log(`Graph loaded: ${graph.nodes.size} nodes, ${graph.edges.length} edges\n`);

  if (graph.nodes.size === 0) {
    console.log('No graph data found. Ensure entities are extracted first.\n');
    return {
      mode, graph, nodeCount: 0, edgeCount: 0,
      signals: 0, temporalCount: 0, copresenceCount: 0,
      dialogueLines: 0, dialogueEdges: 0,
    };
  }

  // ─── 2. PageRank ─────────────────────────────────────────
  const prRanked = rankedPageRank(graph);
  console.log(`STRUCTURAL IMPORTANCE (PageRank)`);
  for (let i = 0; i < Math.min(15, prRanked.length); i++) {
    const r = prRanked[i];
    const bar = '\u2588'.repeat(Math.round(r.score * 200));
    console.log(`  ${String(i + 1).padStart(2)}. ${r.name.padEnd(25)} ${r.score.toFixed(4)}  ${bar}`);
  }
  console.log();

  // ─── 3. Betweenness Centrality ───────────────────────────
  const betweenness = computeBetweenness(graph);
  const betRanked = Array.from(betweenness.entries())
    .map(([name, score]) => ({ name, score }))
    .sort((a, b) => b.score - a.score);

  console.log(`BRIDGE CHARACTERS (Betweenness Centrality)`);
  for (let i = 0; i < Math.min(10, betRanked.length); i++) {
    const r = betRanked[i];
    if (r.score < 0.001) break;
    console.log(`  ${String(i + 1).padStart(2)}. ${r.name.padEnd(25)} ${r.score.toFixed(4)}`);
  }
  console.log();

  // ─── 4. Degree Centrality ────────────────────────────────
  const degreeCentrality = computeDegreeCentrality(graph);

  // ─── 5. Community Detection ──────────────────────────────
  const communityLabels = detectCommunities(graph);
  const communities = getCommunityList(communityLabels);

  console.log(`COMMUNITIES (auto-detected: ${communities.length} clusters)`);
  for (let i = 0; i < communities.length; i++) {
    const c = communities[i];
    if (c.size < 2) continue;
    const label = String.fromCharCode(65 + i);
    console.log(`  Cluster ${label} (${c.size}): ${c.members.join(', ')}`);
  }
  console.log();

  // ─── 6. Temporal Positioning ─────────────────────────────
  // Load structures (handle missing table)
  let structures: Array<{ id: string; title: string; idx: number }> = [];
  try {
    structures = db.prepare('SELECT id, title, idx FROM structure ORDER BY idx').all() as typeof structures;
  } catch { /* table may not exist */ }
  const segBoundaries = buildSegmentBoundaries(scriptText, structures);

  // Build entity list from available source
  let entityList: Array<{ id: string; name: string; type: string }> = [];
  try {
    entityList = (db.prepare('SELECT entity_id, entity_name, entity_type FROM entity_mentions').all() as Array<{
      entity_id: string; entity_name: string; entity_type: string;
    }>).map((e) => ({ id: e.entity_id, name: e.entity_name, type: e.entity_type }));
  } catch { /* table may not exist */ }

  // Fallback to entity_registry if entity_mentions is empty/missing
  if (entityList.length === 0) {
    try {
      entityList = (db.prepare('SELECT entity_name, entity_type FROM entity_registry').all() as Array<{
        entity_name: string; entity_type: string;
      }>).map((e) => ({ id: e.entity_name, name: e.entity_name, type: e.entity_type }));
    } catch { /* table may not exist */ }
  }

  const temporal = computeTemporalPositions(scriptText, entityList, segBoundaries);

  // Store temporal positions (both modes — narrative engine reads these)
  for (const t of temporal) {
    insertTemporalPosition(db, t.entityId, t.entityName, t.entityType,
      t.firstOffset, t.lastOffset, t.peakOffset, t.presenceRatio,
      t.firstSegment, t.peakSegment, t.lastSegment);
  }

  console.log(`TIMELINE`);
  const timelineChars = temporal
    .filter((t) => t.entityType === 'character' && t.firstOffset >= 0)
    .sort((a, b) => a.firstOffset - b.firstOffset);

  const barWidth = 50;
  console.log(`  ${''.padEnd(22)} 0%${''.padEnd(barWidth / 2 - 5)}50%${''.padEnd(barWidth / 2 - 5)}100%`);
  for (const t of timelineChars) {
    const startPct = t.firstOffset / scriptLength;
    const endPct = t.lastOffset / scriptLength;
    const peakPct = t.peakOffset / scriptLength;

    const startCol = Math.round(startPct * barWidth);
    const endCol = Math.round(endPct * barWidth);
    const peakCol = Math.round(peakPct * barWidth);

    let bar = '';
    for (let i = 0; i < barWidth; i++) {
      if (i === peakCol) bar += '\u2593';
      else if (i >= startCol && i <= endCol) bar += '\u2591';
      else bar += ' ';
    }

    console.log(`  ${t.entityName.padEnd(22)} ${bar}  span=${(t.presenceRatio * 100).toFixed(0)}%`);
  }
  console.log();

  // ─── 7. Scene Co-presence ────────────────────────────────
  const copresence = computeSceneCopresence(scriptText, entityList, segBoundaries);
  const sceneSummaries = getSceneSummaries(copresence);

  // Store scene co-presence (both modes — narrative engine reads these)
  for (const cp of copresence) {
    insertSceneCopresence(db, cp.structureId, cp.structureTitle,
      cp.entityId, cp.entityName, cp.entityType, cp.mentionCount);
  }

  console.log(`SCENE CO-PRESENCE`);
  for (const scene of sceneSummaries) {
    const charEntities = scene.entities
      .filter((e) => e.type === 'character')
      .slice(0, 6);
    if (charEntities.length === 0) continue;
    console.log(`  ${scene.scene}: ${charEntities.map((e) => `${e.name}(${e.mentions})`).join(', ')}`);
  }
  console.log();

  // ─── 8. Dialogue Analysis (already computed in pre-step) ─
  console.log(`DIALOGUE ANALYSIS (${dialogueLines.length} lines parsed)`);
  if (dialogueStats.length > 0) {
    console.log(`  Speaking Characters:`);
    for (const s of dialogueStats.slice(0, 10)) {
      console.log(`    ${s.entityName.padEnd(22)} ${s.lineCount} lines, ${s.wordCount} words, talks to ${s.uniqueAddressees} others`);
    }
    console.log();
    if (dEdges.length > 0) {
      console.log(`  Dialogue Pairs:`);
      for (const e of dEdges.slice(0, 10)) {
        console.log(`    ${e.speaker} \u2194 ${e.addressee}: ${e.exchangeCount} exchanges`);
      }
    }
  } else {
    console.log(`  No dialogue patterns detected`);
  }
  console.log();

  // ─── 9. 5-Factor Importance ──────────────────────────────
  const prScores = new Map(prRanked.map((r) => [r.name, r.score]));
  let charRoles = new Map<string, string>();
  try {
    charRoles = new Map(
      (db.prepare('SELECT name, role FROM characters').all() as Array<{ name: string; role: string }>)
        .map((c) => [c.name, c.role] as [string, string])
    );
  } catch { /* table may not exist */ }

  const importanceInputs = entityList.map((e) => ({
    entityId: e.id,
    entityName: e.name,
    entityType: e.type,
    entityRole: charRoles.get(e.name) ?? undefined,
    pagerank: prScores.get(e.name) ?? 0,
    degreeCentrality: degreeCentrality.get(e.name) ?? 0,
    temporalPresence: temporal.find((t) => t.entityId === e.id)?.presenceRatio ?? 0,
  }));

  const importanceResults = computeImportance(importanceInputs);
  importanceResults.sort((a, b) => b.composite - a.composite);

  // Store graph signals with mode tag
  for (const imp of importanceResults) {
    const communityId = communityLabels.get(imp.entityName) ?? 'none';
    insertGraphSignal(db, imp.entityId, imp.entityName,
      prScores.get(imp.entityName) ?? 0,
      betweenness.get(imp.entityName) ?? 0,
      degreeCentrality.get(imp.entityName) ?? 0,
      communityId, imp.composite, mode);
  }

  console.log(`COMPOSITE IMPORTANCE (5-factor)`);
  console.log(`  ${'Entity'.padEnd(22)} ${'Score'.padEnd(7)} ${'PR'.padEnd(6)} ${'Conn'.padEnd(6)} ${'Time'.padEnd(6)} ${'Type'.padEnd(6)} ${'Sem'.padEnd(5)}`);
  console.log(`  ${'─'.repeat(60)}`);
  for (const r of importanceResults.slice(0, 15)) {
    console.log(`  ${r.entityName.padEnd(22)} ${r.composite.toFixed(3).padEnd(7)} ${r.factors.pagerank.toFixed(2).padEnd(6)} ${r.factors.connections.toFixed(2).padEnd(6)} ${r.factors.temporal.toFixed(2).padEnd(6)} ${r.factors.typeWeight.toFixed(2).padEnd(6)} ${r.factors.semantic.toFixed(2)}`);
  }

  console.log(`\n${'='.repeat(60)}`);
  console.log(`Graph engine (${mode}) complete. Data stored in DB.`);
  console.log(`  Graph signals: ${importanceResults.length} (mode: ${mode})`);
  console.log(`  Temporal positions: ${temporal.filter((t) => t.firstOffset >= 0).length}`);
  console.log(`  Scene co-presence: ${copresence.length}`);
  console.log(`  Dialogue lines: ${dialogueLines.length}`);
  console.log(`  Dialogue edges: ${dEdges.length}`);
  console.log(`${'='.repeat(60)}`);

  return {
    mode,
    graph,
    nodeCount: graph.nodes.size,
    edgeCount: graph.edges.length,
    signals: importanceResults.length,
    temporalCount: temporal.filter((t) => t.firstOffset >= 0).length,
    copresenceCount: copresence.length,
    dialogueLines: dialogueLines.length,
    dialogueEdges: dEdges.length,
  };
}

// ─── Co-occurrence computation from script text ─────────

/**
 * Compute entity co-occurrences from script text using a proximity window.
 * Adapted from db-pipeline.ts buildGraphData() — same algorithm, self-contained.
 *
 * Algorithm:
 *   1. Index all entity mention offsets in script text (case-insensitive)
 *   2. For each entity pair, count mentions within WINDOW chars
 *   3. Store pairs with ≥ MIN_COUNT co-occurrences
 */
function computeCoOccurrences(
  db: Database.Database,
  scriptText: string
): void {
  const WINDOW = 400;     // chars (~100 tokens)
  const MIN_COUNT = 2;    // minimum co-occurrences to count as an edge

  // Load entity list from registry
  let entities: Array<{ name: string; type: string }> = [];
  try {
    entities = db.prepare('SELECT entity_name as name, entity_type as type FROM entity_registry').all() as Array<{ name: string; type: string }>;
  } catch { return; }

  if (entities.length === 0) return;

  // Index mention offsets for each entity
  const lowerScript = scriptText.toLowerCase();
  const entityOffsets: Array<{ name: string; type: string; offsets: number[] }> = [];

  for (const e of entities) {
    const lowerName = e.name.toLowerCase();
    if (lowerName.length < 2) continue; // skip single-char entities
    const offsets: number[] = [];
    let pos = 0;
    while (pos < lowerScript.length) {
      const idx = lowerScript.indexOf(lowerName, pos);
      if (idx === -1) break;
      offsets.push(idx);
      pos = idx + lowerName.length;
    }
    if (offsets.length > 0) {
      entityOffsets.push({ name: e.name, type: e.type, offsets });
    }
  }

  // Pairwise co-occurrence counting
  const insert = db.prepare(
    `INSERT INTO entity_co_occurrences (entity_a, entity_a_type, entity_b, entity_b_type, co_occurrence_count, sample_context)
     VALUES (?, ?, ?, ?, ?, ?)`
  );

  const insertMany = db.transaction(() => {
    for (let i = 0; i < entityOffsets.length; i++) {
      const a = entityOffsets[i];
      for (let j = i + 1; j < entityOffsets.length; j++) {
        const b = entityOffsets[j];
        if (a.name === b.name) continue;

        // Skip if one name is a substring of the other (avoid self-correlation)
        const aLower = a.name.toLowerCase();
        const bLower = b.name.toLowerCase();
        if (aLower.includes(bLower) || bLower.includes(aLower)) continue;

        let count = 0;
        let sampleOffset = -1;

        // Use sorted merge approach for efficiency
        let bi = 0;
        for (const offA of a.offsets) {
          // Advance bi to the first b offset that could be within window
          while (bi < b.offsets.length && b.offsets[bi] < offA - WINDOW) bi++;
          // Count all b offsets within window
          for (let k = bi; k < b.offsets.length && b.offsets[k] <= offA + WINDOW; k++) {
            count++;
            if (sampleOffset === -1) sampleOffset = Math.min(offA, b.offsets[k]);
          }
        }

        if (count >= MIN_COUNT) {
          const sample = sampleOffset >= 0
            ? scriptText.slice(sampleOffset, sampleOffset + 200).trim()
            : undefined;
          // Sort names for consistent key ordering
          const [first, second] = [a, b].sort((x, y) => x.name.localeCompare(y.name));
          insert.run(first.name, first.type, second.name, second.type, count, sample ?? null);
        }
      }
    }
  });

  insertMany();
}

// ─── Emotion edge computation from dialogue (regex-based) ─────

/** Emotion lexicon — same 7 labels used in narrative engine emotional throughline */
const DIALOGUE_EMOTION_LEXICON: Record<string, RegExp> = {
  hostile: /\b(kill|fight|attack|destroy|hate|rage|fury|anger|threat|betray|enemy|war|blood|death|die|murder|cruel|violent|slash|stab|shoot|punch|smash|wrath|scream|yell|snarl|growl|glare|clench|weapon|blade|gun|wound|hurt|suffer|curse|damn|hostile|confront|clash|strike|shatter|explode|burn)\b/gi,
  tense: /\b(fear|afraid|danger|risk|trap|escape|chase|flee|panic|worry|desperate|urgent|shock|gasp|tremble|sweat|nerve|dread|anxiety|suspense|cornered|tense|stalk|lurk|frozen|strain|squeeze|brace|clutch|wary|uneasy|ominous|foreboding|threaten|menace|loom|prowl)\b/gi,
  fearful: /\b(terror|horror|nightmare|scream|dark|shadow|monster|haunt|shiver|chill|fright|petrified|helpless|doom|abyss|void|phantom|specter|sinister)\b/gi,
  warm: /\b(love|kiss|embrace|tender|comfort|joy|happy|hug|caress|cherish|adore|devotion|affection|warmth|reunite|forgive|healing|soothe|cradle|nestle)\b/gi,
  playful: /\b(joke|tease|play|fun|grin|wink|dance|skip|tickle|giggle|silly|mischief|prank|game|laugh|chuckle|amuse|delight|romp)\b/gi,
  reverent: /\b(sacred|divine|pray|worship|awe|wonder|miracle|holy|blessing|ancient|ritual|spirit|solemn|humble|grace|cathedral|temple|altar|ceremony|sanctity)\b/gi,
};

/**
 * Classify dialogue lines by emotion and store as emotion_edges.
 * Uses regex lexicon — fast, free, pattern-based.
 */
function computeEmotionEdges(
  db: Database.Database,
  dialogueLines: Array<{ speaker: string; text: string; offset: number }>,
  dialogueEdges: Array<{ speaker: string; addressee: string; exchangeCount: number; sampleContext: string }>,
  scriptText?: string
): number {
  if (dialogueLines.length === 0) return 0;

  // Sort lines by offset to pair speakers with addressees
  const sorted = [...dialogueLines].sort((a, b) => a.offset - b.offset);
  const EXCHANGE_WINDOW = 1000;
  const CONTEXT_RADIUS = 200; // chars around dialogue to scan for emotion cues

  // Classify emotion using both dialogue text AND surrounding narrative context
  function classifyEmotion(text: string, offset: number): { emotion: string; confidence: number } {
    // Build combined text: dialogue + surrounding narrative
    let combined = text;
    if (scriptText) {
      const start = Math.max(0, offset - CONTEXT_RADIUS);
      const end = Math.min(scriptText.length, offset + text.length + CONTEXT_RADIUS);
      combined = scriptText.slice(start, end);
    }

    let bestEmotion = 'neutral';
    let bestScore = 0;

    for (const [emotion, pattern] of Object.entries(DIALOGUE_EMOTION_LEXICON)) {
      pattern.lastIndex = 0;
      const matches = combined.match(pattern);
      const score = matches ? matches.length : 0;
      if (score > bestScore) {
        bestScore = score;
        bestEmotion = emotion;
      }
    }

    const confidence = bestScore > 0 ? Math.min(bestScore / 3, 1.0) : 0.3;
    return { emotion: bestEmotion, confidence };
  }

  // Build emotion edges from consecutive dialogue pairs
  const pairEmotions = new Map<string, Array<{ emotion: string; confidence: number; sample: string }>>();

  for (let i = 0; i < sorted.length - 1; i++) {
    const a = sorted[i];
    const b = sorted[i + 1];
    if (a.speaker === b.speaker) continue;
    if (b.offset - a.offset > EXCHANGE_WINDOW) continue;

    const { emotion, confidence } = classifyEmotion(a.text, a.offset);
    const [s1, s2] = [a.speaker, b.speaker].sort();
    const key = `${s1}||${s2}`;

    if (!pairEmotions.has(key)) pairEmotions.set(key, []);
    pairEmotions.get(key)!.push({ emotion, confidence, sample: a.text.slice(0, 200) });
  }

  // Aggregate per pair: pick dominant emotion
  let count = 0;
  for (const [key, emotions] of pairEmotions) {
    const [speaker, addressee] = key.split('||');

    // Count emotions per label
    const counts: Record<string, number> = {};
    for (const e of emotions) {
      counts[e.emotion] = (counts[e.emotion] ?? 0) + 1;
    }

    // For each non-neutral emotion with enough occurrences, create an edge
    for (const [emotion, cnt] of Object.entries(counts)) {
      if (emotion === 'neutral') continue;
      if (cnt < 1) continue;

      const confidence = cnt / emotions.length;
      const sample = emotions.find(e => e.emotion === emotion)?.sample ?? '';
      insertEmotionEdge(db, speaker, addressee, emotion, confidence, sample);
      count++;
    }
  }

  return count;
}
