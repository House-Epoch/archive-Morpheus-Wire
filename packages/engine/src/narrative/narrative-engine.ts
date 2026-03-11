/**
 * Narrative Engine — Story Intelligence Layer
 * =============================================
 * Analyzes a script's narrative structure by computing:
 *
 *   1. TENSION CURVE — dramatic intensity across the story (from emotion edges,
 *      copresence density, dialogue patterns, entity clustering)
 *   2. NARRATIVE ANCHORS — key story moments: turning points, climaxes, revelations
 *      (from tension spikes, entity introduction/exit, conflict pivots)
 *   3. SCENE BEATS — what each scene does narratively (exposition, rising action,
 *      climax, resolution) + tension level + dominant emotion
 *   4. CHARACTER ARCS — trajectory per character (growth/fall/static/cyclical),
 *      agency score, turning point identification
 *   5. STORY ROLES — functional role classification (protagonist, antagonist,
 *      mentor, foil, catalyst) from graph signals + temporal + dialogue
 *   6. CONFLICT PAIRS — tracked conflicts from hostile/tense emotion edges
 *   7. THEMATIC THREADS — LLM-assisted theme extraction mapped to characters
 *
 * The engine is primarily PROGRAMMATIC — computing from existing graph data.
 * LLM calls are used sparingly for classification that needs narrative understanding.
 *
 * Runs AFTER: Source Graph, World Synthesis, Enrich Profile
 * Reads FROM: graph_signals, temporal_positions, scene_copresence,
 *             emotion_edges, dialogue_stats, entity_actions, entity_profiles, world_params
 * Writes TO:  tension_curve, narrative_anchors, scene_beats, character_arcs,
 *             story_roles, conflict_pairs, thematic_threads
 */

import type Database from 'better-sqlite3';
import { chat } from '../api/claude-cli.js';

// ─── Result Type ────────────────────────────────────────────

export interface NarrativeEngineResult {
  tensionPoints: number;
  anchors: number;
  sceneBeats: number;
  characterArcs: number;
  storyRoles: number;
  conflictPairs: number;
  thematicThreads: number;
  emotionalThroughline: number;
  pacingRhythm: number;
  narrativeProfile: number;
  durationMs: number;
  errors: string[];
}

// ─── Internal Types ─────────────────────────────────────────

interface TemporalRow {
  entity_name: string;
  entity_type: string;
  first_offset: number;
  last_offset: number;
  peak_offset: number;
  presence_ratio: number;
  first_segment: string;
  peak_segment: string;
  last_segment: string;
}

interface GraphRow {
  entity_name: string;
  pagerank: number;
  betweenness: number;
  degree_centrality: number;
  community_id: string;
  importance_composite: number;
}

interface EmotionRow {
  speaker: string;
  addressee: string;
  emotion: string;
  confidence: number;
}

interface DialogueRow {
  entity_name: string;
  line_count: number;
  word_count: number;
  unique_addressees: number;
}

interface CopresenceRow {
  structure_id: string;
  structure_title: string;
  entity_name: string;
  entity_type: string;
  mention_count: number;
}

interface ActionRow {
  entity_name: string;
  verb: string;
  object: string | null;
  offset: number | null;
}

interface ProfileRow {
  entity_name: string;
  field_name: string;
  field_value: string | null;
}

// ─── Stopword Filter ────────────────────────────────────────
// Common English words that get falsely extracted as entities.
// Applied before narrative analysis to remove noise.

const ENTITY_STOPWORDS = new Set([
  // Common verbs / actions
  'is', 'are', 'was', 'were', 'be', 'been', 'being', 'have', 'has', 'had',
  'do', 'does', 'did', 'will', 'would', 'could', 'should', 'may', 'might',
  'come', 'go', 'get', 'got', 'make', 'made', 'take', 'took', 'give', 'gave',
  'say', 'said', 'tell', 'told', 'know', 'knew', 'think', 'thought',
  'see', 'saw', 'look', 'find', 'found', 'want', 'need', 'use', 'try',
  'work', 'call', 'keep', 'let', 'put', 'set', 'run', 'move', 'live',
  'wait', 'waited', 'waiting', 'watch', 'watched', 'watching',
  'turn', 'start', 'show', 'hear', 'play', 'stand', 'open', 'close',
  'hold', 'bring', 'brought', 'leave', 'left', 'feel', 'felt', 'seem',
  // Common nouns that aren't story entities
  'hand', 'hands', 'eye', 'eyes', 'head', 'face', 'body', 'arm', 'arms',
  'leg', 'legs', 'foot', 'feet', 'finger', 'fingers', 'ear', 'ears',
  'nose', 'mouth', 'hair', 'skin', 'back', 'heart', 'mind',
  'time', 'day', 'night', 'morning', 'evening', 'year', 'moment',
  'way', 'thing', 'things', 'part', 'place', 'point', 'end',
  'door', 'room', 'house', 'floor', 'wall', 'window', 'table', 'chair',
  'water', 'air', 'fire', 'light', 'dark', 'sound', 'voice',
  'man', 'woman', 'girl', 'boy', 'child', 'people', 'person',
  'word', 'words', 'name', 'side', 'line', 'rest',
  // Common adjectives / adverbs
  'long', 'small', 'large', 'big', 'old', 'new', 'good', 'bad',
  'first', 'last', 'next', 'few', 'much', 'many', 'little',
  'right', 'wrong', 'sure', 'real', 'own', 'enough',
  // Pronouns / determiners / conjunctions
  'something', 'nothing', 'everything', 'anything',
  'together', 'away', 'still', 'even', 'just', 'though', 'yet',
  // Screenplay format words
  'cut', 'int', 'ext', 'cont', 'fade', 'dissolve', 'angle',
  'shot', 'close', 'wide', 'pan', 'title', 'scene', 'act',
  'episode', 'section', 'chapter', 'page', 'note', 'beat',
  // Common false-positive entities from this pipeline
  'attention', 'dress', 'surface', 'post', 'sign', 'matter',
  'sense', 'order', 'power', 'change', 'reason', 'kind', 'sort',
  // Temporal / adverb / manner words that slip through as entities
  'tonight', 'today', 'tomorrow', 'yesterday', 'now', 'then', 'later',
  'slowly', 'quickly', 'quietly', 'softly', 'suddenly', 'carefully',
  'finally', 'already', 'nearly', 'barely', 'simply', 'gently',
  'great', 'outside', 'inside', 'above', 'below', 'beneath', 'beyond',
  'between', 'behind', 'before', 'after', 'around', 'across', 'along',
  'forward', 'toward', 'towards', 'against', 'without', 'within',
]);

// Pattern-based suffix filters — catch noise entities without hardcoding names
const NOISE_SUFFIXES = /^.+(tion|ment|ness|ity|ance|ence|ure|ism|ful|less|ous|ive|able|ible|ly|ing|ment)$/i;

export function isStopwordEntity(name: string): boolean {
  const lower = name.toLowerCase();
  // Direct stopword match
  if (ENTITY_STOPWORDS.has(lower)) return true;
  // Single-word entities only — multi-word names are likely real entities
  if (name.includes(' ')) return false;
  // Too short (≤3 chars) — unlikely to be a meaningful entity name
  if (lower.length <= 3) return true;
  // Single-word entity matching common English word suffixes (abstract nouns, adjectives, adverbs)
  if (NOISE_SUFFIXES.test(lower)) return true;
  return false;
}

function filterStopwords<T extends { entity_name: string }>(rows: T[]): T[] {
  return rows.filter(r => !isStopwordEntity(r.entity_name));
}

/**
 * Deduplicate entities that are substrings of other entities.
 * E.g., "Watanabe" merges into "Dr. Watanabe" — keeps the longer canonical form.
 * Rewrites entity_name in-place on all rows so downstream analysis uses one identity.
 */
function deduplicateEntities<T extends { entity_name: string }>(rows: T[]): { rows: T[]; mergeMap: Map<string, string> } {
  // Collect unique names (case-insensitive)
  const names = [...new Set(rows.map(r => r.entity_name))];
  const mergeMap = new Map<string, string>(); // short → canonical

  // Check if short name appears as a whole word within the longer name
  // E.g., "Watanabe" is a whole word in "Dr. Watanabe" but "Lyra" is NOT in "Lyran"
  function isWholeWordIn(short: string, long: string): boolean {
    const escaped = short.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    return new RegExp(`\\b${escaped}\\b`, 'i').test(long);
  }

  for (let i = 0; i < names.length; i++) {
    const a = names[i];
    if (mergeMap.has(a)) continue;
    for (let j = 0; j < names.length; j++) {
      if (i === j) continue;
      const b = names[j];
      if (mergeMap.has(b)) continue;
      // Short name must be a whole word within the longer name
      if (b.length > a.length && isWholeWordIn(a, b)) {
        mergeMap.set(a, b); // a is short form, b is canonical
        break;
      }
      if (a.length > b.length && isWholeWordIn(b, a)) {
        mergeMap.set(b, a); // b is short form, a is canonical
      }
    }
  }

  if (mergeMap.size > 0) {
    for (const row of rows) {
      const canonical = mergeMap.get(row.entity_name);
      if (canonical) row.entity_name = canonical;
    }
    console.log(`    Merged ${mergeMap.size} alias entities: ${[...mergeMap.entries()].map(([k, v]) => `${k} → ${v}`).join(', ')}`);
  }

  return { rows, mergeMap };
}

/**
 * Fix entity names with duplicated tokens.
 * Pattern: "Dr. Watanabe Watanabe" → "Dr. Watanabe" (last word duplicates an earlier word).
 * Applied before all narrative analysis.
 */
function fixDuplicateNameTokens<T extends { entity_name: string }>(rows: T[]): T[] {
  let fixCount = 0;
  for (const row of rows) {
    const words = row.entity_name.split(/\s+/);
    if (words.length < 2) continue;
    const lastWord = words[words.length - 1].toLowerCase();
    // Check if last word appears earlier in the name (case-insensitive)
    for (let i = 0; i < words.length - 1; i++) {
      if (words[i].toLowerCase() === lastWord) {
        const fixed = words.slice(0, words.length - 1).join(' ');
        row.entity_name = fixed;
        fixCount++;
        break;
      }
    }
  }
  if (fixCount > 0) {
    console.log(`    Fixed ${fixCount} entities with duplicate name tokens`);
  }
  return rows;
}

function safeCountTable(db: Database.Database, table: string): number {
  try {
    const row = db.prepare(`SELECT COUNT(*) as count FROM ${table}`).get() as { count: number };
    return row.count;
  } catch { return 0; }
}

// ─── Main Engine ────────────────────────────────────────────

export interface NarrativeEngineOptions {
  /** When true, only re-run LLM passes (scene beats, story roles, arcs, themes, profile).
   *  Programmatic passes (tension, emotion, pacing, conflicts, anchors) are skipped. */
  llmOnly?: boolean;
}

export async function runNarrativeEngine(
  db: Database.Database,
  scriptText: string,
  options?: NarrativeEngineOptions
): Promise<NarrativeEngineResult> {
  const llmOnly = options?.llmOnly ?? false;
  const startTime = Date.now();
  const result: NarrativeEngineResult = {
    tensionPoints: 0, anchors: 0, sceneBeats: 0,
    characterArcs: 0, storyRoles: 0, conflictPairs: 0,
    thematicThreads: 0, emotionalThroughline: 0, pacingRhythm: 0,
    narrativeProfile: 0, durationMs: 0, errors: [],
  };

  const modeLabel = llmOnly ? 'LLM-Only Recomputation' : 'Story Intelligence Analysis';
  console.log(`\n${'═'.repeat(60)}`);
  console.log(`NARRATIVE ENGINE — ${modeLabel}`);
  console.log(`${'═'.repeat(60)}\n`);

  // ─── Ensure tables exist ────────────────────────────────
  ensureNarrativeTables(db);

  // ─── Clear previous narrative data ──────────────────────
  if (llmOnly) {
    // LLM-only mode: only clear LLM-dependent tables
    db.exec(`
      DELETE FROM scene_beats;
      DELETE FROM character_arcs;
      DELETE FROM story_roles;
      DELETE FROM thematic_threads;
      DELETE FROM narrative_profile;
    `);
  } else {
    // Full mode: clear everything
    db.exec(`
      DELETE FROM tension_curve;
      DELETE FROM narrative_anchors;
      DELETE FROM scene_beats;
      DELETE FROM character_arcs;
      DELETE FROM story_roles;
      DELETE FROM conflict_pairs;
      DELETE FROM thematic_threads;
      DELETE FROM emotional_throughline;
      DELETE FROM pacing_rhythm;
      DELETE FROM narrative_profile;
    `);
  }

  // ─── Load all evidence ──────────────────────────────────
  console.log('  [1/10] Loading evidence from graph tables...');
  const rawTemporal = loadTable<TemporalRow>(db, 'SELECT * FROM temporal_positions ORDER BY first_offset');
  const rawGraph = loadTable<GraphRow>(db, 'SELECT * FROM graph_signals ORDER BY importance_composite DESC');
  const emotions = loadTable<EmotionRow>(db, 'SELECT * FROM emotion_edges ORDER BY confidence DESC');
  const rawDialogue = loadTable<DialogueRow>(db, 'SELECT * FROM dialogue_stats ORDER BY line_count DESC');
  const copresence = loadTable<CopresenceRow>(db, 'SELECT * FROM scene_copresence ORDER BY structure_id, mention_count DESC');
  const actions = loadTable<ActionRow>(db, 'SELECT * FROM entity_actions ORDER BY entity_name');
  const profiles = loadTable<ProfileRow>(db, "SELECT * FROM entity_profiles WHERE field_value IS NOT NULL AND field_value != ''");

  // ─── Apply stopword filter ──────────────────────────────
  const temporal = filterStopwords(rawTemporal);
  const graph = filterStopwords(rawGraph);
  const dialogue = filterStopwords(rawDialogue);
  const filteredCount = (rawTemporal.length - temporal.length) + (rawGraph.length - graph.length) + (rawDialogue.length - dialogue.length);
  if (filteredCount > 0) {
    console.log(`    Filtered ${filteredCount} stopword entities from analysis`);
  }

  // ─── Fix duplicate-token entity names ──────────────────
  fixDuplicateNameTokens(temporal);
  fixDuplicateNameTokens(graph);
  fixDuplicateNameTokens(dialogue);

  // ─── Deduplicate alias entities ────────────────────────
  // Merges short-form names into canonical longer forms (e.g., "Watanabe" → "Dr. Watanabe")
  const { mergeMap } = deduplicateEntities(temporal);
  // Apply same merge map to other arrays for consistency
  for (const row of graph) {
    const canonical = mergeMap.get(row.entity_name);
    if (canonical) row.entity_name = canonical;
  }
  for (const row of dialogue) {
    const canonical = mergeMap.get(row.entity_name);
    if (canonical) row.entity_name = canonical;
  }

  const scriptLen = scriptText.length;

  console.log(`    temporal: ${temporal.length}, graph: ${graph.length}, emotions: ${emotions.length}`);
  console.log(`    dialogue: ${dialogue.length}, copresence: ${copresence.length}, actions: ${actions.length}`);
  console.log(`    profiles: ${profiles.length}`);
  console.log();

  if (graph.length === 0) {
    console.log('  No graph data found. Run the graph engine first.\n');
    result.durationMs = Date.now() - startTime;
    return result;
  }

  // ═══ PROGRAMMATIC STEPS (skipped in llmOnly mode) ═════════
  if (!llmOnly) {
    // ═══ STEP 1: TENSION CURVE ════════════════════════════════
    console.log('  [2/10] Computing tension curve...');
    result.tensionPoints = computeTensionCurve(db, scriptText, temporal, emotions, copresence, dialogue);
    console.log(`    ${result.tensionPoints} tension points mapped\n`);

    // ═══ STEP 2: EMOTIONAL THROUGHLINE ═════════════════════════
    console.log('  [3/10] Computing emotional throughline...');
    result.emotionalThroughline = computeEmotionalThroughline(db, scriptText, temporal, emotions);
    console.log(`    ${result.emotionalThroughline} emotion slices mapped\n`);

    // ═══ STEP 3: PACING RHYTHM ════════════════════════════════
    console.log('  [4/10] Computing pacing rhythm...');
    result.pacingRhythm = computePacingRhythm(db, scriptText, temporal, dialogue, actions);
    console.log(`    ${result.pacingRhythm} pacing slices mapped\n`);

    // ═══ STEP 4: CONFLICT PAIRS ═══════════════════════════════
    console.log('  [5/10] Detecting conflict pairs...');
    result.conflictPairs = computeConflictPairs(db, emotions);
    console.log(`    ${result.conflictPairs} conflict pairs detected\n`);
  } else {
    console.log('  [SKIP] Programmatic steps (tension, emotion, pacing, conflicts) — llmOnly mode\n');
    // Load existing counts from DB for summary
    result.tensionPoints = safeCountTable(db, 'tension_curve');
    result.emotionalThroughline = safeCountTable(db, 'emotional_throughline');
    result.pacingRhythm = safeCountTable(db, 'pacing_rhythm');
    result.conflictPairs = safeCountTable(db, 'conflict_pairs');
  }

  // ═══ LLM STEPS (always run) ═══════════════════════════════

  // ═══ STEP 5: SCENE BEATS + STORY ROLES (LLM) ═════════════
  console.log('  [6/10] Classifying scene beats + story roles (LLM)...');
  const llmNarrative = await classifyNarrativeElements(db, scriptText, graph, temporal, dialogue, copresence, actions, profiles);
  result.sceneBeats = llmNarrative.sceneBeats;
  result.storyRoles = llmNarrative.storyRoles;
  console.log(`    ${result.sceneBeats} scene beats classified`);
  console.log(`    ${result.storyRoles} story roles assigned\n`);

  if (!llmOnly) {
    // ═══ STEP 6: NARRATIVE ANCHORS ════════════════════════════
    console.log('  [7/10] Detecting narrative anchors...');
    result.anchors = computeNarrativeAnchors(db, scriptText, temporal, graph);
    console.log(`    ${result.anchors} anchors detected\n`);
  } else {
    result.anchors = safeCountTable(db, 'narrative_anchors');
  }

  // ═══ STEP 8: CHARACTER ARCS + THEMES ══════════════════════
  console.log('  [8/10] Computing character arcs + themes...');
  result.characterArcs = await computeCharacterArcs(db, scriptText, graph, temporal, dialogue, actions, profiles, result);
  console.log(`    ${result.characterArcs} character arcs computed\n`);

  // ═══ STEP 9: NARRATIVE PROFILE (SWIMLANE) ═════════════════
  console.log('  [9/10] Building narrative profile...');
  result.narrativeProfile = await buildNarrativeProfile(db, scriptText, result);
  console.log(`    ${result.narrativeProfile} narrative beats profiled\n`);

  // ═══ SUMMARY ══════════════════════════════════════════════
  result.durationMs = Date.now() - startTime;

  console.log(`${'═'.repeat(60)}`);
  console.log('NARRATIVE ENGINE COMPLETE');
  console.log(`  Tension curve: ${result.tensionPoints} points`);
  console.log(`  Emotional throughline: ${result.emotionalThroughline} slices`);
  console.log(`  Pacing rhythm: ${result.pacingRhythm} slices`);
  console.log(`  Narrative anchors: ${result.anchors}`);
  console.log(`  Scene beats: ${result.sceneBeats}`);
  console.log(`  Character arcs: ${result.characterArcs}`);
  console.log(`  Story roles: ${result.storyRoles}`);
  console.log(`  Conflict pairs: ${result.conflictPairs}`);
  console.log(`  Thematic threads: ${result.thematicThreads}`);
  console.log(`  Narrative profile: ${result.narrativeProfile} beats`);
  console.log(`  Duration: ${(result.durationMs / 1000).toFixed(1)}s`);
  if (result.errors.length > 0) {
    console.log(`  Errors: ${result.errors.length}`);
    for (const e of result.errors.slice(0, 5)) console.log(`    ${e}`);
  }

  // ═══ SWIMLANE OUTPUT ══════════════════════════════════════
  printSwimlane(db);
  console.log(`${'═'.repeat(60)}\n`);

  return result;
}

// ═══════════════════════════════════════════════════════════════
// STEP 1: TENSION CURVE
// Computes dramatic intensity at 20 evenly-spaced story positions
// using: emotion edge density, entity clustering, dialogue density
// ═══════════════════════════════════════════════════════════════

function computeTensionCurve(
  db: Database.Database,
  scriptText: string,
  temporal: TemporalRow[],
  emotions: EmotionRow[],
  copresence: CopresenceRow[],
  dialogue: DialogueRow[]
): number {
  const scriptLen = scriptText.length;
  const SLICES = 20;
  const sliceSize = scriptLen / SLICES;
  const insert = db.prepare(
    `INSERT INTO tension_curve (position_pct, tension_value, segment_label, contributing_factors) VALUES (?, ?, ?, ?)`
  );

  // Build entity offset map from temporal positions
  const entityPeaks = new Map<string, number>();
  for (const t of temporal) {
    if (t.peak_offset >= 0) entityPeaks.set(t.entity_name, t.peak_offset);
  }

  // Count hostile/tense emotions per speaker for weighting
  const emotionCounts = new Map<string, { hostile: number; tense: number; warm: number; total: number }>();
  for (const e of emotions) {
    if (!emotionCounts.has(e.speaker)) emotionCounts.set(e.speaker, { hostile: 0, tense: 0, warm: 0, total: 0 });
    const c = emotionCounts.get(e.speaker)!;
    if (e.emotion === 'hostile') c.hostile++;
    else if (e.emotion === 'tense') c.tense++;
    else if (e.emotion === 'warm') c.warm++;
    c.total++;
  }

  // Total dialogue word count for normalization
  const totalDialogueWords = dialogue.reduce((sum, d) => sum + d.word_count, 0) || 1;

  let count = 0;
  for (let i = 0; i < SLICES; i++) {
    const sliceStart = i * sliceSize;
    const sliceEnd = sliceStart + sliceSize;
    const pct = (i + 0.5) / SLICES; // center of slice

    // Factor 1: Entity density — how many entity peaks fall in this slice?
    let entityDensity = 0;
    for (const [, peak] of entityPeaks) {
      if (peak >= sliceStart && peak < sliceEnd) entityDensity++;
    }
    entityDensity = Math.min(entityDensity / Math.max(entityPeaks.size * 0.3, 1), 1);

    // Factor 2: Temporal clustering — relative change in entity density (not absolute)
    let activeEntities = 0;
    for (const t of temporal) {
      if (t.first_offset <= sliceEnd && t.last_offset >= sliceStart) activeEntities++;
    }
    // Normalize against max possible in any slice, not total entities
    // This prevents the "always 1.0" problem when most entities span full story
    const maxActive = temporal.length > 0
      ? Math.max(...Array.from({ length: SLICES }, (_, j) => {
          const s = j * sliceSize;
          const e = s + sliceSize;
          return temporal.filter(t => t.first_offset <= e && t.last_offset >= s).length;
        }))
      : 1;
    const clusterDensity = activeEntities / Math.max(maxActive, 1);

    // Factor 3: Emotion heat — inline text-based emotion detection
    // (doesn't depend on emotion_edges table being populated)
    const sliceTextForEmotion = scriptText.slice(Math.round(sliceStart), Math.round(sliceEnd)).toLowerCase();
    const hostileWords = (sliceTextForEmotion.match(/\b(kill|fight|attack|destroy|hate|rage|fury|anger|scream|threat|betray|enemy|war|slash|stab|shoot|blood|death|die|murder|cruel|violent)\b/g) || []).length;
    const tenseWords = (sliceTextForEmotion.match(/\b(fear|afraid|danger|risk|trap|escape|chase|flee|panic|worry|desperate|urgent|shock|gasp|tremble|sweat|nerve|dread|anxiety|suspense|cornered)\b/g) || []).length;
    const warmWords = (sliceTextForEmotion.match(/\b(love|kiss|embrace|tender|gentle|care|comfort|smile|laugh|joy|happy|warm|safe|trust|hope|friend|hug|caress|sweet|cherish)\b/g) || []).length;
    const totalEmoWords = hostileWords + tenseWords + warmWords + 1;
    // Also use emotion_edges if available
    let edgeEmotionHeat = 0;
    for (const [speaker, counts] of emotionCounts) {
      const speakerPeak = entityPeaks.get(speaker);
      if (speakerPeak !== undefined && speakerPeak >= sliceStart && speakerPeak < sliceEnd) {
        edgeEmotionHeat += (counts.hostile * 1.0 + counts.tense * 0.6) / Math.max(counts.total, 1);
      }
    }
    edgeEmotionHeat = Math.min(edgeEmotionHeat / 2, 1);
    // Blend: text-based emotion + edge-based (if available)
    const textEmotionHeat = Math.min((hostileWords * 0.08 + tenseWords * 0.06) / Math.max(totalEmoWords * 0.1, 1), 1);
    const emotionHeat = Math.max(textEmotionHeat, edgeEmotionHeat); // take whichever is stronger

    // Factor 4: Story position weighting (natural arc: low→rising→peak→falling)
    // Classical tension curve: peaks around 65-80% of story
    const positionWeight = Math.sin(pct * Math.PI * 0.85 + 0.15) * 0.3;

    // Factor 5: Script text density — exclamation marks, caps, short paragraphs
    const sliceText = scriptText.slice(Math.round(sliceStart), Math.round(sliceEnd));
    const exclamations = (sliceText.match(/!/g) || []).length;
    const questions = (sliceText.match(/\?/g) || []).length;
    const capsWords = (sliceText.match(/\b[A-Z]{3,}\b/g) || []).length;
    const textIntensity = Math.min((exclamations * 0.05 + questions * 0.03 + capsWords * 0.02), 0.5);

    // Composite tension: weighted blend
    const tension = Math.min(1, Math.max(0,
      entityDensity * 0.20 +
      clusterDensity * 0.20 +
      emotionHeat * 0.25 +
      positionWeight * 0.15 +
      textIntensity * 0.20
    ));

    const factors = [
      `entities:${entityDensity.toFixed(2)}`,
      `cluster:${clusterDensity.toFixed(2)}`,
      `emotion:${emotionHeat.toFixed(2)}`,
      `position:${positionWeight.toFixed(2)}`,
      `text:${textIntensity.toFixed(2)}`,
    ].join(', ');

    // Approximate segment label
    let segLabel = '';
    if (pct < 0.25) segLabel = 'Act 1 — Setup';
    else if (pct < 0.50) segLabel = 'Act 2a — Rising Action';
    else if (pct < 0.75) segLabel = 'Act 2b — Confrontation';
    else segLabel = 'Act 3 — Resolution';

    insert.run(pct, tension, segLabel, factors);
    count++;
  }

  // Print tension curve visualization
  const curve = db.prepare('SELECT position_pct, tension_value, segment_label FROM tension_curve ORDER BY position_pct').all() as Array<{
    position_pct: number; tension_value: number; segment_label: string;
  }>;

  console.log();
  console.log('    TENSION CURVE');
  console.log('    ' + '─'.repeat(50));
  for (const p of curve) {
    const bar = '█'.repeat(Math.round(p.tension_value * 40));
    const pctLabel = `${(p.position_pct * 100).toFixed(0)}%`.padStart(4);
    console.log(`    ${pctLabel} │${bar.padEnd(40)}│ ${p.tension_value.toFixed(2)}`);
  }
  console.log('    ' + '─'.repeat(50));

  return count;
}

// ═══════════════════════════════════════════════════════════════
// STEP 2: CONFLICT PAIRS
// Extracts entity-vs-entity conflicts from hostile/tense emotion edges
// ═══════════════════════════════════════════════════════════════

function computeConflictPairs(
  db: Database.Database,
  emotions: EmotionRow[]
): number {
  // Aggregate hostile + tense exchanges per pair
  const pairMap = new Map<string, { hostile: number; tense: number; warm: number; total: number }>();

  for (const e of emotions) {
    // Normalize pair key (alphabetical) so A→B and B→A merge
    const [a, b] = [e.speaker, e.addressee].sort();
    const key = `${a}||${b}`;
    if (!pairMap.has(key)) pairMap.set(key, { hostile: 0, tense: 0, warm: 0, total: 0 });
    const p = pairMap.get(key)!;
    if (e.emotion === 'hostile') p.hostile++;
    else if (e.emotion === 'tense') p.tense++;
    else if (e.emotion === 'warm') p.warm++;
    p.total++;
  }

  const insert = db.prepare(
    `INSERT OR REPLACE INTO conflict_pairs (entity_a, entity_b, conflict_type, intensity, hostile_exchanges, tense_exchanges, resolution_type)
     VALUES (?, ?, ?, ?, ?, ?, ?)`
  );

  let count = 0;
  for (const [key, counts] of pairMap) {
    const conflictScore = (counts.hostile + counts.tense * 0.6) / Math.max(counts.total, 1);
    if (conflictScore < 0.2) continue; // Not enough conflict to register

    const [a, b] = key.split('||');
    const conflictType = counts.hostile > counts.tense ? 'hostile' : 'tense';
    const intensity = Math.min(conflictScore, 1);

    // Infer resolution: if warm > hostile+tense, they resolve
    let resolution = 'unresolved';
    if (counts.warm > counts.hostile + counts.tense) resolution = 'reconciled';
    else if (counts.hostile === 0 && counts.tense > 0) resolution = 'tension_only';

    insert.run(a, b, conflictType, intensity, counts.hostile, counts.tense, resolution);
    count++;

    console.log(`    ${a} ↔ ${b}: ${conflictType} (intensity: ${intensity.toFixed(2)}, hostile: ${counts.hostile}, tense: ${counts.tense})`);
  }

  return count;
}

// ═══════════════════════════════════════════════════════════════
// STEP 5: SCENE BEATS + STORY ROLES (LLM-classified)
// Single LLM call to classify both scene beats and character roles
// with strong narrative understanding
// ═══════════════════════════════════════════════════════════════

async function classifyNarrativeElements(
  db: Database.Database,
  scriptText: string,
  graph: GraphRow[],
  temporal: TemporalRow[],
  dialogue: DialogueRow[],
  copresence: CopresenceRow[],
  actions: ActionRow[],
  profiles: ProfileRow[]
): Promise<{ sceneBeats: number; storyRoles: number }> {
  const scriptLen = scriptText.length;
  const temporalMap = new Map(temporal.map(t => [t.entity_name, t]));
  const dialogueMap = new Map(dialogue.map(d => [d.entity_name, d]));

  // Build character evidence for top characters
  const characters = graph
    .filter(g => temporal.some(t => t.entity_name === g.entity_name && t.entity_type === 'character'))
    .sort((a, b) => b.importance_composite - a.importance_composite)
    .slice(0, 20);

  // Group profiles by entity
  const profileMap = new Map<string, Map<string, string>>();
  for (const p of profiles) {
    if (!profileMap.has(p.entity_name)) profileMap.set(p.entity_name, new Map());
    if (p.field_value) profileMap.get(p.entity_name)!.set(p.field_name, p.field_value);
  }

  // Group actions by entity
  const actionMap = new Map<string, string[]>();
  for (const a of actions) {
    if (!actionMap.has(a.entity_name)) actionMap.set(a.entity_name, []);
    actionMap.get(a.entity_name)!.push(a.object ? `${a.verb} ${a.object}` : a.verb);
  }

  // Build character summaries
  const charSummaries = characters.map(g => {
    const t = temporalMap.get(g.entity_name);
    const d = dialogueMap.get(g.entity_name);
    const prof = profileMap.get(g.entity_name);
    const acts = actionMap.get(g.entity_name) ?? [];
    const parts = [`${g.entity_name}: importance=${g.importance_composite.toFixed(2)}, community=${g.community_id}`];
    if (t) parts.push(`span=${(t.presence_ratio * 100).toFixed(0)}%, enters=${(t.first_offset / scriptLen * 100).toFixed(0)}%, peaks=${(t.peak_offset / scriptLen * 100).toFixed(0)}%`);
    if (d) parts.push(`dialogue: ${d.line_count} lines, ${d.word_count} words, talks to ${d.unique_addressees}`);
    if (acts.length > 0) parts.push(`actions: ${acts.slice(0, 5).join(', ')}`);
    if (prof) {
      const role = prof.get('role');
      const personality = prof.get('personality');
      if (role) parts.push(`role: ${role}`);
      if (personality) parts.push(`personality: ${personality}`);
    }
    return parts.join(' | ');
  }).join('\n');

  // Build scene excerpts (divide script into 8-12 segments, grab key excerpts)
  const SCENE_COUNT = Math.min(12, Math.max(8, Math.ceil(scriptLen / 10000)));
  const segSize = scriptLen / SCENE_COUNT;
  const sceneExcerpts = Array.from({ length: SCENE_COUNT }, (_, i) => {
    const start = Math.round(i * segSize);
    const excerpt = scriptText.slice(start, Math.min(start + 600, scriptLen)).trim();
    const pctStart = (start / scriptLen * 100).toFixed(0);
    const pctEnd = (Math.min((i + 1) * segSize, scriptLen) / scriptLen * 100).toFixed(0);
    return `[${pctStart}%-${pctEnd}%]: ${excerpt.slice(0, 400)}`;
  }).join('\n\n');

  // Load world context
  let worldGenre = '', worldConflict = '', worldThemes = '';
  try {
    const wp = db.prepare('SELECT genre, central_conflict, themes FROM world_params WHERE id = 1').get() as {
      genre: string | null; central_conflict: string | null; themes: string | null;
    } | undefined;
    if (wp) {
      worldGenre = wp.genre ?? '';
      worldConflict = wp.central_conflict ?? '';
      worldThemes = wp.themes ?? '';
    }
  } catch { /* no world_params */ }

  // Load tension curve for context
  const tensionData = db.prepare('SELECT position_pct, tension_value FROM tension_curve ORDER BY position_pct').all() as Array<{
    position_pct: number; tension_value: number;
  }>;
  const tensionSummary = tensionData.map(t =>
    `${(t.position_pct * 100).toFixed(0)}%: ${t.tension_value.toFixed(2)}`
  ).join(', ');

  try {
    const response = await chat(
      [
        {
          role: 'system' as const,
          content: `You are a master story analyst — a script reader for a major studio who identifies the narrative DNA of screenplays.

Given evidence about a story — character data, scene excerpts, tension curve, and world context — produce a JSON object with two keys:

1. "scene_beats" — array of 8-12 scene/act divisions. Each beat captures WHAT happens narratively:
   {
     "scene_label": "A vivid, specific scene title (not 'Section 1')",
     "beat_type": "exposition" | "inciting_incident" | "rising_action" | "midpoint" | "complication" | "crisis" | "climax" | "falling_action" | "resolution",
     "tension_level": number (0 to 1),
     "dominant_emotion": "hostile" | "warm" | "tense" | "fearful" | "playful" | "reverent" | "neutral",
     "characters_present": ["who is in this scene"],
     "one_line": "One sentence — what happens in this beat"
   }

2. "story_roles" — array of role assignments for each character. A character can have ONE primary role:
   {
     "name": "CharacterName",
     "role": "protagonist" | "deuteragonist" | "antagonist" | "mentor" | "foil" | "catalyst" | "love_interest" | "guardian" | "trickster" | "herald" | "supporting",
     "confidence": number (0 to 1),
     "evidence": "One sentence — why this role fits based on their actions and position in the story"
   }

RULES:
- Output ONLY valid JSON. No markdown, no explanation.
- Scene beats should follow the ACTUAL story progression from the excerpts, not generic templates.
- Every listed character gets exactly ONE role (their PRIMARY narrative function).
- Use protagonist for the character the audience follows most. Use deuteragonist for the #2 lead.
- Antagonist doesn't mean evil — it means the primary force OPPOSING the protagonist's goal.
- Roles should be informed by what characters DO, not just their screen time.
- Be specific in scene labels — "Lyra's Dress Fitting" not "Scene 3".
- Tension levels should rise and fall naturally, matching the tension curve data provided.`,
        },
        {
          role: 'user' as const,
          content: `WORLD CONTEXT:
Genre: ${worldGenre || 'unknown'}
Central Conflict: ${worldConflict || 'unknown'}
Themes: ${worldThemes || 'unknown'}

TENSION CURVE: ${tensionSummary || 'not computed'}

CHARACTERS (${characters.length}):
${charSummaries}

STORY EXCERPTS (${SCENE_COUNT} segments):
${sceneExcerpts}

Analyze the narrative structure. Classify scene beats and character roles.`,
        },
      ] as any,
      { temperature: 0.3, maxTokens: 3000 }
    );

    const jsonText = response.content.replace(/```json\s*/g, '').replace(/```\s*/g, '').trim();
    let parsed: { scene_beats: any[]; story_roles: any[] };
    try {
      parsed = JSON.parse(jsonText);
    } catch {
      const match = jsonText.match(/\{[\s\S]*\}/);
      if (match) {
        parsed = JSON.parse(match[0]);
      } else {
        throw new Error('LLM response not valid JSON');
      }
    }

    // Store scene beats
    const beatInsert = db.prepare(
      `INSERT INTO scene_beats (scene_index, scene_label, beat_type, tension_level, dominant_emotion, entity_count, dialogue_density)
       VALUES (?, ?, ?, ?, ?, ?, ?)`
    );
    let beatCount = 0;
    for (let i = 0; i < (parsed.scene_beats ?? []).length; i++) {
      const beat = parsed.scene_beats[i];
      const chars = beat.characters_present ?? [];
      beatInsert.run(
        i, beat.scene_label ?? `Scene ${i + 1}`,
        beat.beat_type ?? 'rising_action',
        beat.tension_level ?? 0.5,
        beat.dominant_emotion ?? 'neutral',
        chars.length,
        0 // dialogue_density not computed in LLM path
      );
      beatCount++;
      const tensionBar = '█'.repeat(Math.round((beat.tension_level ?? 0.5) * 20));
      console.log(`    ${String(i + 1).padStart(2)}. [${(beat.beat_type ?? '').padEnd(16)}] ${(beat.scene_label ?? '').substring(0, 35).padEnd(35)} ${tensionBar} ${(beat.one_line ?? '').substring(0, 50)}`);
    }

    // Store story roles
    const roleInsert = db.prepare(
      `INSERT OR REPLACE INTO story_roles (entity_name, role_type, confidence, evidence) VALUES (?, ?, ?, ?)`
    );
    let roleCount = 0;
    console.log();
    for (const role of (parsed.story_roles ?? [])) {
      roleInsert.run(
        role.name ?? '', role.role ?? 'supporting',
        role.confidence ?? 0.5, role.evidence ?? ''
      );
      roleCount++;
      console.log(`    ${(role.name ?? '').padEnd(22)} → ${(role.role ?? '').padEnd(14)} (${((role.confidence ?? 0.5) * 100).toFixed(0)}%)  ${(role.evidence ?? '').substring(0, 50)}`);
    }

    return { sceneBeats: beatCount, storyRoles: roleCount };

  } catch (error) {
    const errMsg = error instanceof Error ? error.message : String(error);
    console.log(`    LLM classification error: ${errMsg.slice(0, 80)}`);
    console.log(`    Falling back to position-based classification...`);

    // Fallback: simple position-based classification
    const SYNTH_COUNT = 10;
    const beatInsert = db.prepare(
      `INSERT INTO scene_beats (scene_index, scene_label, beat_type, tension_level, dominant_emotion, entity_count, dialogue_density)
       VALUES (?, ?, ?, ?, ?, ?, ?)`
    );
    for (let i = 0; i < SYNTH_COUNT; i++) {
      const pct = i / (SYNTH_COUNT - 1);
      let beatType = 'rising_action';
      if (pct < 0.12) beatType = 'exposition';
      else if (pct < 0.25) beatType = 'inciting_incident';
      else if (pct < 0.50) beatType = 'rising_action';
      else if (pct < 0.75) beatType = 'complication';
      else if (pct < 0.88) beatType = 'climax';
      else beatType = 'resolution';
      beatInsert.run(i, `Act ${Math.floor(pct * 3) + 1} — Scene ${i + 1}`, beatType, pct * 0.8, 'neutral', 0, 0);
    }
    return { sceneBeats: SYNTH_COUNT, storyRoles: 0 };
  }
}

// ═══════════════════════════════════════════════════════════════
// STEP 4: NARRATIVE ANCHORS
// Key story moments — entity introductions, exits, peaks, climax zone
// ═══════════════════════════════════════════════════════════════

function computeNarrativeAnchors(
  db: Database.Database,
  scriptText: string,
  temporal: TemporalRow[],
  graph: GraphRow[]
): number {
  const scriptLen = scriptText.length;
  const insert = db.prepare(
    `INSERT INTO narrative_anchors (anchor_type, label, description, story_offset, story_pct, segment_name, characters_involved, tension_before, tension_after)
     VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)`
  );

  // Load tension curve for context
  const tensionCurve = db.prepare('SELECT position_pct, tension_value FROM tension_curve ORDER BY position_pct').all() as Array<{
    position_pct: number; tension_value: number;
  }>;

  function tensionAt(pct: number): number {
    if (tensionCurve.length === 0) return 0.5;
    let closest = tensionCurve[0];
    for (const tc of tensionCurve) {
      if (Math.abs(tc.position_pct - pct) < Math.abs(closest.position_pct - pct)) closest = tc;
    }
    return closest.tension_value;
  }

  let count = 0;
  const importanceMap = new Map(graph.map(g => [g.entity_name, g.importance_composite]));

  // Only anchor important characters (top 60% by importance or min 3)
  const importantChars = temporal
    .filter(t => t.entity_type === 'character' && t.first_offset >= 0)
    .sort((a, b) => (importanceMap.get(b.entity_name) ?? 0) - (importanceMap.get(a.entity_name) ?? 0));

  const anchorThreshold = Math.max(3, Math.ceil(importantChars.length * 0.6));
  const topChars = importantChars.slice(0, anchorThreshold);

  for (const t of topChars) {
    const importance = importanceMap.get(t.entity_name) ?? 0;

    // ANCHOR: Character Introduction
    if (t.first_offset > scriptLen * 0.05) { // Skip if they appear right at the start
      const pct = t.first_offset / scriptLen;
      insert.run(
        'introduction', `${t.entity_name} enters`,
        `${t.entity_name} first appears at ${(pct * 100).toFixed(0)}% into the story`,
        t.first_offset, pct, t.first_segment, t.entity_name,
        tensionAt(pct - 0.05), tensionAt(pct + 0.05)
      );
      count++;
    }

    // ANCHOR: Character Peak Activity
    if (importance > 0.3) {
      const peakPct = t.peak_offset / scriptLen;
      insert.run(
        'peak_activity', `${t.entity_name} peaks`,
        `${t.entity_name} is most active around ${(peakPct * 100).toFixed(0)}% of the story`,
        t.peak_offset, peakPct, t.peak_segment, t.entity_name,
        tensionAt(peakPct - 0.05), tensionAt(peakPct + 0.05)
      );
      count++;
    }

    // ANCHOR: Character Exit (if they leave before 90%)
    const exitPct = t.last_offset / scriptLen;
    if (exitPct < 0.90 && t.presence_ratio < 0.8) {
      insert.run(
        'exit', `${t.entity_name} exits`,
        `${t.entity_name} last appears at ${(exitPct * 100).toFixed(0)}%`,
        t.last_offset, exitPct, t.last_segment, t.entity_name,
        tensionAt(exitPct - 0.05), tensionAt(exitPct + 0.05)
      );
      count++;
    }
  }

  // ANCHOR: Tension spikes (find local maxima in tension curve)
  for (let i = 1; i < tensionCurve.length - 1; i++) {
    const prev = tensionCurve[i - 1].tension_value;
    const curr = tensionCurve[i].tension_value;
    const next = tensionCurve[i + 1].tension_value;

    if (curr > prev && curr > next && curr > 0.4) {
      const pct = tensionCurve[i].position_pct;
      const anchorType = curr > 0.6 ? 'climax' : 'tension_spike';
      const label = curr > 0.6 ? 'Climactic moment' : 'Tension spike';

      // Find characters active near this point
      const nearbyChars = temporal
        .filter(t => {
          const charPct = t.peak_offset / scriptLen;
          return Math.abs(charPct - pct) < 0.1 && t.entity_type === 'character';
        })
        .map(t => t.entity_name)
        .slice(0, 5);

      insert.run(
        anchorType, label,
        `Dramatic intensity peaks at ${(pct * 100).toFixed(0)}% of the story (tension: ${curr.toFixed(2)})`,
        Math.round(pct * scriptText.length), pct, null,
        nearbyChars.join(', ') || null,
        prev, next
      );
      count++;
    }
  }

  // Print anchor summary
  const anchors = db.prepare('SELECT anchor_type, label, story_pct FROM narrative_anchors ORDER BY story_pct').all() as Array<{
    anchor_type: string; label: string; story_pct: number;
  }>;
  console.log();
  for (const a of anchors) {
    const marker = a.anchor_type === 'climax' ? '★' : a.anchor_type === 'tension_spike' ? '▲' :
      a.anchor_type === 'introduction' ? '→' : a.anchor_type === 'exit' ? '←' : '●';
    console.log(`    ${marker} ${(a.story_pct * 100).toFixed(0).padStart(3)}%  ${a.label}`);
  }

  return count;
}

// (computeStoryRoles removed — now handled by classifyNarrativeElements LLM pass above)

// ═══════════════════════════════════════════════════════════════
// STEP 6: CHARACTER ARCS + STEP 7: THEMATIC THREADS
// LLM-assisted arc classification + theme extraction
// ═══════════════════════════════════════════════════════════════

async function computeCharacterArcs(
  db: Database.Database,
  scriptText: string,
  graph: GraphRow[],
  temporal: TemporalRow[],
  dialogue: DialogueRow[],
  actions: ActionRow[],
  profiles: ProfileRow[],
  result: NarrativeEngineResult
): Promise<number> {
  // Build per-character evidence bundles
  const characters = graph
    .filter(g => temporal.some(t => t.entity_name === g.entity_name && t.entity_type === 'character'))
    .sort((a, b) => b.importance_composite - a.importance_composite)
    .slice(0, 15); // Top 15 by importance

  if (characters.length === 0) return 0;

  const temporalMap = new Map(temporal.map(t => [t.entity_name, t]));
  const dialogueMap = new Map(dialogue.map(d => [d.entity_name, d]));
  const scriptLen = scriptText.length;

  // Group actions by entity
  const actionMap = new Map<string, string[]>();
  for (const a of actions) {
    if (!actionMap.has(a.entity_name)) actionMap.set(a.entity_name, []);
    actionMap.get(a.entity_name)!.push(a.object ? `${a.verb} ${a.object}` : a.verb);
  }

  // Group profiles by entity
  const profileMap = new Map<string, Map<string, string>>();
  for (const p of profiles) {
    if (!profileMap.has(p.entity_name)) profileMap.set(p.entity_name, new Map());
    if (p.field_value) profileMap.get(p.entity_name)!.set(p.field_name, p.field_value);
  }

  // Load world_params for thematic context
  let worldThemes = '';
  let worldConflict = '';
  let worldGenre = '';
  try {
    const wp = db.prepare('SELECT themes, central_conflict, genre FROM world_params WHERE id = 1').get() as {
      themes: string | null; central_conflict: string | null; genre: string | null;
    } | undefined;
    if (wp) {
      worldThemes = wp.themes ?? '';
      worldConflict = wp.central_conflict ?? '';
      worldGenre = wp.genre ?? '';
    }
  } catch { /* no world_params */ }

  // Build evidence summaries for top characters
  const evidenceBundles: Array<{ name: string; evidence: string }> = [];
  for (const g of characters) {
    const t = temporalMap.get(g.entity_name);
    const d = dialogueMap.get(g.entity_name);
    const acts = actionMap.get(g.entity_name) ?? [];
    const prof = profileMap.get(g.entity_name);

    const parts: string[] = [];
    parts.push(`CHARACTER: ${g.entity_name}`);
    parts.push(`Importance: ${g.importance_composite.toFixed(2)}, Community: ${g.community_id}`);
    if (t) {
      parts.push(`Timeline: enters at ${(t.first_offset / scriptLen * 100).toFixed(0)}%, peaks at ${(t.peak_offset / scriptLen * 100).toFixed(0)}%, last at ${(t.last_offset / scriptLen * 100).toFixed(0)}%, span ${(t.presence_ratio * 100).toFixed(0)}%`);
    }
    if (d) {
      parts.push(`Dialogue: ${d.line_count} lines, ${d.word_count} words, talks to ${d.unique_addressees} characters`);
    }
    if (acts.length > 0) parts.push(`Actions: ${acts.slice(0, 8).join(', ')}`);

    // Add profile fields if available
    if (prof) {
      for (const [field, val] of prof) {
        if (['role', 'personality', 'motivations', 'fears', 'flaws', 'arc_start', 'arc_end'].includes(field)) {
          parts.push(`${field}: ${val}`);
        }
      }
    }

    // Story excerpts near character's entry and peak
    if (t && t.first_offset >= 0) {
      const entrySnippet = scriptText.slice(
        Math.max(0, t.first_offset - 100),
        Math.min(scriptLen, t.first_offset + 400)
      ).trim();
      parts.push(`Entry excerpt: "${entrySnippet.slice(0, 300)}"`);
    }
    if (t && t.peak_offset >= 0) {
      const peakSnippet = scriptText.slice(
        Math.max(0, t.peak_offset - 100),
        Math.min(scriptLen, t.peak_offset + 400)
      ).trim();
      parts.push(`Peak excerpt: "${peakSnippet.slice(0, 300)}"`);
    }

    evidenceBundles.push({ name: g.entity_name, evidence: parts.join('\n') });
  }

  // Single LLM call for all character arcs + themes
  const charList = evidenceBundles.map(b => b.name).join(', ');
  const evidenceBlock = evidenceBundles.map(b => `--- ${b.name} ---\n${b.evidence}`).join('\n\n');

  try {
    const response = await chat(
      [
        {
          role: 'system' as const,
          content: `You are a narrative analyst classifying character arcs and story themes.

Given evidence about characters in a story, output a JSON object with two keys:

1. "arcs" — array of objects, one per character:
   {
     "name": "CharacterName",
     "arc_type": "growth" | "fall" | "disillusionment" | "enlightenment" | "return" | "transformation" | "steadfast" | "corruption",
     "start_state": "brief phrase — character at story start",
     "midpoint_state": "brief phrase — character at midpoint crisis",
     "end_state": "brief phrase — character at story end",
     "trajectory": number (-1 to 1: -1=descending, 0=flat, 1=ascending),
     "intensity": number (0 to 1: how dramatic is the change),
     "agency": number (0 to 1: does the character drive events or react?),
     "turning_point": "brief phrase — the key moment that changes them"
   }

2. "themes" — array of objects:
   {
     "name": "theme name (1-3 words)",
     "description": "one sentence describing the theme",
     "characters": ["who embodies this theme"],
     "progression": "how the theme evolves across the story"
   }

RULES:
- Output ONLY valid JSON. No markdown, no explanation.
- Every character in the list gets an arc entry.
- 3-6 themes max.
- Use the evidence to infer — don't just echo profile fields back.
- If evidence is thin, infer from genre conventions and character actions.`,
        },
        {
          role: 'user' as const,
          content: `STORY CONTEXT:
Genre: ${worldGenre || 'not specified'}
Central Conflict: ${worldConflict || 'not specified'}
Known Themes: ${worldThemes || 'not specified'}

CHARACTERS TO ANALYZE: ${charList}

${evidenceBlock}

Classify each character's arc and identify 3-6 story themes.`,
        },
      ] as any,
      { temperature: 0.3, maxTokens: 2048 }
    );

    // Parse the LLM response
    const jsonText = response.content.replace(/```json\s*/g, '').replace(/```\s*/g, '').trim();
    let parsed: { arcs: any[]; themes: any[] };
    try {
      parsed = JSON.parse(jsonText);
    } catch {
      // Try to extract JSON from response
      const match = jsonText.match(/\{[\s\S]*\}/);
      if (match) {
        parsed = JSON.parse(match[0]);
      } else {
        throw new Error('LLM response not valid JSON');
      }
    }

    // Store character arcs
    const arcInsert = db.prepare(
      `INSERT OR REPLACE INTO character_arcs
       (entity_name, arc_type, start_state, midpoint_state, end_state, trajectory, intensity, agency_score, turning_point_label)
       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)`
    );

    let arcCount = 0;
    for (const arc of (parsed.arcs ?? [])) {
      const t = temporalMap.get(arc.name);
      arcInsert.run(
        arc.name, arc.arc_type ?? 'unknown',
        arc.start_state ?? '', arc.midpoint_state ?? '', arc.end_state ?? '',
        arc.trajectory ?? 0, arc.intensity ?? 0.5, arc.agency ?? 0.5,
        arc.turning_point ?? ''
      );
      arcCount++;

      const arrow = (arc.trajectory ?? 0) > 0 ? '↑' : (arc.trajectory ?? 0) < 0 ? '↓' : '→';
      console.log(`    ${arrow} ${(arc.name ?? '').padEnd(22)} ${(arc.arc_type ?? '').padEnd(16)} intensity: ${(arc.intensity ?? 0).toFixed(1)} agency: ${(arc.agency ?? 0).toFixed(1)}`);
    }

    // Store thematic threads
    const themeInsert = db.prepare(
      `INSERT OR REPLACE INTO thematic_threads (theme_name, description, characters_embodying, progression)
       VALUES (?, ?, ?, ?)`
    );

    for (const theme of (parsed.themes ?? [])) {
      themeInsert.run(
        theme.name ?? '',
        theme.description ?? '',
        (theme.characters ?? []).join(', '),
        theme.progression ?? ''
      );
      result.thematicThreads++;
      console.log(`    ◆ Theme: ${theme.name} — ${(theme.characters ?? []).join(', ')}`);
    }

    return arcCount;

  } catch (error) {
    const errMsg = error instanceof Error ? error.message : String(error);
    result.errors.push(`character_arcs: ${errMsg}`);
    console.log(`    Error: ${errMsg.slice(0, 80)}`);
    return 0;
  }
}

// ═══════════════════════════════════════════════════════════════
// STEP 8: EMOTIONAL THROUGHLINE
// Dominant emotion per story slice — the audience's emotional journey
// ═══════════════════════════════════════════════════════════════

function computeEmotionalThroughline(
  db: Database.Database,
  scriptText: string,
  temporal: TemporalRow[],
  emotions: EmotionRow[]
): number {
  const SLICES = 20;
  const scriptLen = scriptText.length;
  const sliceSize = scriptLen / SLICES;

  // Map speakers to their peak offsets
  const speakerPeaks = new Map<string, number>();
  for (const t of temporal) {
    if (t.entity_type === 'character' && t.peak_offset >= 0) {
      speakerPeaks.set(t.entity_name, t.peak_offset);
    }
  }

  // Group emotions by speaker
  const speakerEmotions = new Map<string, EmotionRow[]>();
  for (const e of emotions) {
    if (!speakerEmotions.has(e.speaker)) speakerEmotions.set(e.speaker, []);
    speakerEmotions.get(e.speaker)!.push(e);
  }

  const insert = db.prepare(
    `INSERT INTO emotional_throughline (position_pct, hostile, warm, tense, fearful, playful, reverent, neutral, dominant_emotion, segment_label)
     VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`
  );

  const EMOTIONS = ['hostile', 'warm', 'tense', 'fearful', 'playful', 'reverent', 'neutral'] as const;

  // Emotion word lists for text-based detection (fallback when emotion_edges empty)
  // Weights: hostile/tense/fearful words are rarer in prose but more story-significant,
  // so they get a multiplier. Warm words are common in all prose (even tense scenes),
  // so we use a tighter list and lower multiplier.
  const EMOTION_LEXICON: Record<string, { pattern: RegExp; weight: number }> = {
    hostile: {
      pattern: /\b(kill|fight|attack|destroy|hate|rage|fury|anger|threat|betray|enemy|war|blood|death|die|murder|cruel|violent|slash|stab|shoot|punch|smash|wrath|scream(?:ed|ing)?|yell(?:ed|ing)?|snarl|growl|glare|clench|fist|weapon|blade|gun|wound|hurt|pain|suffer|agony|venom|spit|curse|damn|hostile|confront|clash|strike|shatter|explode|burn)\b/g,
      weight: 2.0,
    },
    warm: {
      // Tightened: removed overly common words (smile, laugh, safe, hope, friend, care)
      // that appear in non-warm contexts
      pattern: /\b(love|kiss|embrace|tender|comfort|joy|happy|hug|caress|cherish|adore|devotion|affection|warmth|reunite|forgive|healing|soothe|cradle|nestle)\b/g,
      weight: 1.0,
    },
    tense: {
      pattern: /\b(fear|afraid|danger|risk|trap|escape|chase|flee|panic|worry|desperate|urgent|shock|gasp|tremble|sweat|nerve|dread|anxiety|suspense|cornered|tense|stalk|lurk|frozen|strain|squeeze|brace|clutch|wary|uneasy|ominous|foreboding|threaten|menace|loom|prowl)\b/g,
      weight: 1.8,
    },
    fearful: {
      pattern: /\b(terror|horror|nightmare|scream|dark|shadow|monster|haunt|shiver|chill|fright|petrified|helpless|doom|dread|abyss|void|black|phantom|specter|ghast|macabre|sinister)\b/g,
      weight: 1.5,
    },
    playful: {
      pattern: /\b(joke|tease|play|fun|grin|wink|dance|skip|tickle|giggle|silly|mischief|prank|game|laugh(?:ed|ing|ter)?|chuckle|amuse|delight|romp)\b/g,
      weight: 1.2,
    },
    reverent: {
      pattern: /\b(sacred|divine|pray|worship|awe|wonder|miracle|holy|blessing|ancient|ritual|spirit|solemn|humble|grace|cathedral|temple|altar|ceremony|sanctity)\b/g,
      weight: 1.3,
    },
  };

  let count = 0;
  for (let i = 0; i < SLICES; i++) {
    const sliceStart = i * sliceSize;
    const sliceEnd = sliceStart + sliceSize;
    const pct = (i + 0.5) / SLICES;

    // Tally emotions from speakers whose peak is in or near this slice
    const tally: Record<string, number> = {};
    for (const emo of EMOTIONS) tally[emo] = 0;

    for (const [speaker, emos] of speakerEmotions) {
      const peak = speakerPeaks.get(speaker);
      if (peak === undefined) continue;
      if (peak >= sliceStart - sliceSize && peak < sliceEnd + sliceSize) {
        for (const e of emos) {
          if (e.emotion in tally) tally[e.emotion] += e.confidence;
        }
      }
    }

    // If no emotion edges data, detect emotions from text
    const edgeTotal = Object.values(tally).reduce((s, v) => s + v, 0);
    if (edgeTotal < 0.01) {
      const sliceTextLower = scriptText.slice(Math.round(sliceStart), Math.round(sliceEnd)).toLowerCase();
      for (const [emo, { pattern, weight }] of Object.entries(EMOTION_LEXICON)) {
        // Reset lastIndex for global regex
        pattern.lastIndex = 0;
        const matches = sliceTextLower.match(pattern);
        tally[emo] = (matches ? matches.length : 0) * weight;
      }
      // Neutral gets a baseline so it doesn't dominate when no emotion words found
      const emoWordTotal = Object.entries(tally).filter(([k]) => k !== 'neutral').reduce((s, [, v]) => s + v, 0);
      tally['neutral'] = Math.max(0.5, emoWordTotal * 0.15); // low neutral floor — let real emotions dominate
    }

    // Normalize
    const total = Object.values(tally).reduce((s, v) => s + v, 0) || 1;
    for (const emo of EMOTIONS) tally[emo] /= total;

    // Find dominant
    let dominant = 'neutral';
    let maxVal = 0;
    for (const emo of EMOTIONS) {
      if (tally[emo] > maxVal) { dominant = emo; maxVal = tally[emo]; }
    }

    let segLabel = '';
    if (pct < 0.25) segLabel = 'Act 1';
    else if (pct < 0.50) segLabel = 'Act 2a';
    else if (pct < 0.75) segLabel = 'Act 2b';
    else segLabel = 'Act 3';

    insert.run(pct, tally.hostile, tally.warm, tally.tense, tally.fearful, tally.playful, tally.reverent, tally.neutral, dominant, segLabel);
    count++;
  }

  // Print throughline
  console.log();
  console.log('    EMOTIONAL THROUGHLINE');
  console.log('    ' + '─'.repeat(50));
  const rows = db.prepare('SELECT position_pct, dominant_emotion, hostile, warm, tense FROM emotional_throughline ORDER BY position_pct').all() as Array<{
    position_pct: number; dominant_emotion: string; hostile: number; warm: number; tense: number;
  }>;
  for (const r of rows) {
    const emoIcon: Record<string, string> = { hostile: '🔴', warm: '🟢', tense: '🟡', fearful: '🟣', playful: '🔵', reverent: '⚪', neutral: '⚫' };
    const icon = emoIcon[r.dominant_emotion] ?? '⚫';
    const pctLabel = `${(r.position_pct * 100).toFixed(0)}%`.padStart(4);
    console.log(`    ${pctLabel} ${icon} ${r.dominant_emotion.padEnd(10)} H:${(r.hostile * 100).toFixed(0).padStart(3)}% W:${(r.warm * 100).toFixed(0).padStart(3)}% T:${(r.tense * 100).toFixed(0).padStart(3)}%`);
  }
  console.log('    ' + '─'.repeat(50));

  return count;
}

// ═══════════════════════════════════════════════════════════════
// STEP 9: PACING RHYTHM
// Narrative density per story slice — fast scenes vs slow scenes
// ═══════════════════════════════════════════════════════════════

function computePacingRhythm(
  db: Database.Database,
  scriptText: string,
  temporal: TemporalRow[],
  dialogue: DialogueRow[],
  actions: ActionRow[]
): number {
  const SLICES = 20;
  const scriptLen = scriptText.length;
  const sliceSize = scriptLen / SLICES;

  // Entity peaks
  const entityPeaks = new Map<string, number>();
  for (const t of temporal) {
    if (t.peak_offset >= 0) entityPeaks.set(t.entity_name, t.peak_offset);
  }

  // Total dialogue for normalization
  const totalDialogueWords = dialogue.reduce((s, d) => s + d.word_count, 0) || 1;

  // Action offsets
  const actionOffsets: number[] = [];
  for (const a of actions) {
    if (a.offset !== null) actionOffsets.push(a.offset);
  }

  const insert = db.prepare(
    `INSERT INTO pacing_rhythm (position_pct, entity_density, dialogue_ratio, action_density, pace_score, pace_label, segment_label)
     VALUES (?, ?, ?, ?, ?, ?, ?)`
  );

  // Regex for text-based action verb detection (physical, dynamic verbs)
  const ACTION_VERBS = /\b(run|ran|sprint|rush|grab|pull|push|throw|threw|jump|leap|climb|crawl|slam|crash|burst|charge|dodge|duck|swing|kick|strike|race|bolt|dart|lunge|dive|roll|drag|hurl|rip|tear|tore|snap|break|broke|shove|yank|wrench|twist|spin|drop|fall|fell|stumble|collapse|explode|fire|shoot|shot|launch|catch|caught|block|hit|smash|shatter)\b/g;

  // Regex for text-based dialogue detection (lines that look like speech)
  const DIALOGUE_LINE = /[""\u201c].{5,}[""\u201d]|^[A-Z][A-Z\s]+:/gm;

  let count = 0;
  for (let i = 0; i < SLICES; i++) {
    const sliceStart = i * sliceSize;
    const sliceEnd = sliceStart + sliceSize;
    const pct = (i + 0.5) / SLICES;

    // Entity density — how many entity peaks in this slice
    let entityCount = 0;
    for (const [, peak] of entityPeaks) {
      if (peak >= sliceStart && peak < sliceEnd) entityCount++;
    }
    const entityDensity = Math.min(entityCount / Math.max(entityPeaks.size * 0.25, 1), 1);

    const sliceText = scriptText.slice(Math.round(sliceStart), Math.round(sliceEnd));
    const sliceLines = sliceText.split('\n').filter(l => l.trim().length > 0);
    const totalSliceLines = Math.max(sliceLines.length, 1);

    // Dialogue ratio — text-based: count lines containing quoted speech or speaker labels
    DIALOGUE_LINE.lastIndex = 0;
    const dialogueMatches = sliceText.match(DIALOGUE_LINE);
    const dialogueLineCount = dialogueMatches ? dialogueMatches.length : 0;
    // Also add graph-based dialogue from speaker peaks (as before, but additive)
    let graphDialogueBoost = 0;
    for (const d of dialogue) {
      const peak = entityPeaks.get(d.entity_name);
      if (peak !== undefined && peak >= sliceStart && peak < sliceEnd) {
        graphDialogueBoost += d.word_count;
      }
    }
    const dialogueRatio = Math.min(
      (dialogueLineCount / totalSliceLines) + (graphDialogueBoost / (totalDialogueWords * 0.15)) * 0.3,
      1
    );

    // Action density — text-based: count action verbs in slice
    ACTION_VERBS.lastIndex = 0;
    const actionMatches = sliceText.toLowerCase().match(ACTION_VERBS);
    const textActionCount = actionMatches ? actionMatches.length : 0;
    // Also include graph-based action offsets (if any exist)
    let graphActionCount = 0;
    for (const off of actionOffsets) {
      if (off >= sliceStart && off < sliceEnd) graphActionCount++;
    }
    // Normalize: ~10 action verbs per slice = high density
    const actionDensity = Math.min((textActionCount + graphActionCount) / 10, 1);

    // Short line ratio (rapid-fire dialogue, stage directions)
    const shortLineRatio = sliceLines.filter(l => l.trim().length < 40).length / totalSliceLines;

    // Pace score: rebalanced weights
    const paceScore = Math.min(1, Math.max(0,
      entityDensity * 0.15 +
      dialogueRatio * 0.35 +
      actionDensity * 0.25 +
      shortLineRatio * 0.25
    ));

    let paceLabel: string;
    if (paceScore > 0.55) paceLabel = 'fast';
    else if (paceScore > 0.30) paceLabel = 'moderate';
    else paceLabel = 'slow';

    let segLabel = '';
    if (pct < 0.25) segLabel = 'Act 1';
    else if (pct < 0.50) segLabel = 'Act 2a';
    else if (pct < 0.75) segLabel = 'Act 2b';
    else segLabel = 'Act 3';

    insert.run(pct, entityDensity, dialogueRatio, actionDensity, paceScore, paceLabel, segLabel);
    count++;
  }

  // Print pacing
  console.log();
  console.log('    PACING RHYTHM');
  console.log('    ' + '─'.repeat(50));
  const rows = db.prepare('SELECT position_pct, pace_score, pace_label FROM pacing_rhythm ORDER BY position_pct').all() as Array<{
    position_pct: number; pace_score: number; pace_label: string;
  }>;
  for (const r of rows) {
    const bar = '▓'.repeat(Math.round(r.pace_score * 30));
    const pctLabel = `${(r.position_pct * 100).toFixed(0)}%`.padStart(4);
    console.log(`    ${pctLabel} │${bar.padEnd(30)}│ ${r.pace_label}`);
  }
  console.log('    ' + '─'.repeat(50));

  return count;
}

// ═══════════════════════════════════════════════════════════════
// STEP 10: NARRATIVE PROFILE (SWIMLANE)
// LLM-generated story beats — dynamic fields like entity profiles
// ═══════════════════════════════════════════════════════════════

async function buildNarrativeProfile(
  db: Database.Database,
  scriptText: string,
  result: NarrativeEngineResult
): Promise<number> {
  const scriptLen = scriptText.length;

  // Gather all computed narrative data as evidence
  const anchors = db.prepare('SELECT * FROM narrative_anchors ORDER BY story_pct').all() as Array<{
    anchor_type: string; label: string; description: string; story_pct: number; characters_involved: string;
  }>;
  const arcs = db.prepare('SELECT * FROM character_arcs ORDER BY trajectory DESC').all() as Array<{
    entity_name: string; arc_type: string; start_state: string; midpoint_state: string; end_state: string; turning_point_label: string;
  }>;
  const themes = db.prepare('SELECT * FROM thematic_threads').all() as Array<{
    theme_name: string; description: string; characters_embodying: string; progression: string;
  }>;
  const roles = db.prepare('SELECT * FROM story_roles ORDER BY confidence DESC').all() as Array<{
    entity_name: string; role_type: string;
  }>;
  const conflicts = db.prepare('SELECT * FROM conflict_pairs ORDER BY intensity DESC').all() as Array<{
    entity_a: string; entity_b: string; conflict_type: string; intensity: number; resolution_type: string;
  }>;
  const tension = db.prepare('SELECT * FROM tension_curve ORDER BY position_pct').all() as Array<{
    position_pct: number; tension_value: number; segment_label: string;
  }>;

  // Build world context
  let worldGenre = '', worldConflict = '', worldThemes = '';
  try {
    const wp = db.prepare('SELECT genre, central_conflict, themes FROM world_params WHERE id = 1').get() as any;
    if (wp) { worldGenre = wp.genre ?? ''; worldConflict = wp.central_conflict ?? ''; worldThemes = wp.themes ?? ''; }
  } catch { /* ok */ }

  // Story excerpts at key positions
  const opening = scriptText.slice(0, Math.min(1500, scriptLen));
  const midpoint = scriptText.slice(Math.max(0, Math.floor(scriptLen * 0.45)), Math.min(scriptLen, Math.floor(scriptLen * 0.45) + 1200));
  const climax = scriptText.slice(Math.max(0, Math.floor(scriptLen * 0.75)), Math.min(scriptLen, Math.floor(scriptLen * 0.75) + 1200));
  const ending = scriptText.slice(Math.max(0, scriptLen - 1200));

  // Build evidence string
  const evidence: string[] = [];
  evidence.push(`GENRE: ${worldGenre}`);
  evidence.push(`CENTRAL CONFLICT: ${worldConflict}`);
  evidence.push(`THEMES: ${worldThemes}`);
  evidence.push('');

  if (roles.length > 0) {
    evidence.push('STORY ROLES:');
    for (const r of roles) evidence.push(`  ${r.entity_name}: ${r.role_type}`);
    evidence.push('');
  }

  if (arcs.length > 0) {
    evidence.push('CHARACTER ARCS:');
    for (const a of arcs) {
      evidence.push(`  ${a.entity_name}: ${a.arc_type} — "${a.start_state}" → "${a.midpoint_state}" → "${a.end_state}" (turning point: ${a.turning_point_label})`);
    }
    evidence.push('');
  }

  if (conflicts.length > 0) {
    evidence.push('CONFLICTS:');
    for (const c of conflicts) evidence.push(`  ${c.entity_a} vs ${c.entity_b}: ${c.conflict_type} (intensity: ${c.intensity.toFixed(2)}, resolution: ${c.resolution_type})`);
    evidence.push('');
  }

  if (themes.length > 0) {
    evidence.push('THEMES:');
    for (const t of themes) evidence.push(`  ${t.theme_name}: ${t.description} (${t.characters_embodying})`);
    evidence.push('');
  }

  if (anchors.length > 0) {
    evidence.push('NARRATIVE ANCHORS (key moments):');
    for (const a of anchors) evidence.push(`  ${(a.story_pct * 100).toFixed(0)}% — ${a.label}: ${a.description}`);
    evidence.push('');
  }

  // Tension curve summary
  if (tension.length > 0) {
    const maxTension = tension.reduce((max, t) => t.tension_value > max.tension_value ? t : max, tension[0]);
    evidence.push(`TENSION PEAK: ${(maxTension.position_pct * 100).toFixed(0)}% (${maxTension.tension_value.toFixed(2)})`);
    evidence.push('');
  }

  evidence.push('STORY OPENING:');
  evidence.push(opening.slice(0, 800));
  evidence.push('');
  evidence.push('STORY MIDPOINT:');
  evidence.push(midpoint.slice(0, 600));
  evidence.push('');
  evidence.push('STORY CLIMAX REGION:');
  evidence.push(climax.slice(0, 600));
  evidence.push('');
  evidence.push('STORY ENDING:');
  evidence.push(ending.slice(0, 600));

  try {
    const response = await chat(
      [
        {
          role: 'system' as const,
          content: `You are a story analyst writing a narrative outline for a screenplay bible.

Given evidence about a story — character arcs, conflicts, themes, key moments, and story excerpts — produce a JSON array of narrative beats that outline the story from beginning to end.

Each beat is an object:
{
  "field_name": "beat_01_opening_hook",
  "field_label": "Opening Hook",
  "field_value": "A prose description of this story beat (2-4 sentences)",
  "beat_type": "exposition" | "inciting_incident" | "rising_action" | "midpoint" | "complication" | "crisis" | "climax" | "falling_action" | "resolution" | "denouement",
  "story_pct_start": 0.0,
  "story_pct_end": 0.10,
  "characters_involved": "Character1, Character2",
  "tension_level": 0.3
}

RULES:
- Output ONLY valid JSON array. No markdown, no explanation.
- Create 8-15 beats that tell the complete story arc.
- Each beat's field_value should be vivid prose — not a data dump.
- Use the evidence as INSPIRATION, not as data to echo back.
- Cover the full story: opening → inciting incident → rising action → midpoint → complications → crisis → climax → resolution → denouement.
- Beats should flow as a coherent narrative summary.
- tension_level: 0.0 (calm) to 1.0 (maximum tension).
- story_pct_start/end: approximate position in the story (0.0 to 1.0).
- field_name: use snake_case with beat number prefix (beat_01_, beat_02_, etc.)
- Beats are sequential — earlier beats have lower pct values.`,
        },
        {
          role: 'user' as const,
          content: evidence.join('\n'),
        },
      ] as any,
      { temperature: 0.3, maxTokens: 3000 }
    );

    // Parse response
    const jsonText = response.content.replace(/```json\s*/g, '').replace(/```\s*/g, '').trim();
    let beats: any[];
    try {
      beats = JSON.parse(jsonText);
    } catch {
      const match = jsonText.match(/\[[\s\S]*\]/);
      if (match) beats = JSON.parse(match[0]);
      else throw new Error('LLM response not valid JSON array');
    }

    if (!Array.isArray(beats)) throw new Error('Expected JSON array of beats');

    const insert = db.prepare(
      `INSERT OR REPLACE INTO narrative_profile
       (field_name, field_label, field_value, field_index, story_pct_start, story_pct_end, characters_involved, tension_level, beat_type, knowledge_state, source)
       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'potential', 'engine')`
    );

    let count = 0;
    for (let i = 0; i < beats.length; i++) {
      const b = beats[i];
      insert.run(
        b.field_name ?? `beat_${String(i + 1).padStart(2, '0')}`,
        b.field_label ?? `Beat ${i + 1}`,
        b.field_value ?? '',
        i,
        b.story_pct_start ?? i / beats.length,
        b.story_pct_end ?? (i + 1) / beats.length,
        b.characters_involved ?? '',
        b.tension_level ?? 0.5,
        b.beat_type ?? 'rising_action'
      );
      count++;
    }

    return count;
  } catch (error) {
    const errMsg = error instanceof Error ? error.message : String(error);
    result.errors.push(`narrative_profile: ${errMsg}`);
    console.log(`    Error: ${errMsg.slice(0, 80)}`);
    return 0;
  }
}

// ═══════════════════════════════════════════════════════════════
// SWIMLANE OUTPUT
// Renders the narrative profile as a visual swimlane
// ═══════════════════════════════════════════════════════════════

function printSwimlane(db: Database.Database): void {
  const beats = db.prepare(
    'SELECT * FROM narrative_profile ORDER BY field_index'
  ).all() as Array<{
    field_name: string; field_label: string; field_value: string;
    field_index: number; story_pct_start: number; story_pct_end: number;
    characters_involved: string; tension_level: number; beat_type: string;
  }>;

  if (beats.length === 0) return;

  console.log(`\n${'═'.repeat(70)}`);
  console.log('NARRATIVE SWIMLANE — Story Flow');
  console.log(`${'═'.repeat(70)}\n`);

  const beatIcons: Record<string, string> = {
    exposition: '📖', inciting_incident: '⚡', rising_action: '📈',
    midpoint: '🔄', complication: '🌀', crisis: '💥',
    climax: '🔥', falling_action: '📉', resolution: '✅', denouement: '🌅',
  };

  for (const b of beats) {
    const icon = beatIcons[b.beat_type] ?? '●';
    const pctRange = `${(b.story_pct_start * 100).toFixed(0)}%-${(b.story_pct_end * 100).toFixed(0)}%`;
    const tensionBar = '█'.repeat(Math.round(b.tension_level * 10));

    console.log(`  ${icon} ${b.field_label.toUpperCase()} [${pctRange}]`);
    console.log(`  │ Type: ${b.beat_type}  Tension: ${tensionBar} (${b.tension_level.toFixed(1)})`);
    if (b.characters_involved) {
      console.log(`  │ Characters: ${b.characters_involved}`);
    }
    // Wrap field_value to ~70 chars per line
    const lines = wrapText(b.field_value, 65);
    for (const line of lines) {
      console.log(`  │ ${line}`);
    }
    console.log(`  │`);
  }
  console.log(`  ${'─'.repeat(68)}`);
}

// ═══════════════════════════════════════════════════════════════
// UTILITY FUNCTIONS
// ═══════════════════════════════════════════════════════════════

function loadTable<T>(db: Database.Database, sql: string): T[] {
  try {
    return db.prepare(sql).all() as T[];
  } catch {
    return [];
  }
}

function wrapText(text: string, width: number): string[] {
  if (!text) return [''];
  const words = text.split(/\s+/);
  const lines: string[] = [];
  let current = '';
  for (const word of words) {
    if (current.length + word.length + 1 > width) {
      lines.push(current);
      current = word;
    } else {
      current = current ? `${current} ${word}` : word;
    }
  }
  if (current) lines.push(current);
  return lines;
}

function ensureNarrativeTables(db: Database.Database): void {
  db.exec(`
    CREATE TABLE IF NOT EXISTS narrative_anchors (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      anchor_type TEXT NOT NULL, label TEXT NOT NULL, description TEXT,
      story_offset INTEGER, story_pct REAL, segment_name TEXT,
      characters_involved TEXT, tension_before REAL, tension_after REAL,
      computed_at TEXT DEFAULT (datetime('now'))
    );
    CREATE TABLE IF NOT EXISTS character_arcs (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      entity_name TEXT NOT NULL, arc_type TEXT,
      start_state TEXT, midpoint_state TEXT, end_state TEXT,
      trajectory REAL, intensity REAL, agency_score REAL,
      turning_point_offset INTEGER, turning_point_label TEXT,
      computed_at TEXT DEFAULT (datetime('now')),
      UNIQUE(entity_name)
    );
    CREATE TABLE IF NOT EXISTS story_roles (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      entity_name TEXT NOT NULL, role_type TEXT NOT NULL,
      confidence REAL DEFAULT 0, evidence TEXT,
      computed_at TEXT DEFAULT (datetime('now')),
      UNIQUE(entity_name, role_type)
    );
    CREATE TABLE IF NOT EXISTS scene_beats (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      scene_index INTEGER NOT NULL, scene_label TEXT,
      beat_type TEXT, tension_level REAL, dominant_emotion TEXT,
      entity_count INTEGER, dialogue_density REAL,
      computed_at TEXT DEFAULT (datetime('now'))
    );
    CREATE TABLE IF NOT EXISTS thematic_threads (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      theme_name TEXT NOT NULL, description TEXT,
      characters_embodying TEXT, first_appearance_pct REAL, peak_pct REAL,
      progression TEXT, computed_at TEXT DEFAULT (datetime('now')),
      UNIQUE(theme_name)
    );
    CREATE TABLE IF NOT EXISTS conflict_pairs (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      entity_a TEXT NOT NULL, entity_b TEXT NOT NULL,
      conflict_type TEXT, intensity REAL,
      hostile_exchanges INTEGER DEFAULT 0, tense_exchanges INTEGER DEFAULT 0,
      resolution_type TEXT, computed_at TEXT DEFAULT (datetime('now')),
      UNIQUE(entity_a, entity_b)
    );
    CREATE TABLE IF NOT EXISTS tension_curve (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      position_pct REAL NOT NULL, tension_value REAL NOT NULL,
      segment_label TEXT, contributing_factors TEXT,
      computed_at TEXT DEFAULT (datetime('now'))
    );
    CREATE TABLE IF NOT EXISTS emotional_throughline (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      position_pct REAL NOT NULL,
      hostile REAL DEFAULT 0, warm REAL DEFAULT 0, tense REAL DEFAULT 0,
      fearful REAL DEFAULT 0, playful REAL DEFAULT 0, reverent REAL DEFAULT 0, neutral REAL DEFAULT 0,
      dominant_emotion TEXT, segment_label TEXT,
      computed_at TEXT DEFAULT (datetime('now'))
    );
    CREATE TABLE IF NOT EXISTS pacing_rhythm (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      position_pct REAL NOT NULL,
      entity_density REAL DEFAULT 0, dialogue_ratio REAL DEFAULT 0,
      action_density REAL DEFAULT 0, pace_score REAL DEFAULT 0,
      pace_label TEXT, segment_label TEXT,
      computed_at TEXT DEFAULT (datetime('now'))
    );
    CREATE TABLE IF NOT EXISTS narrative_profile (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      field_name TEXT NOT NULL, field_label TEXT, field_value TEXT,
      field_index INTEGER DEFAULT 0, story_pct_start REAL, story_pct_end REAL,
      characters_involved TEXT, tension_level REAL, beat_type TEXT,
      knowledge_state TEXT DEFAULT 'empty', source TEXT DEFAULT 'engine',
      computed_at TEXT DEFAULT (datetime('now')),
      UNIQUE(field_name)
    );
  `);
}
