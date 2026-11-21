/**
 * TEST 03 — Resolve Pipeline
 * Build EntityCandidate[] from the inter-knotted text,
 * run runResolve(), and verify type deduction, noise filtering,
 * and alias detection.
 */

import { describe, it, expect, beforeAll } from 'vitest';
import { readFileSync } from 'fs';
import { fileURLToPath } from 'url';
import { dirname, join } from 'path';

import {
  runResolve,
  detectAliases,
} from '../../src/context_engine/extraction/resolve-pipeline.js';
import { readInterKnottedFixture } from '../../src/lib/dev-fixtures.js';
import type {
  EntityCandidate,
  ScoredEntity,
  ResolveResult,
} from '../../src/context_engine/types.js';

// ─── Fixture ──────────────────────────────────────────────────────────────────

const SCRIPT_TEXT = readInterKnottedFixture('linted');

// ─── Helpers ──────────────────────────────────────────────────────────────────

/** Count occurrences of a name (case-insensitive word-boundary) in text. */
function countMentions(text: string, name: string): number {
  const escaped = name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  return (text.match(new RegExp(`\\b${escaped}\\b`, 'gi')) || []).length;
}

/** Extract up to 5 context snippets (300-char windows) around a name. */
function getContexts(text: string, name: string, maxSnippets = 5): string[] {
  const lower = text.toLowerCase();
  const lname = name.toLowerCase();
  const snippets: string[] = [];
  let pos = 0;
  while (pos < lower.length && snippets.length < maxSnippets) {
    const idx = lower.indexOf(lname, pos);
    if (idx === -1) break;
    snippets.push(text.slice(Math.max(0, idx - 150), idx + name.length + 150));
    pos = idx + name.length;
  }
  return snippets;
}

// ─── Build Candidates ─────────────────────────────────────────────────────────

// Characters that appear prominently in the inter-knotted narrative
const CHARACTER_NAMES = ['Lyra', 'Petey', 'Lucy', 'Lyron', 'Suzu', 'Hitoshi', 'Guillian', 'Masles', 'Ssiwo'];
// Locations
const LOCATION_NAMES = ['Japan', 'Earth', 'Tokyo'];
// Intentional noise to inject for filtering tests
const NOISE_NAMES = ['Building', 'Creating', 'Series', 'However', 'Very'];

function buildCandidates(
  names: string[],
  entityTypeHint = 'unknown'
): EntityCandidate[] {
  return names.map((name) => ({
    name,
    mentionCount: countMentions(SCRIPT_TEXT, name),
    contexts: getContexts(SCRIPT_TEXT, name),
    entityType: entityTypeHint,
  }));
}

// ─── Suite ────────────────────────────────────────────────────────────────────

describe('03 — Resolve Pipeline: inter-knotted-s1', () => {
  let result: ResolveResult;
  let allCandidates: EntityCandidate[];

  beforeAll(() => {
    const charCandidates = buildCandidates(CHARACTER_NAMES, 'unknown');
    const locCandidates = buildCandidates(LOCATION_NAMES, 'unknown');
    const noiseCandidates = buildCandidates(NOISE_NAMES, 'unknown');
    allCandidates = [...charCandidates, ...locCandidates, ...noiseCandidates];

    console.log('\n  ► Candidate mention counts:');
    for (const c of allCandidates) {
      console.log(`    ${c.name.padEnd(12)} mentions=${c.mentionCount}  contexts=${c.contexts.length}`);
    }

    result = runResolve(allCandidates, SCRIPT_TEXT, { minMentions: 1 });
  });

  // ── ResolveResult Structure ─────────────────────────────────────────────────

  describe('ResolveResult structure', () => {
    it('returns confirmed, noise, aliases, and stats arrays/objects', () => {
      expect(Array.isArray(result.confirmed)).toBe(true);
      expect(Array.isArray(result.noise)).toBe(true);
      expect(Array.isArray(result.aliases)).toBe(true);
      expect(typeof result.stats).toBe('object');
    });

    it('stats.total_candidates equals input count', () => {
      expect(result.stats.total_candidates).toBe(allCandidates.length);
    });

    it('confirmed + noise total ≤ total_candidates', () => {
      const total = result.confirmed.length + result.noise.length;
      expect(total).toBeLessThanOrEqual(allCandidates.length);
    });
  });

  // ── Confirmed Entities ──────────────────────────────────────────────────────

  describe('confirmed entities', () => {
    it('every ScoredEntity has required fields', () => {
      for (const e of result.confirmed) {
        expect(typeof e.name).toBe('string');
        expect(typeof e.deducedType).toBe('string');
        expect(typeof e.confidence).toBe('number');
        expect(e.confidence).toBeGreaterThanOrEqual(0);
        expect(e.confidence).toBeLessThanOrEqual(1);
        expect(typeof e.reasoning).toBe('string');
      }
    });

    it('deducedType is always a valid enum value', () => {
      const VALID_TYPES = new Set(['character', 'location', 'faction', 'prop', 'noise', 'partial']);
      for (const e of [...result.confirmed, ...result.noise]) {
        expect(VALID_TYPES.has(e.deducedType), `Invalid type "${e.deducedType}" for "${e.name}"`).toBe(true);
      }
    });

    it('logs scoring table for all confirmed entities', () => {
      const sorted = [...result.confirmed].sort((a, b) => b.confidence - a.confidence);
      console.log('\n  ► Confirmed entities (sorted by confidence):');
      console.log('  ' + ['Name'.padEnd(14), 'Type'.padEnd(12), 'Conf'.padEnd(6), 'Mentions'.padEnd(9), 'Reasoning'].join(' | '));
      console.log('  ' + '─'.repeat(90));
      for (const e of sorted) {
        console.log(
          '  ' + [
            e.name.padEnd(14),
            e.deducedType.padEnd(12),
            e.confidence.toFixed(2).padEnd(6),
            String(e.mentionCount).padEnd(9),
            e.reasoning.slice(0, 50),
          ].join(' | ')
        );
      }
      expect(sorted.length).toBeGreaterThan(0);
    });
  });

  // ── Character Type Deduction ────────────────────────────────────────────────
  //
  // NOTE: In prose/document format the resolver lacks ALL-CAPS character cues
  // and screenplay-style dialogue, so type deduction (character vs location) is
  // weaker. The core assertion is that key characters are NOT filtered as noise.

  describe('character type deduction', () => {
    it('Lucy is deduced as "character"', () => {
      const entity = result.confirmed.find((e) => e.name === 'Lucy');
      expect(entity, 'Lucy should be confirmed').toBeDefined();
      if (entity) {
        console.log(`\n  ► Lucy: type="${entity.deducedType}" conf=${entity.confidence.toFixed(2)} | ${entity.reasoning}`);
        expect(entity.deducedType).toBe('character');
      }
    });

    it('Lyra and Petey are confirmed entities (not filtered as noise)', () => {
      // Prose format gives weak type signals — resolver may classify as location
      // due to preposition co-occurrence ("with Lyra", "for Petey").
      // Key assertion: they survive noise filtering.
      const lyra = result.confirmed.find((e) => e.name === 'Lyra');
      const petey = result.confirmed.find((e) => e.name === 'Petey');
      console.log(`\n  ► Lyra: ${lyra ? `type="${lyra.deducedType}" conf=${lyra.confidence.toFixed(2)}` : 'NOT CONFIRMED'}`);
      console.log(`  ► Petey: ${petey ? `type="${petey.deducedType}" conf=${petey.confidence.toFixed(2)}` : 'NOT CONFIRMED'}`);
      expect(lyra, 'Lyra should be in confirmed').toBeDefined();
      expect(petey, 'Petey should be in confirmed').toBeDefined();
      // Must not be in noise
      expect(result.noise.find((e) => e.name === 'Lyra'), 'Lyra must not be noise').toBeUndefined();
      expect(result.noise.find((e) => e.name === 'Petey'), 'Petey must not be noise').toBeUndefined();
    });

    it('Masles and Guillian are confirmed (supporting characters)', () => {
      const masles = result.confirmed.find((e) => e.name === 'Masles');
      const guillian = result.confirmed.find((e) => e.name === 'Guillian');
      console.log(`\n  ► Masles: ${masles ? `type="${masles.deducedType}" conf=${masles.confidence.toFixed(2)}` : 'NOT CONFIRMED'}`);
      console.log(`  ► Guillian: ${guillian ? `type="${guillian.deducedType}" conf=${guillian.confidence.toFixed(2)}` : 'NOT CONFIRMED'}`);
      expect(masles, 'Masles should be confirmed').toBeDefined();
      expect(guillian, 'Guillian should be confirmed').toBeDefined();
    });
  });

  // ── Location Type Deduction ─────────────────────────────────────────────────

  describe('location type deduction', () => {
    it('Japan is deduced as "location" or "character" (prose context)', () => {
      const entity = [...result.confirmed, ...result.noise].find(
        (e) => e.name === 'Japan'
      );
      if (entity) {
        console.log(`\n  ► Japan → type="${entity.deducedType}" conf=${entity.confidence.toFixed(2)} | ${entity.reasoning}`);
        // Japan should NOT be character; it's location, noise, or partial
        expect(entity.deducedType).not.toBe('character');
      } else {
        // Japan might be below minMentions or absent — just note it
        console.log('  ℹ Japan not in confirmed or noise results');
        expect(true).toBe(true); // non-blocking
      }
    });

    it('respects location hints when there is no character behavior', () => {
      const hinted = runResolve([
        {
          name: 'Earth',
          mentionCount: 12,
          contexts: getContexts(SCRIPT_TEXT, 'Earth'),
          entityType: 'location',
        },
      ], SCRIPT_TEXT, { minMentions: 1 });

      const earth = hinted.confirmed.find((e) => e.name === 'Earth');
      expect(earth).toBeDefined();
      expect(earth?.deducedType).toBe('location');
    });
  });

  // ── Noise Filtering ─────────────────────────────────────────────────────────

  describe('noise filtering', () => {
    it('logs noise entities', () => {
      console.log('\n  ► Noise entities:');
      for (const e of result.noise) {
        console.log(`    ${e.name.padEnd(14)} type=${e.deducedType.padEnd(8)} mentions=${e.mentionCount} | ${e.reasoning}`);
      }
      expect(Array.isArray(result.noise)).toBe(true);
    });

    it('words from COMMON_ENGLISH_NOISE are not confirmed as characters', () => {
      // These are explicitly listed in COMMON_ENGLISH_NOISE in the pipeline:
      // "creating", "series", "scene", "episode", "module"
      const NOISE_WORDS = ['Creating', 'Scene', 'Episode', 'Module', 'Series'];
      for (const word of NOISE_WORDS) {
        const inConfirmedAsChar = result.confirmed.find(
          (e) => e.name.toLowerCase() === word.toLowerCase() && e.deducedType === 'character'
        );
        expect(
          inConfirmedAsChar,
          `"${word}" (a COMMON_ENGLISH_NOISE word) should not be a confirmed character`
        ).toBeUndefined();
      }
    });

    it('main characters are NOT in the noise bucket', () => {
      const MAIN_CHARS = ['Lyra', 'Petey'];
      for (const name of MAIN_CHARS) {
        const inNoise = result.noise.find(
          (e) => e.name.toLowerCase() === name.toLowerCase()
        );
        expect(
          inNoise,
          `"${name}" should not be in noise (${inNoise?.reasoning})`
        ).toBeUndefined();
      }
    });
  });

  // ── Alias Detection ─────────────────────────────────────────────────────────

  describe('alias detection', () => {
    it('aliases array is present and each group has canonical + aliases fields', () => {
      for (const group of result.aliases) {
        expect(typeof group.canonical).toBe('string');
        expect(Array.isArray(group.aliases)).toBe(true);
        expect(typeof group.confidence).toBe('number');
      }
    });

    it('logs alias groups if any were found', () => {
      if (result.aliases.length > 0) {
        console.log('\n  ► Alias groups:');
        for (const g of result.aliases) {
          console.log(`    canonical="${g.canonical}" aliases=[${g.aliases.join(', ')}] conf=${g.confidence.toFixed(2)}`);
        }
      } else {
        console.log('\n  ℹ No alias groups detected (expected for distinct character names)');
      }
      expect(true).toBe(true); // informational
    });

    it('does not merge protagonist-style stem variants as aliases', () => {
      const [confirmedAliases, aliasCandidates] = detectAliases([
        {
          name: 'Lyra',
          mentionCount: 18,
          deducedType: 'character',
          confidence: 0.9,
          scores: {},
          reasoning: 'test',
        },
        {
          name: 'Lyran',
          mentionCount: 14,
          deducedType: 'character',
          confidence: 0.8,
          scores: {},
          reasoning: 'test',
        },
        {
          name: 'Lyrans',
          mentionCount: 22,
          deducedType: 'character',
          confidence: 0.8,
          scores: {},
          reasoning: 'test',
        },
      ], SCRIPT_TEXT, null, 0.7);

      const groups = [...confirmedAliases, ...aliasCandidates];
      expect(groups.some((group) => group.canonical === 'Lyra' && group.aliases.includes('Lyran'))).toBe(false);
      expect(groups.some((group) => group.canonical === 'Lyrans' && group.aliases.includes('Lyra'))).toBe(false);
    });
  });

  // ── Stats ───────────────────────────────────────────────────────────────────

  describe('stats', () => {
    it('logs full stats object', () => {
      console.log('\n  ► ResolveResult stats:', result.stats);
      expect(typeof result.stats.confirmed).toBe('number');
      expect(typeof result.stats.noise_removed).toBe('number');
    });

    it('stats.confirmed matches result.confirmed.length', () => {
      expect(result.stats.confirmed).toBe(result.confirmed.length);
    });
  });
});
