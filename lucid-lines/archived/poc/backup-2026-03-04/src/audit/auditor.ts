/**
 * Audit Orchestrator
 * ===================
 * Chains all audit steps into a single pipeline:
 *   1. Score entity types (programmatic deduction)
 *   2. Detect aliases (graph neighbor overlap + name analysis)
 *   3. Detect scene boundaries (entity-set Jaccard similarity)
 *   4. Build graph-closeness batches (for Polish)
 *   5. LLM audit for ambiguous candidates (optional)
 *
 * Input: wash roster + corrected script + existing graph data
 * Output: verified roster, scene map, batches ready for Polish
 */

import { readFileSync } from 'fs';
import { scoreEntityTypes } from './type-scorer.js';
import type { DialogueInfo, TypeScorerResult, ScoredEntity } from './type-scorer.js';
import { detectScenes } from './scene-detector.js';
import type { SceneDetectionResult } from './scene-detector.js';
import { detectAliases } from './alias-detector.js';
import type { AliasDetectorResult, AliasGroup } from './alias-detector.js';
import { buildClosenessBatches } from './batch-grouper.js';
import type { EntityBatch } from './batch-grouper.js';
import { parseDialogue, buildDialogueEdges, buildDialogueStats } from '../wash/dialogue-parser.js';
import type { EntityCandidate, WashResult } from '../wash/wash-pipeline.js';

// ─── Types ─────────────────────────────────────────────────

export interface AuditResult {
  /** Entities confirmed with high confidence types */
  confirmed: ScoredEntity[];
  /** Entities needing LLM audit (ambiguous types) */
  ambiguous: ScoredEntity[];
  /** Entities classified as noise (removed from pipeline) */
  noise: ScoredEntity[];
  /** Entities classified as partial references */
  partials: ScoredEntity[];
  /** Detected alias groups (confirmed) */
  confirmedAliases: AliasGroup[];
  /** Alias candidates for LLM audit */
  aliaseCandidates: AliasGroup[];
  /** Scene detection result */
  scenes: SceneDetectionResult;
  /** Batches ready for Polish (graph-closeness grouped) */
  batches: EntityBatch[];
  /** Stats summary */
  stats: {
    totalCandidates: number;
    confirmed: number;
    ambiguous: number;
    noise: number;
    partials: number;
    confirmedAliases: number;
    aliasCandidates: number;
    scenes: number;
    batches: number;
  };
}

export interface AuditOptions {
  /** Confidence threshold for type confirmation (default 0.7) */
  confirmThreshold?: number;
  /** Confidence threshold for alias confirmation (default 0.7) */
  aliasThreshold?: number;
  /** Maximum batch size (default 15) */
  maxBatchSize?: number;
  /** Minimum mentions to include in type scoring (default 2) */
  minMentions?: number;
  /** Graph adjacency data from existing DB */
  graphEdges?: Map<string, Set<string>>;
  /** Community assignments from existing graph analysis */
  communities?: Map<string, string>;
  /** Blocklist from wash verification */
  blocklist?: Array<{ termA: string; termB: string }>;
  /** Pitch mode: include partials in batches for LLM classification */
  pitchMode?: boolean;
}

// ─── Dialogue Info Builder ────────────────────────────────

/**
 * Build DialogueInfo from script text and roster for type scoring.
 */
function buildDialogueInfo(
  scriptText: string,
  roster: EntityCandidate[]
): DialogueInfo {
  const knownChars = roster
    .filter(e => e.mentionCount >= 3)
    .map(e => e.name);

  const lines = parseDialogue(scriptText, knownChars);
  const edges = buildDialogueEdges(lines);

  const speakerLines = new Map<string, number>();
  const speakerAddressees = new Map<string, Set<string>>();
  const addressees = new Set<string>();

  for (const line of lines) {
    const speaker = line.speaker.toLowerCase();
    speakerLines.set(speaker, (speakerLines.get(speaker) ?? 0) + 1);
  }

  for (const edge of edges) {
    const speaker = edge.speaker.toLowerCase();
    const addressee = edge.addressee.toLowerCase();

    if (!speakerAddressees.has(speaker)) {
      speakerAddressees.set(speaker, new Set());
    }
    speakerAddressees.get(speaker)!.add(addressee);
    addressees.add(addressee);
  }

  return { speakerLines, speakerAddressees, addressees };
}

// ─── Main Audit Pipeline ─────────────────────────────────

/**
 * Run the full audit pipeline.
 *
 * @param roster - Entity candidates from wash pipeline
 * @param scriptText - The corrected script text (.clean.txt)
 * @param options - Audit configuration
 */
export function runAudit(
  roster: EntityCandidate[],
  scriptText: string,
  options: AuditOptions = {}
): AuditResult {
  const {
    confirmThreshold = 0.7,
    aliasThreshold = 0.7,
    maxBatchSize = 15,
    minMentions = 2,
    graphEdges = new Map(),
    communities = new Map(),
    blocklist = [],
    pitchMode = false,
  } = options;

  console.log(`\n${'═'.repeat(60)}`);
  console.log(`AUDIT PIPELINE`);
  console.log(`${'═'.repeat(60)}\n`);

  // Filter roster by minimum mentions
  const filtered = roster.filter(e => e.mentionCount >= minMentions);
  console.log(`[1/5] Candidates: ${filtered.length} (≥${minMentions} mentions from ${roster.length} total)`);

  // ─── Step 1: Dialogue analysis for type scoring ──────
  console.log(`[2/5] Building dialogue info...`);
  const dialogueInfo = buildDialogueInfo(scriptText, filtered);
  console.log(`  Speakers found: ${dialogueInfo.speakerLines.size}`);
  console.log(`  Addressees found: ${dialogueInfo.addressees.size}`);

  // ─── Step 2: Score entity types ──────────────────────
  console.log(`[3/5] Scoring entity types...`);
  const typeResult = scoreEntityTypes(
    filtered,
    scriptText,
    dialogueInfo,
    graphEdges,
    confirmThreshold
  );

  // Separate noise and partials from ambiguous
  const noise = typeResult.confirmed.filter(e => e.deducedType === 'noise');
  const partials = typeResult.confirmed.filter(e => e.deducedType === 'partial');
  const confirmedEntities = typeResult.confirmed.filter(
    e => e.deducedType !== 'noise' && e.deducedType !== 'partial'
  );

  // Also filter noise/partials from ambiguous
  const ambiguousEntities = typeResult.ambiguous.filter(
    e => e.deducedType !== 'noise' && e.deducedType !== 'partial'
  );
  const ambiguousNoise = typeResult.ambiguous.filter(e => e.deducedType === 'noise');
  const ambiguousPartials = typeResult.ambiguous.filter(e => e.deducedType === 'partial');

  const allNoise = [...noise, ...ambiguousNoise];
  const allPartials = [...partials, ...ambiguousPartials];

  console.log(`  Confirmed: ${confirmedEntities.length}`);
  console.log(`  Ambiguous: ${ambiguousEntities.length}`);
  console.log(`  Noise: ${allNoise.length}`);
  console.log(`  Partials: ${allPartials.length}`);

  // Type breakdown for confirmed
  const typeBreakdown = new Map<string, number>();
  for (const e of confirmedEntities) {
    typeBreakdown.set(e.deducedType, (typeBreakdown.get(e.deducedType) ?? 0) + 1);
  }
  for (const [type, count] of typeBreakdown) {
    console.log(`    ${type}: ${count}`);
  }

  // ─── Step 3: Detect aliases ─────────────────────────
  console.log(`[4/5] Detecting aliases...`);
  // In pitch mode, include partials in the entity pool (LLM will classify them)
  const allEntities = pitchMode
    ? [...confirmedEntities, ...ambiguousEntities, ...allPartials]
    : [...confirmedEntities, ...ambiguousEntities];
  const aliasResult = detectAliases(
    allEntities,
    scriptText,
    graphEdges.size > 0 ? graphEdges : undefined,
    blocklist,
    aliasThreshold
  );

  console.log(`  Confirmed alias groups: ${aliasResult.confirmed.length}`);
  for (const g of aliasResult.confirmed) {
    console.log(`    ${g.canonical} ← [${g.aliases.join(', ')}] (${(g.confidence * 100).toFixed(0)}%)`);
  }
  console.log(`  Alias candidates (for LLM): ${aliasResult.candidates.length}`);
  for (const g of aliasResult.candidates) {
    console.log(`    ${g.canonical} ← [${g.aliases.join(', ')}] (${(g.confidence * 100).toFixed(0)}%)`);
  }

  // ─── Step 4: Detect scenes ─────────────────────────
  console.log(`[5/5] Detecting scenes...`);
  const sceneResult = detectScenes(scriptText, filtered);

  console.log(`  Method: ${sceneResult.method}`);
  console.log(`  Scenes: ${sceneResult.stats.totalScenes}`);
  console.log(`  Avg entities/scene: ${sceneResult.stats.avgEntitiesPerScene}`);
  console.log(`  Avg scene length: ${sceneResult.stats.avgSceneLength} chars`);

  // Show first few scenes
  for (const scene of sceneResult.scenes.slice(0, 5)) {
    const topEntities = scene.entities.slice(0, 5).join(', ');
    console.log(`    ${scene.title} (${scene.entities.length} entities: ${topEntities})`);
  }
  if (sceneResult.scenes.length > 5) {
    console.log(`    ... and ${sceneResult.scenes.length - 5} more scenes`);
  }

  // ─── Build batches ─────────────────────────────────
  console.log(`\nBuilding graph-closeness batches...`);
  const batches = buildClosenessBatches(
    allEntities,
    communities,
    graphEdges,
    [...aliasResult.confirmed, ...aliasResult.candidates],
    maxBatchSize
  );

  console.log(`  Batches: ${batches.length}`);
  for (const batch of batches) {
    console.log(`    Batch ${batch.id}: ${batch.entities.length} entities (${batch.reason})`);
  }

  // ─── Summary ───────────────────────────────────────
  const stats = {
    totalCandidates: filtered.length,
    confirmed: confirmedEntities.length,
    ambiguous: ambiguousEntities.length,
    noise: allNoise.length,
    partials: allPartials.length,
    confirmedAliases: aliasResult.confirmed.length,
    aliasCandidates: aliasResult.candidates.length,
    scenes: sceneResult.stats.totalScenes,
    batches: batches.length,
  };

  console.log(`\n${'═'.repeat(60)}`);
  console.log(`AUDIT COMPLETE`);
  console.log(`  Confirmed entities: ${stats.confirmed}`);
  console.log(`  Ambiguous (→ LLM): ${stats.ambiguous}`);
  console.log(`  Noise removed: ${stats.noise}`);
  console.log(`  Partials flagged: ${stats.partials}`);
  console.log(`  Alias groups: ${stats.confirmedAliases} confirmed, ${stats.aliasCandidates} candidates`);
  console.log(`  Scenes detected: ${stats.scenes} (${sceneResult.method})`);
  console.log(`  Polish batches: ${stats.batches}`);
  console.log(`  API cost: $0.00 (pure computation)`);
  console.log(`${'═'.repeat(60)}\n`);

  return {
    confirmed: confirmedEntities,
    ambiguous: ambiguousEntities,
    noise: allNoise,
    partials: allPartials,
    confirmedAliases: aliasResult.confirmed,
    aliaseCandidates: aliasResult.candidates,
    scenes: sceneResult,
    batches,
    stats,
  };
}
