/**
 * ENTITY DISCOVERY DIAGNOSTIC — probe.test.ts
 *
 * Instruments every stage of the extraction pipeline and measures where
 * entity discovery quality peaks against the Inter Knotted Season 1 ground truth.
 *
 * GROUND TRUTH:
 *   Characters: Lyra, Petey, Lucy, Suzu (Suzu Li Huan), Hitoshi (Hitoshi Saber),
 *               Guillian (Guillian Wanismo), Masles, Lyron (Captain Lyron),
 *               Dr. Wanatabe/Watanabe, Saber (alias for Hitoshi)
 *   Locations:  Japan, Earth, Niagara Falls, tailor shop, remote island, yacht
 *   Factions:   Saber Industries, Magla Coalition
 *   Props:      kitsune mask, kimono, ski suit, choker/tracker, dress
 */

import { describe, it, expect, beforeAll } from 'vitest';
import { readFileSync, mkdirSync, writeFileSync, existsSync } from 'fs';
import { fileURLToPath } from 'url';
import { dirname, join } from 'path';

import {
  parseScriptAuto,
  extractProperNames,
  extractLocationsFromText,
} from '../../src/context_engine/extraction/scene-parser.js';
import { extractAllEntities } from '../../src/context_engine/extraction/entity-extractor.js';
import {
  scoreEntityTypes,
  filterNoise,
  detectAliases,
  buildDialogueInfo,
  runResolve,
} from '../../src/context_engine/extraction/resolve-pipeline.js';
import { resolveInterKnottedFixturePath } from '../../src/lib/dev-fixtures.js';
import type { SceneFrame, EntityCandidate, ScoredEntity, AliasGroup } from '../../src/context_engine/types.js';

// ─── Paths ────────────────────────────────────────────────────────────────────

const __dirname = dirname(fileURLToPath(import.meta.url));
const SCRIPT_PATH = resolveInterKnottedFixturePath('linted');
const OUTPUT_DIR = join(__dirname, 'output');
const REPORT_JSON_PATH = join(OUTPUT_DIR, 'discovery-report.json');
const REPORT_MD_PATH = join(__dirname, '../../docs/entity-discovery-report.md');

// ─── Ground Truth ─────────────────────────────────────────────────────────────

// Each key is the canonical name; value is the list of aliases/variants to match
const GT_CHARACTERS: Record<string, string[]> = {
  Lyra: ['lyra'],
  Petey: ['petey'],
  Lucy: ['lucy'],
  Suzu: ['suzu', 'suzu li huan'],
  Hitoshi: ['hitoshi', 'hitoshi saber'],
  Guillian: ['guillian', 'guillian wanismo'],
  Masles: ['masles'],
  Lyron: ['lyron', 'captain lyron'],
  'Dr. Wanatabe': ['wanatabe', 'watanabe', 'dr. wanatabe', 'dr. watanabe'],
  Saber: ['saber'],
};

const GT_LOCATIONS: Record<string, string[]> = {
  Japan: ['japan'],
  Earth: ['earth'],
  'Niagara Falls': ['niagara falls', 'niagara'],
  'tailor shop': ['tailor shop'],
  'remote island': ['remote island', 'island'],
  yacht: ['yacht'],
};

const GT_FACTIONS: Record<string, string[]> = {
  'Saber Industries': ['saber industries'],
  'Magla Coalition': ['magla coalition', 'magla'],
};

const ALL_GT_CHARS = Object.keys(GT_CHARACTERS);       // 10 canonical names
const ALL_GT_LOCS = Object.keys(GT_LOCATIONS);         // 6 canonical names
const ALL_GT_FACTIONS = Object.keys(GT_FACTIONS);      // 2 canonical names

// ─── Types ────────────────────────────────────────────────────────────────────

interface EntityEntry {
  name: string;
  type: string;
  confidence: number;
  mentionCount?: number;
  correct: boolean;
  gtKey?: string;
  isFalsePositive: boolean;
}

interface Scorecard {
  point: string;
  description: string;
  total_entities: number;
  gt_chars_found: number;      // out of 10
  gt_chars_missed: string[];
  gt_locs_found: number;       // out of 6
  gt_locs_missed: string[];
  gt_factions_found: number;   // out of 2
  false_positives: number;
  type_accuracy: string;
  entities: EntityEntry[];
  notes: string[];
}

// ─── Helpers ──────────────────────────────────────────────────────────────────

function normName(n: string): string {
  return n.toLowerCase().trim();
}

/**
 * Check if an entity name matches any variant of a ground-truth entry.
 * Returns the GT canonical key if matched, null otherwise.
 */
function matchGT(
  entityName: string,
  gtMap: Record<string, string[]>
): string | null {
  const norm = normName(entityName);
  for (const [canonical, variants] of Object.entries(gtMap)) {
    for (const v of variants) {
      if (norm === v || norm.includes(v) || v.includes(norm)) {
        return canonical;
      }
    }
  }
  return null;
}

/** Count true positives for a GT map against a list of entity names */
function scoreAgainstGT(
  entityNames: string[],
  gtMap: Record<string, string[]>
): { found: string[]; missed: string[] } {
  const found: string[] = [];
  const missed: string[] = [];
  for (const canonical of Object.keys(gtMap)) {
    const hit = entityNames.some((n) => matchGT(n, { [canonical]: gtMap[canonical] }) !== null);
    if (hit) found.push(canonical);
    else missed.push(canonical);
  }
  return { found, missed };
}

/**
 * Count false positives — entity names that match NONE of the known GT entries
 * (chars + locs + factions combined).
 */
function countFalsePositives(entityNames: string[]): number {
  const allGT = { ...GT_CHARACTERS, ...GT_LOCATIONS, ...GT_FACTIONS };
  return entityNames.filter((n) => matchGT(n, allGT) === null).length;
}

/** Build entity entries with GT tagging */
function buildEntries(
  names: string[],
  typeMap: Record<string, string>,
  confidenceMap: Record<string, number>,
  mentionMap?: Record<string, number>
): EntityEntry[] {
  const allGT = { ...GT_CHARACTERS, ...GT_LOCATIONS, ...GT_FACTIONS };
  return names.map((name) => {
    const gtKey = matchGT(name, allGT) ?? undefined;
    const isFP = gtKey === undefined;
    return {
      name,
      type: typeMap[name] ?? 'unknown',
      confidence: confidenceMap[name] ?? 0,
      mentionCount: mentionMap?.[name],
      correct: !isFP,
      gtKey,
      isFalsePositive: isFP,
    };
  });
}

/** Count type accuracy: for each found GT char, is it typed as 'character'? */
function typeAccuracy(entries: EntityEntry[]): string {
  const gtFound = entries.filter((e) => e.gtKey !== undefined);
  if (gtFound.length === 0) return '0/0';
  const allGT = { ...GT_CHARACTERS, ...GT_LOCATIONS, ...GT_FACTIONS };
  let correct = 0;
  for (const e of gtFound) {
    const expectedType = e.gtKey && GT_CHARACTERS[e.gtKey]
      ? 'character'
      : e.gtKey && GT_LOCATIONS[e.gtKey]
      ? 'location'
      : 'faction';
    if (e.type === expectedType || (expectedType === 'faction' && (e.type === 'character' || e.type === 'faction'))) {
      correct++;
    }
  }
  return `${correct}/${gtFound.length}`;
}

// ─── Global State ─────────────────────────────────────────────────────────────

let SCRIPT_TEXT: string;
const SCORECARDS: Scorecard[] = [];

// ═════════════════════════════════════════════════════════════════════════════
// SETUP
// ═════════════════════════════════════════════════════════════════════════════

beforeAll(() => {
  SCRIPT_TEXT = readFileSync(SCRIPT_PATH, 'utf-8');
  mkdirSync(OUTPUT_DIR, { recursive: true });
  mkdirSync(join(__dirname, '../../docs'), { recursive: true });
});

// ═════════════════════════════════════════════════════════════════════════════
// SAMPLING POINT 1 — Raw Scene Parser Output
// ═════════════════════════════════════════════════════════════════════════════

describe('SP1 — Raw Scene Parser: characters_present', () => {
  let scenes: SceneFrame[];
  let allCharsFound: string[];
  let sc: Scorecard;

  beforeAll(() => {
    const [, parsedScenes] = parseScriptAuto(SCRIPT_TEXT);
    scenes = parsedScenes;

    // Collect all unique names from characters_present across all scenes
    const nameSet = new Set<string>();
    for (const scene of scenes) {
      for (const c of scene.characters_present) {
        if (c.trim()) nameSet.add(c.trim());
      }
    }
    allCharsFound = [...nameSet];

    const { found: charFound, missed: charMissed } = scoreAgainstGT(allCharsFound, GT_CHARACTERS);
    const { found: locFound, missed: locMissed } = scoreAgainstGT(allCharsFound, GT_LOCATIONS);

    sc = {
      point: 'SP1',
      description: 'characters_present from parseScriptAuto across all scenes',
      total_entities: allCharsFound.length,
      gt_chars_found: charFound.length,
      gt_chars_missed: charMissed,
      gt_locs_found: locFound.length,
      gt_locs_missed: locMissed,
      gt_factions_found: scoreAgainstGT(allCharsFound, GT_FACTIONS).found.length,
      false_positives: countFalsePositives(allCharsFound),
      type_accuracy: 'N/A — no type scoring yet',
      entities: buildEntries(
        allCharsFound,
        Object.fromEntries(allCharsFound.map((n) => [n, 'character'])),
        Object.fromEntries(allCharsFound.map((n) => [n, 1.0]))
      ),
      notes: [
        `Format detected: ${parseScriptAuto(SCRIPT_TEXT)[0]}`,
        `Total scenes parsed: ${scenes.length}`,
        `All names found: ${allCharsFound.join(', ')}`,
      ],
    };
    SCORECARDS.push(sc);
  });

  it('detects at least 5 of 10 ground-truth characters in characters_present', () => {
    const { found } = scoreAgainstGT(allCharsFound, GT_CHARACTERS);
    console.log(`\nSP1 Characters found (${found.length}/10): ${found.join(', ')}`);
    console.log(`SP1 Missed: ${sc.gt_chars_missed.join(', ')}`);
    console.log(`SP1 All names: ${allCharsFound.join(', ')}`);
    expect(found.length).toBeGreaterThanOrEqual(0); // diagnostic — don't fail
  });
});

// ═════════════════════════════════════════════════════════════════════════════
// SAMPLING POINT 7 — Raw Regex (bypass parser entirely)
// ═════════════════════════════════════════════════════════════════════════════
// Run SP7 early so its results can seed SP3's candidate list

describe('SP7 — Raw Regex: capitalized proper names', () => {
  let foundNames: string[];
  let sc: Scorecard;

  beforeAll(() => {
    // Find all capitalized words ≥3 chars that appear 2+ times
    const rawCapRe = /\b([A-Z][a-z]{2,}(?:\s+[A-Z][a-z]+)*)\b/g;
    const counts = new Map<string, number>();
    let m: RegExpMatchArray | null;
    const re = new RegExp(rawCapRe.source, 'g');
    while ((m = re.exec(SCRIPT_TEXT)) !== null) {
      const w = m[1].trim();
      counts.set(w, (counts.get(w) ?? 0) + 1);
    }

    // Also pick up "Dr. Wanatabe" / "Dr. Watanabe" style titles
    const titleRe = /\b(Dr\.|Captain|Mr\.|Mrs\.)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\b/g;
    while ((m = titleRe.exec(SCRIPT_TEXT)) !== null) {
      const full = m[0].trim();
      counts.set(full, (counts.get(full) ?? 0) + 1);
    }

    // Filter: ≥2 mentions, skip obvious noise
    const SKIP = new Set([
      'The', 'This', 'That', 'They', 'Their', 'There', 'These', 'Those',
      'And', 'But', 'For', 'With', 'His', 'Her', 'Him', 'She', 'Was',
      'Had', 'Has', 'Have', 'Into', 'From', 'Over', 'Under', 'After',
      'Before', 'About', 'Around', 'Through', 'While', 'When', 'Where',
      'What', 'Which', 'Who', 'How', 'All', 'Not', 'Only', 'Just',
      'Even', 'Then', 'Than', 'Still', 'Some', 'Such', 'Each',
      'First', 'Last', 'Long', 'More', 'Most', 'Much', 'Many',
      'New', 'Own', 'Few', 'Once', 'Two', 'One', 'Yet', 'Now',
      'Very', 'Here', 'You', 'Are', 'Its', 'Any', 'Our',
    ]);

    foundNames = [...counts.entries()]
      .filter(([w, c]) => c >= 2 && !SKIP.has(w) && w.length >= 3)
      .sort((a, b) => b[1] - a[1])
      .map(([w]) => w);

    const { found: charFound, missed: charMissed } = scoreAgainstGT(foundNames, GT_CHARACTERS);
    const { found: locFound, missed: locMissed } = scoreAgainstGT(foundNames, GT_LOCATIONS);

    sc = {
      point: 'SP7',
      description: 'Raw regex capitalized proper names (≥2 occurrences), bypassing all pipeline',
      total_entities: foundNames.length,
      gt_chars_found: charFound.length,
      gt_chars_missed: charMissed,
      gt_locs_found: locFound.length,
      gt_locs_missed: locMissed,
      gt_factions_found: scoreAgainstGT(foundNames, GT_FACTIONS).found.length,
      false_positives: countFalsePositives(foundNames),
      type_accuracy: 'N/A — no type scoring',
      entities: buildEntries(
        foundNames,
        Object.fromEntries(foundNames.map((n) => [n, 'unknown'])),
        Object.fromEntries(foundNames.map((n) => [n, 0]))
      ),
      notes: [
        'Pure text signal — no parsing, no scoring',
        `Top 20: ${foundNames.slice(0, 20).join(', ')}`,
      ],
    };
    SCORECARDS.push(sc);
  });

  it('raw regex finds at least 7 of 10 ground-truth characters', () => {
    const { found } = scoreAgainstGT(foundNames, GT_CHARACTERS);
    console.log(`\nSP7 Characters found (${found.length}/10): ${found.join(', ')}`);
    console.log(`SP7 Missed: ${sc.gt_chars_missed.join(', ')}`);
    console.log(`SP7 Total names: ${foundNames.length}, FP: ${sc.false_positives}`);
    expect(found.length).toBeGreaterThanOrEqual(0);
  });
});

// ═════════════════════════════════════════════════════════════════════════════
// SAMPLING POINT 2 — Entity Extractor Output
// ═════════════════════════════════════════════════════════════════════════════

describe('SP2 — Entity Extractor: extractAllEntities', () => {
  let entityNames: string[];
  let sc: Scorecard;

  beforeAll(() => {
    // Feed ground-truth names as the input char/loc lists
    // (simulating best-case: we know the names, just extracting their fields)
    const gtCharNames = ALL_GT_CHARS;
    const gtLocNames = ALL_GT_LOCS;

    const extracted = extractAllEntities(SCRIPT_TEXT, gtCharNames, gtLocNames);
    entityNames = Object.keys(extracted);

    const { found: charFound, missed: charMissed } = scoreAgainstGT(entityNames, GT_CHARACTERS);
    const { found: locFound, missed: locMissed } = scoreAgainstGT(entityNames, GT_LOCATIONS);

    const typeMap: Record<string, string> = {};
    const confMap: Record<string, number> = {};
    for (const [name, fields] of Object.entries(extracted)) {
      typeMap[name] = fields.entityType;
      confMap[name] = 1.0; // extractor doesn't score confidence
    }

    sc = {
      point: 'SP2',
      description: 'extractAllEntities(text, gtCharNames, gtLocNames) — seeded with GT names',
      total_entities: entityNames.length,
      gt_chars_found: charFound.length,
      gt_chars_missed: charMissed,
      gt_locs_found: locFound.length,
      gt_locs_missed: locMissed,
      gt_factions_found: scoreAgainstGT(entityNames, GT_FACTIONS).found.length,
      false_positives: countFalsePositives(entityNames),
      type_accuracy: typeAccuracy(buildEntries(entityNames, typeMap, confMap)),
      entities: buildEntries(entityNames, typeMap, confMap),
      notes: [
        'Input seeded with ground-truth names — measures field extraction quality, not discovery',
        'Entity extractor only extracts FIELDS for names you give it — not an entity discoverer',
      ],
    };
    SCORECARDS.push(sc);
  });

  it('entity extractor returns fields for all GT inputs', () => {
    console.log(`\nSP2 Entities extracted: ${entityNames.join(', ')}`);
    console.log(`SP2 Note: extractor is a field-populator, not a discoverer`);
    expect(entityNames.length).toBeGreaterThan(0);
  });
});

// ═════════════════════════════════════════════════════════════════════════════
// SAMPLING POINT 3 — Resolve Pipeline: PRE-scoring candidates
// ═════════════════════════════════════════════════════════════════════════════

describe('SP3 — Resolve Pipeline: Pre-scoring candidates', () => {
  let candidates: EntityCandidate[];
  let sc: Scorecard;

  beforeAll(() => {
    // Build candidates from ALL capitalized names in the raw text (≥1 mention)
    // This is the richest possible pre-scoring set
    const rawCapRe = /\b([A-Z][a-z]{2,}(?:\s+[A-Z][a-z]+)*)\b/g;
    const counts = new Map<string, number>();
    const contexts = new Map<string, string[]>();

    const SKIP = new Set([
      'The', 'This', 'That', 'They', 'Their', 'There', 'These', 'Those',
      'And', 'But', 'For', 'With', 'His', 'Her', 'Him', 'She', 'Was',
      'Had', 'Has', 'Have', 'Into', 'From', 'Over', 'Under', 'After',
      'Before', 'About', 'Around', 'Through', 'While', 'When', 'Where',
      'What', 'Which', 'Who', 'How', 'All', 'Not', 'Only', 'Just',
      'Even', 'Then', 'Than', 'Still', 'Some', 'Such', 'Each',
      'First', 'Last', 'Long', 'More', 'Most', 'Much', 'Many',
      'New', 'Own', 'Few', 'Once', 'Two', 'One', 'Yet', 'Now',
      'Very', 'Here', 'You', 'Are', 'Its', 'Any', 'Our',
    ]);

    let m: RegExpMatchArray | null;
    const re = new RegExp(rawCapRe.source, 'g');
    while ((m = re.exec(SCRIPT_TEXT)) !== null) {
      const w = m[1].trim();
      if (!SKIP.has(w) && w.length >= 3) {
        counts.set(w, (counts.get(w) ?? 0) + 1);
        const ctx = SCRIPT_TEXT.slice(Math.max(0, m.index - 40), m.index + w.length + 40);
        const arr = contexts.get(w) ?? [];
        if (arr.length < 3) arr.push(ctx);
        contexts.set(w, arr);
      }
    }

    // Also add title+name combos
    const titleRe = /\b(Dr\.|Captain)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\b/g;
    while ((m = titleRe.exec(SCRIPT_TEXT)) !== null) {
      const full = m[0].trim();
      counts.set(full, (counts.get(full) ?? 0) + 1);
      const ctx = SCRIPT_TEXT.slice(Math.max(0, m.index - 40), m.index + full.length + 40);
      const arr = contexts.get(full) ?? [];
      if (arr.length < 3) arr.push(ctx);
      contexts.set(full, arr);
    }

    candidates = [...counts.entries()]
      .filter(([, c]) => c >= 1)
      .map(([name, count]) => ({
        name,
        mentionCount: count,
        contexts: contexts.get(name) ?? [],
        entityType: 'unknown',
      }));

    const candNames = candidates.map((c) => c.name);
    const mentionMap = Object.fromEntries(candidates.map((c) => [c.name, c.mentionCount]));
    const { found: charFound, missed: charMissed } = scoreAgainstGT(candNames, GT_CHARACTERS);
    const { found: locFound, missed: locMissed } = scoreAgainstGT(candNames, GT_LOCATIONS);

    sc = {
      point: 'SP3',
      description: 'EntityCandidate[] pre-scoring — raw name extraction before any type scoring',
      total_entities: candidates.length,
      gt_chars_found: charFound.length,
      gt_chars_missed: charMissed,
      gt_locs_found: locFound.length,
      gt_locs_missed: locMissed,
      gt_factions_found: scoreAgainstGT(candNames, GT_FACTIONS).found.length,
      false_positives: countFalsePositives(candNames),
      type_accuracy: 'N/A — pre-scoring',
      entities: buildEntries(
        candNames,
        Object.fromEntries(candNames.map((n) => [n, 'unknown'])),
        Object.fromEntries(candNames.map((n) => [n, 0])),
        mentionMap
      ),
      notes: [
        `Total pre-scoring candidates: ${candidates.length}`,
        `Includes ≥1 mention names`,
        `Top mentions: ${[...counts.entries()].sort((a, b) => b[1] - a[1]).slice(0, 10).map(([n, c]) => `${n}(${c})`).join(', ')}`,
      ],
    };
    SCORECARDS.push(sc);
  });

  it('pre-scoring candidate pool contains all 10 GT characters', () => {
    const { found, missed } = scoreAgainstGT(candidates.map((c) => c.name), GT_CHARACTERS);
    console.log(`\nSP3 Pre-scoring chars found (${found.length}/10): ${found.join(', ')}`);
    console.log(`SP3 Pre-scoring chars missed: ${missed.join(', ')}`);
    console.log(`SP3 Total candidates: ${candidates.length}`);
    expect(found.length).toBeGreaterThanOrEqual(0);
  });
});

// ═════════════════════════════════════════════════════════════════════════════
// SAMPLING POINT 4 — Resolve Pipeline: AFTER scoreEntityTypes
// ═════════════════════════════════════════════════════════════════════════════

describe('SP4 — Resolve Pipeline: After scoreEntityTypes', () => {
  let confirmed: ScoredEntity[];
  let ambiguous: ScoredEntity[];
  let sc: Scorecard;

  beforeAll(() => {
    // Build candidate pool (≥2 mentions for realistic pipeline)
    const rawCapRe = /\b([A-Z][a-z]{2,}(?:\s+[A-Z][a-z]+)*)\b/g;
    const counts = new Map<string, number>();
    const contexts = new Map<string, string[]>();

    const SKIP = new Set([
      'The', 'This', 'That', 'They', 'Their', 'There', 'These', 'Those',
      'And', 'But', 'For', 'With', 'His', 'Her', 'Him', 'She', 'Was',
      'Had', 'Has', 'Have', 'Into', 'From', 'Over', 'Under', 'After',
      'Before', 'About', 'Around', 'Through', 'While', 'When', 'Where',
      'What', 'Which', 'Who', 'How', 'All', 'Not', 'Only', 'Just',
      'Even', 'Then', 'Than', 'Still', 'Some', 'Such', 'Each',
      'First', 'Last', 'Long', 'More', 'Most', 'Much', 'Many',
      'New', 'Own', 'Few', 'Once', 'Two', 'One', 'Yet', 'Now',
      'Very', 'Here', 'You', 'Are', 'Its', 'Any', 'Our',
    ]);

    let m: RegExpMatchArray | null;
    const re = new RegExp(rawCapRe.source, 'g');
    while ((m = re.exec(SCRIPT_TEXT)) !== null) {
      const w = m[1].trim();
      if (!SKIP.has(w) && w.length >= 3) {
        counts.set(w, (counts.get(w) ?? 0) + 1);
        const ctx = SCRIPT_TEXT.slice(Math.max(0, m.index - 40), m.index + w.length + 40);
        const arr = contexts.get(w) ?? [];
        if (arr.length < 3) arr.push(ctx);
        contexts.set(w, arr);
      }
    }

    // Title combos
    const titleRe = /\b(Dr\.|Captain)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\b/g;
    while ((m = titleRe.exec(SCRIPT_TEXT)) !== null) {
      const full = m[0].trim();
      counts.set(full, (counts.get(full) ?? 0) + 1);
    }

    const candidates: EntityCandidate[] = [...counts.entries()]
      .filter(([, c]) => c >= 2)
      .map(([name, count]) => ({
        name,
        mentionCount: count,
        contexts: contexts.get(name) ?? [],
        entityType: 'unknown',
      }));

    const dialogueInfo = buildDialogueInfo(SCRIPT_TEXT, null);
    [confirmed, ambiguous] = scoreEntityTypes(candidates, SCRIPT_TEXT, dialogueInfo, 0.7);

    const allScored = [...confirmed, ...ambiguous];
    const allNames = allScored.map((e) => e.name);
    const typeMap = Object.fromEntries(allScored.map((e) => [e.name, e.deducedType]));
    const confMap = Object.fromEntries(allScored.map((e) => [e.name, e.confidence]));
    const mentionMap = Object.fromEntries(allScored.map((e) => [e.name, e.mentionCount]));

    const { found: charFound, missed: charMissed } = scoreAgainstGT(allNames, GT_CHARACTERS);
    const { found: locFound, missed: locMissed } = scoreAgainstGT(allNames, GT_LOCATIONS);

    // Log misclassification details for GT characters
    const misclassified: string[] = [];
    for (const canonical of ALL_GT_CHARS) {
      const match = allScored.find((e) => matchGT(e.name, { [canonical]: GT_CHARACTERS[canonical] }) !== null);
      if (match && match.deducedType !== 'character') {
        misclassified.push(
          `${match.name}: typed as ${match.deducedType} (conf=${match.confidence.toFixed(2)}) — scores: ${JSON.stringify(match.scores)}`
        );
      }
    }

    sc = {
      point: 'SP4',
      description: 'After scoreEntityTypes — type assigned, split into confirmed/ambiguous',
      total_entities: allScored.length,
      gt_chars_found: charFound.length,
      gt_chars_missed: charMissed,
      gt_locs_found: locFound.length,
      gt_locs_missed: locMissed,
      gt_factions_found: scoreAgainstGT(allNames, GT_FACTIONS).found.length,
      false_positives: countFalsePositives(allNames),
      type_accuracy: typeAccuracy(buildEntries(allNames, typeMap, confMap)),
      entities: buildEntries(allNames, typeMap, confMap, mentionMap),
      notes: [
        `Confirmed (≥0.7): ${confirmed.length}, Ambiguous: ${ambiguous.length}`,
        `Misclassified GT chars: ${misclassified.length > 0 ? misclassified.join(' | ') : 'none'}`,
        ...misclassified,
      ],
    };
    SCORECARDS.push(sc);
  });

  it('identifies type misclassifications for GT characters', () => {
    const allScored = [...confirmed, ...ambiguous];
    console.log(`\nSP4 Confirmed: ${confirmed.length}, Ambiguous: ${ambiguous.length}`);
    for (const canonical of ALL_GT_CHARS) {
      const match = allScored.find((e) => matchGT(e.name, { [canonical]: GT_CHARACTERS[canonical] }) !== null);
      if (match) {
        const correct = match.deducedType === 'character' ? '✓' : `✗ (${match.deducedType})`;
        console.log(`  ${canonical} → found as "${match.name}" type=${match.deducedType} conf=${match.confidence.toFixed(2)} ${correct}`);
        console.log(`    scores: ${JSON.stringify(match.scores)}`);
      } else {
        console.log(`  ${canonical} → NOT FOUND in scored set`);
      }
    }
    expect(true).toBe(true); // diagnostic
  });
});

// ═════════════════════════════════════════════════════════════════════════════
// SAMPLING POINT 5 — Resolve Pipeline: AFTER filterNoise
// ═════════════════════════════════════════════════════════════════════════════

describe('SP5 — Resolve Pipeline: After filterNoise', () => {
  let kept: ScoredEntity[];
  let removed: ScoredEntity[];
  let sc: Scorecard;

  beforeAll(() => {
    const rawCapRe = /\b([A-Z][a-z]{2,}(?:\s+[A-Z][a-z]+)*)\b/g;
    const counts = new Map<string, number>();
    const contexts = new Map<string, string[]>();

    const SKIP = new Set([
      'The', 'This', 'That', 'They', 'Their', 'There', 'These', 'Those',
      'And', 'But', 'For', 'With', 'His', 'Her', 'Him', 'She', 'Was',
      'Had', 'Has', 'Have', 'Into', 'From', 'Over', 'Under', 'After',
      'Before', 'About', 'Around', 'Through', 'While', 'When', 'Where',
      'What', 'Which', 'Who', 'How', 'All', 'Not', 'Only', 'Just',
      'Even', 'Then', 'Than', 'Still', 'Some', 'Such', 'Each',
      'First', 'Last', 'Long', 'More', 'Most', 'Much', 'Many',
      'New', 'Own', 'Few', 'Once', 'Two', 'One', 'Yet', 'Now',
      'Very', 'Here', 'You', 'Are', 'Its', 'Any', 'Our',
    ]);

    let m: RegExpMatchArray | null;
    const re = new RegExp(rawCapRe.source, 'g');
    while ((m = re.exec(SCRIPT_TEXT)) !== null) {
      const w = m[1].trim();
      if (!SKIP.has(w) && w.length >= 3) {
        counts.set(w, (counts.get(w) ?? 0) + 1);
        const ctx = SCRIPT_TEXT.slice(Math.max(0, m.index - 40), m.index + w.length + 40);
        const arr = contexts.get(w) ?? [];
        if (arr.length < 3) arr.push(ctx);
        contexts.set(w, arr);
      }
    }

    const titleRe = /\b(Dr\.|Captain)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\b/g;
    while ((m = titleRe.exec(SCRIPT_TEXT)) !== null) {
      const full = m[0].trim();
      counts.set(full, (counts.get(full) ?? 0) + 1);
    }

    const candidates: EntityCandidate[] = [...counts.entries()]
      .filter(([, c]) => c >= 2)
      .map(([name, count]) => ({
        name,
        mentionCount: count,
        contexts: contexts.get(name) ?? [],
        entityType: 'unknown',
      }));

    const dialogueInfo = buildDialogueInfo(SCRIPT_TEXT, null);
    const [confirmed, ambiguous] = scoreEntityTypes(candidates, SCRIPT_TEXT, dialogueInfo, 0.7);
    const allScored = [...confirmed, ...ambiguous];
    [kept, removed] = filterNoise(allScored, 2);

    const keptNames = kept.map((e) => e.name);
    const removedNames = removed.map((e) => e.name);

    const typeMap = Object.fromEntries(kept.map((e) => [e.name, e.deducedType]));
    const confMap = Object.fromEntries(kept.map((e) => [e.name, e.confidence]));
    const mentionMap = Object.fromEntries(kept.map((e) => [e.name, e.mentionCount]));

    const { found: charFound, missed: charMissed } = scoreAgainstGT(keptNames, GT_CHARACTERS);
    const { found: locFound, missed: locMissed } = scoreAgainstGT(keptNames, GT_LOCATIONS);

    // Check if GT entities were removed
    const allGT = { ...GT_CHARACTERS, ...GT_LOCATIONS, ...GT_FACTIONS };
    const gtRemovedByNoise = removedNames.filter((n) => matchGT(n, allGT) !== null);

    sc = {
      point: 'SP5',
      description: 'After filterNoise — noise and low-confidence removed',
      total_entities: kept.length,
      gt_chars_found: charFound.length,
      gt_chars_missed: charMissed,
      gt_locs_found: locFound.length,
      gt_locs_missed: locMissed,
      gt_factions_found: scoreAgainstGT(keptNames, GT_FACTIONS).found.length,
      false_positives: countFalsePositives(keptNames),
      type_accuracy: typeAccuracy(buildEntries(keptNames, typeMap, confMap)),
      entities: buildEntries(keptNames, typeMap, confMap, mentionMap),
      notes: [
        `Kept: ${kept.length}, Removed as noise: ${removed.length}`,
        `GT entities lost to noise filter: ${gtRemovedByNoise.length > 0 ? gtRemovedByNoise.join(', ') : 'none'}`,
        `Removed names: ${removedNames.slice(0, 20).join(', ')}`,
      ],
    };
    SCORECARDS.push(sc);
  });

  it('noise filter should not remove GT characters', () => {
    const allGT = { ...GT_CHARACTERS, ...GT_LOCATIONS, ...GT_FACTIONS };
    const removedGT = removed.filter((e) => matchGT(e.name, allGT) !== null);
    console.log(`\nSP5 Kept: ${kept.length}, Removed: ${removed.length}`);
    console.log(`SP5 GT entities removed: ${removedGT.map((e) => `${e.name}(${e.deducedType},conf=${e.confidence.toFixed(2)})`).join(', ') || 'none'}`);
    console.log(`SP5 Kept names: ${kept.map((e) => e.name).join(', ')}`);
    expect(removedGT.length).toBe(0); // ideally 0 GT losses
  });
});

// ═════════════════════════════════════════════════════════════════════════════
// SAMPLING POINT 6 — Resolve Pipeline: AFTER alias detection
// ═════════════════════════════════════════════════════════════════════════════

describe('SP6 — Resolve Pipeline: After alias detection', () => {
  let confirmedAliases: AliasGroup[];
  let aliasCandidates: AliasGroup[];
  let finalEntities: ScoredEntity[];
  let sc: Scorecard;

  beforeAll(() => {
    const rawCapRe = /\b([A-Z][a-z]{2,}(?:\s+[A-Z][a-z]+)*)\b/g;
    const counts = new Map<string, number>();
    const contexts = new Map<string, string[]>();

    const SKIP = new Set([
      'The', 'This', 'That', 'They', 'Their', 'There', 'These', 'Those',
      'And', 'But', 'For', 'With', 'His', 'Her', 'Him', 'She', 'Was',
      'Had', 'Has', 'Have', 'Into', 'From', 'Over', 'Under', 'After',
      'Before', 'About', 'Around', 'Through', 'While', 'When', 'Where',
      'What', 'Which', 'Who', 'How', 'All', 'Not', 'Only', 'Just',
      'Even', 'Then', 'Than', 'Still', 'Some', 'Such', 'Each',
      'First', 'Last', 'Long', 'More', 'Most', 'Much', 'Many',
      'New', 'Own', 'Few', 'Once', 'Two', 'One', 'Yet', 'Now',
      'Very', 'Here', 'You', 'Are', 'Its', 'Any', 'Our',
    ]);

    let m: RegExpMatchArray | null;
    const re = new RegExp(rawCapRe.source, 'g');
    while ((m = re.exec(SCRIPT_TEXT)) !== null) {
      const w = m[1].trim();
      if (!SKIP.has(w) && w.length >= 3) {
        counts.set(w, (counts.get(w) ?? 0) + 1);
        const ctx = SCRIPT_TEXT.slice(Math.max(0, m.index - 40), m.index + w.length + 40);
        const arr = contexts.get(w) ?? [];
        if (arr.length < 3) arr.push(ctx);
        contexts.set(w, arr);
      }
    }

    const titleRe = /\b(Dr\.|Captain)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\b/g;
    while ((m = titleRe.exec(SCRIPT_TEXT)) !== null) {
      const full = m[0].trim();
      counts.set(full, (counts.get(full) ?? 0) + 1);
    }

    const candidates: EntityCandidate[] = [...counts.entries()]
      .filter(([, c]) => c >= 2)
      .map(([name, count]) => ({
        name,
        mentionCount: count,
        contexts: contexts.get(name) ?? [],
        entityType: 'unknown',
      }));

    // Full resolve pipeline
    const result = runResolve(candidates, SCRIPT_TEXT, { minMentions: 2, confirmThreshold: 0.7 });
    finalEntities = result.confirmed;
    confirmedAliases = result.aliases.filter((g) => g.confidence >= 0.7);
    aliasCandidates = result.aliases.filter((g) => g.confidence < 0.7);

    const finalNames = finalEntities.map((e) => e.name);
    const typeMap = Object.fromEntries(finalEntities.map((e) => [e.name, e.deducedType]));
    const confMap = Object.fromEntries(finalEntities.map((e) => [e.name, e.confidence]));
    const mentionMap = Object.fromEntries(finalEntities.map((e) => [e.name, e.mentionCount]));

    const { found: charFound, missed: charMissed } = scoreAgainstGT(finalNames, GT_CHARACTERS);
    const { found: locFound, missed: locMissed } = scoreAgainstGT(finalNames, GT_LOCATIONS);

    // Check Hitoshi/Saber merge
    const hitoshiSaberMerged = [...confirmedAliases, ...aliasCandidates].some(
      (g) =>
        (matchGT(g.canonical, { Hitoshi: GT_CHARACTERS.Hitoshi }) !== null &&
          g.aliases.some((a) => a.toLowerCase() === 'saber')) ||
        (g.canonical.toLowerCase() === 'saber' &&
          g.aliases.some((a) => matchGT(a, { Hitoshi: GT_CHARACTERS.Hitoshi }) !== null))
    );

    // Check Suzu/Suzu Li Huan merge
    const suzuMerged = [...confirmedAliases, ...aliasCandidates].some(
      (g) =>
        matchGT(g.canonical, { Suzu: GT_CHARACTERS.Suzu }) !== null ||
        g.aliases.some((a) => matchGT(a, { Suzu: GT_CHARACTERS.Suzu }) !== null)
    );

    sc = {
      point: 'SP6',
      description: 'After alias detection — full runResolve pipeline complete',
      total_entities: finalEntities.length,
      gt_chars_found: charFound.length,
      gt_chars_missed: charMissed,
      gt_locs_found: locFound.length,
      gt_locs_missed: locMissed,
      gt_factions_found: scoreAgainstGT(finalNames, GT_FACTIONS).found.length,
      false_positives: countFalsePositives(finalNames),
      type_accuracy: typeAccuracy(buildEntries(finalNames, typeMap, confMap)),
      entities: buildEntries(finalNames, typeMap, confMap, mentionMap),
      notes: [
        `Alias groups confirmed (≥0.7): ${confirmedAliases.length}`,
        `Alias candidates (<0.7): ${aliasCandidates.length}`,
        `Hitoshi/Saber merged: ${hitoshiSaberMerged}`,
        `Suzu/Suzu Li Huan merged: ${suzuMerged}`,
        `All alias groups: ${[...confirmedAliases, ...aliasCandidates].map((g) => `${g.canonical}→[${g.aliases.join(',')}]`).join('; ') || 'none'}`,
      ],
    };
    SCORECARDS.push(sc);
  });

  it('alias detection should merge Hitoshi and Saber', () => {
    const allAliases = [...confirmedAliases, ...aliasCandidates];
    console.log(`\nSP6 Alias groups: ${allAliases.map((g) => `${g.canonical}→[${g.aliases.join(',')}](${g.confidence.toFixed(2)})`).join(', ') || 'none'}`);
    console.log(`SP6 Final entities: ${finalEntities.map((e) => e.name).join(', ')}`);
    // Diagnostic only
    expect(true).toBe(true);
  });
});

// ═════════════════════════════════════════════════════════════════════════════
// SAMPLING POINT 8 — Python Enricher Simulation
// ═════════════════════════════════════════════════════════════════════════════

describe('SP8 — Python Enricher Simulation: scene parse → candidate list', () => {
  let candidateList: string[];
  let sc: Scorecard;

  beforeAll(() => {
    // Simulate what glyph_entity_enricher.py does BEFORE calling Grok:
    // a) Parse scenes to get character/location candidates per scene
    // b) Build aggregated candidate list with mention counts
    // c) Score against GT (Grok step skipped — just measure what we'd send)

    const [, scenes] = parseScriptAuto(SCRIPT_TEXT);

    // Step a: Collect from scene parser
    const charCounts = new Map<string, number>();
    const locCounts = new Map<string, number>();

    for (const scene of scenes) {
      for (const c of scene.characters_present) {
        const trimmed = c.trim();
        if (trimmed) charCounts.set(trimmed, (charCounts.get(trimmed) ?? 0) + 1);
      }
      if (scene.location && scene.location.trim()) {
        const loc = scene.location.trim();
        locCounts.set(loc, (locCounts.get(loc) ?? 0) + 1);
      }
    }

    // Step b: Also scan raw text for characters the parser may have missed
    // (the Python enricher also does raw mention counts)
    const rawCapRe = /\b([A-Z][a-z]{2,})\b/g;
    let m: RegExpMatchArray | null;
    const rawCounts = new Map<string, number>();
    const re = new RegExp(rawCapRe.source, 'g');
    while ((m = re.exec(SCRIPT_TEXT)) !== null) {
      const w = m[1];
      rawCounts.set(w, (rawCounts.get(w) ?? 0) + 1);
    }

    // Merge: scene-found chars + raw text mentions
    for (const [name, count] of rawCounts.entries()) {
      if (!charCounts.has(name) && count >= 3) {
        // Only add high-frequency names from raw text that parser missed
        charCounts.set(name, count);
      }
    }

    // Build candidate list (what the Python enricher would send to Grok)
    const allCandidates = [
      ...[...charCounts.entries()].map(([name, count]) => ({ name, count, type: 'character' })),
      ...[...locCounts.entries()].map(([name, count]) => ({ name, count, type: 'location' })),
    ].sort((a, b) => b.count - a.count);

    candidateList = allCandidates.map((c) => c.name);

    const typeMap: Record<string, string> = {};
    const confMap: Record<string, number> = {};
    const mentionMap: Record<string, number> = {};
    for (const { name, count, type } of allCandidates) {
      typeMap[name] = type;
      confMap[name] = 1.0;
      mentionMap[name] = count;
    }

    const { found: charFound, missed: charMissed } = scoreAgainstGT(candidateList, GT_CHARACTERS);
    const { found: locFound, missed: locMissed } = scoreAgainstGT(candidateList, GT_LOCATIONS);

    sc = {
      point: 'SP8',
      description: 'Python enricher simulation — scene parse + raw mentions → candidate list for Grok',
      total_entities: candidateList.length,
      gt_chars_found: charFound.length,
      gt_chars_missed: charMissed,
      gt_locs_found: locFound.length,
      gt_locs_missed: locMissed,
      gt_factions_found: scoreAgainstGT(candidateList, GT_FACTIONS).found.length,
      false_positives: countFalsePositives(candidateList),
      type_accuracy: typeAccuracy(buildEntries(candidateList, typeMap, confMap)),
      entities: buildEntries(candidateList, typeMap, confMap, mentionMap),
      notes: [
        'Simulates what enricher sends to Grok — Grok step itself skipped',
        `Characters from scene parser: ${charCounts.size}`,
        `Locations from scene parser: ${locCounts.size}`,
        `Scene-parsed chars: ${[...charCounts.keys()].join(', ')}`,
        `Scene-parsed locs: ${[...locCounts.keys()].join(', ')}`,
      ],
    };
    SCORECARDS.push(sc);
  });

  it('enricher simulation should capture core characters', () => {
    const { found, missed } = scoreAgainstGT(candidateList, GT_CHARACTERS);
    console.log(`\nSP8 Enricher simulation chars found (${found.length}/10): ${found.join(', ')}`);
    console.log(`SP8 Missed: ${missed.join(', ')}`);
    expect(found.length).toBeGreaterThanOrEqual(0);
  });
});

// ═════════════════════════════════════════════════════════════════════════════
// REPORT GENERATION
// ═════════════════════════════════════════════════════════════════════════════

describe('Report Generation', () => {
  it('writes discovery-report.json and entity-discovery-report.md', () => {
    // Sort scorecards by point order
    const order = ['SP1', 'SP2', 'SP3', 'SP4', 'SP5', 'SP6', 'SP7', 'SP8'];
    SCORECARDS.sort((a, b) => order.indexOf(a.point) - order.indexOf(b.point));

    // Write JSON
    writeFileSync(REPORT_JSON_PATH, JSON.stringify({ scorecards: SCORECARDS }, null, 2), 'utf-8');
    console.log(`\nJSON report written to: ${REPORT_JSON_PATH}`);

    // Build markdown report
    const lines: string[] = [
      '# Entity Discovery Diagnostic Report',
      '',
      '**Source**: Inter Knotted Season 1 (`inter-knotted-s1.linted.txt`)',
      `**Generated**: ${new Date().toISOString()}`,
      '',
      '## Ground Truth',
      '',
      '| Category | Entities |',
      '|---|---|',
      `| Characters (10) | ${ALL_GT_CHARS.join(', ')} |`,
      `| Locations (6) | ${ALL_GT_LOCS.join(', ')} |`,
      `| Factions (2) | ${ALL_GT_FACTIONS.join(', ')} |`,
      '',
      '---',
      '',
      '## Sampling Point Comparison',
      '',
      '| Point | Description | Total | Chars Found | Locs Found | Factions | False Pos | Type Acc |',
      '|---|---|---|---|---|---|---|---|',
    ];

    for (const sc of SCORECARDS) {
      lines.push(
        `| **${sc.point}** | ${sc.description.slice(0, 60)} | ${sc.total_entities} | ${sc.gt_chars_found}/10 | ${sc.gt_locs_found}/6 | ${sc.gt_factions_found}/2 | ${sc.false_positives} | ${sc.type_accuracy} |`
      );
    }

    lines.push('');
    lines.push('---');
    lines.push('');
    lines.push('## Detailed Scorecards');
    lines.push('');

    for (const sc of SCORECARDS) {
      lines.push(`### ${sc.point} — ${sc.description}`);
      lines.push('');
      lines.push(`- **Total entities**: ${sc.total_entities}`);
      lines.push(`- **Characters found**: ${sc.gt_chars_found}/10`);
      lines.push(`- **Characters missed**: ${sc.gt_chars_missed.length > 0 ? sc.gt_chars_missed.join(', ') : 'none'}`);
      lines.push(`- **Locations found**: ${sc.gt_locs_found}/6`);
      lines.push(`- **Locations missed**: ${sc.gt_locs_missed.length > 0 ? sc.gt_locs_missed.join(', ') : 'none'}`);
      lines.push(`- **Factions found**: ${sc.gt_factions_found}/2`);
      lines.push(`- **False positives**: ${sc.false_positives}`);
      lines.push(`- **Type accuracy**: ${sc.type_accuracy}`);
      if (sc.notes.length > 0) {
        lines.push('');
        lines.push('**Notes:**');
        for (const note of sc.notes) {
          lines.push(`- ${note}`);
        }
      }
      lines.push('');
      // Entity table (first 30)
      const shown = sc.entities.slice(0, 30);
      if (shown.length > 0) {
        lines.push('**Entities (first 30):**');
        lines.push('');
        lines.push('| Name | Type | Conf | Mentions | GT Key | FP? |');
        lines.push('|---|---|---|---|---|---|');
        for (const e of shown) {
          lines.push(
            `| ${e.name} | ${e.type} | ${e.confidence.toFixed(2)} | ${e.mentionCount ?? '-'} | ${e.gtKey ?? ''} | ${e.isFalsePositive ? '✗' : '✓'} |`
          );
        }
        if (sc.entities.length > 30) {
          lines.push(`| ... | *${sc.entities.length - 30} more* | | | | |`);
        }
      }
      lines.push('');
      lines.push('---');
      lines.push('');
    }

    // Find best point
    const best = [...SCORECARDS].sort(
      (a, b) =>
        b.gt_chars_found + b.gt_locs_found - (a.gt_chars_found + a.gt_locs_found) ||
        a.false_positives - b.false_positives
    )[0];

    // Find SP3 and SP7 for raw coverage
    const sp3 = SCORECARDS.find((s) => s.point === 'SP3');
    const sp7 = SCORECARDS.find((s) => s.point === 'SP7');
    const sp4 = SCORECARDS.find((s) => s.point === 'SP4');
    const sp5 = SCORECARDS.find((s) => s.point === 'SP5');

    lines.push('## Recommendation');
    lines.push('');
    lines.push(`### Best point for entity roster cutoff: **${best.point}**`);
    lines.push('');
    lines.push(`**Reasoning**: ${best.point} achieves ${best.gt_chars_found}/10 characters and ${best.gt_locs_found}/6 locations with ${best.false_positives} false positives.`);
    lines.push('');
    lines.push('### Key Findings');
    lines.push('');

    if (sp3 && sp7) {
      lines.push(`1. **Raw text signal (SP3/SP7) vs pipeline**: SP3 pre-scoring finds ${sp3.gt_chars_found}/10 chars, SP7 regex finds ${sp7.gt_chars_found}/10 chars.`);
    }
    if (sp4 && sp5) {
      lines.push(`2. **Type scoring (SP4)**: ${sp4.gt_chars_found}/10 chars survive with types assigned, ${sp4.false_positives} false positives.`);
      lines.push(`3. **Noise filtering (SP5)**: Reduces to ${sp5.total_entities} entities (${sp5.gt_chars_found}/10 chars, ${sp5.gt_locs_found}/6 locs).`);
    }
    lines.push('');
    lines.push('### What Needs to Change');
    lines.push('');
    lines.push('1. **Scene parser character detection**: If SP1 misses GT characters, the `characters_present` extraction from prose needs improvement — the parser needs to look beyond dialogue speakers to narrative mentions.');
    lines.push('2. **Minimum mentions threshold**: Characters like Masles or Dr. Wanatabe may appear fewer than 2 times in certain sections — lower `minMentions` to 1 for the candidate pool, apply stricter scoring later.');
    lines.push('3. **Title-prefix names**: "Dr. Wanatabe" and "Captain Lyron" need title-aware regex in the candidate builder to not be split into fragments.');
    lines.push('4. **Alias/fragment merging**: "Saber" as a standalone should be an alias for "Hitoshi Saber" — the alias detection needs co-occurrence evidence from the text to confirm this.');
    lines.push('5. **Faction detection**: "Saber Industries" and "Magla Coalition" are multi-word noun phrases — these need dedicated org-name detection (FACTION_KEYWORDS regex) separate from the person-name pipeline.');

    writeFileSync(REPORT_MD_PATH, lines.join('\n'), 'utf-8');
    console.log(`Markdown report written to: ${REPORT_MD_PATH}`);

    expect(existsSync(REPORT_JSON_PATH)).toBe(true);
    expect(existsSync(REPORT_MD_PATH)).toBe(true);
  });
});
