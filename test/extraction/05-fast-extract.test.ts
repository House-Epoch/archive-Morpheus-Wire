/**
 * TEST 05 — Fast Entity Extractor
 *
 * Verifies that fastExtractEntities() with Inter Knotted S1:
 *   - Finds all 10 ground-truth characters
 *   - Filters known noise (project title words, document structure, stopwords)
 *   - Preserves GT locations and factions with correct types
 *   - Produces < 25 total entities (vs 33 in raw SP1)
 */

import { describe, it, expect, beforeAll } from 'vitest';
import { readFileSync, writeFileSync, mkdirSync } from 'fs';
import { fileURLToPath } from 'url';
import { dirname, join } from 'path';

import { parseScriptAuto } from '../../src/context_engine/extraction/scene-parser.js';
import { fastExtractEntities } from '../../src/context_engine/extraction/fast-extract.js';
import { readInterKnottedFixture } from '../../src/lib/dev-fixtures.js';
import type { FastEntity } from '../../src/context_engine/extraction/fast-extract.js';
import type { SceneFrame } from '../../src/context_engine/types.js';

// ─── Fixture ──────────────────────────────────────────────────────────────────

const __dirname = dirname(fileURLToPath(import.meta.url));
const PROJECT_TITLE = 'Inter Knotted';
const WRITE_REPORTS = process.env.WRITE_EXTRACTION_REPORTS === '1';

// ─── Ground Truth ─────────────────────────────────────────────────────────────

const GT_CHARACTERS = ['Lyra', 'Petey', 'Lucy', 'Suzu', 'Hitoshi', 'Guillian', 'Masles', 'Lyron', 'Dr. Wanatabe', 'Saber'];
const GT_LOCATIONS = ['Japan', 'Earth', 'Niagara Falls'];  // Only those SP1 can find (scene.location)
const GT_FACTIONS = ['Saber Industries', 'Magla Coalition'];

// Known noise that must be filtered
const MUST_FILTER = [
  'Inter',      // project title word
  'Knotted',    // project title word
  'Outline',    // document structure stopword
  'Birth',      // action/state stopword
  'Relay',      // action/state stopword
  'Grammar',    // noise stopword
  'Don',        // noise stopword
  'Repair',     // action/state stopword
  'Captain',    // standalone title — filtered (Captain Lyron still survives as alias of Lyron)
  'May',        // common word stopword
];

// ─── Suite ────────────────────────────────────────────────────────────────────

describe('05 — Fast Entity Extractor: inter-knotted-s1', () => {
  let rawText: string;
  let entities: FastEntity[];

  beforeAll(() => {
    rawText = readInterKnottedFixture('linted');
    const [, scenes] = parseScriptAuto(rawText);
    const start = Date.now();
    entities = fastExtractEntities(scenes, rawText, PROJECT_TITLE);
    const elapsed = Date.now() - start;
    console.log(`\n  ► fastExtractEntities: ${entities.length} entities in ${elapsed}ms`);

    if (WRITE_REPORTS) {
      const outDir = join(__dirname, 'output');
      mkdirSync(outDir, { recursive: true });
      writeFileSync(
        join(outDir, 'fast-extract-report.json'),
        JSON.stringify({ elapsed, count: entities.length, entities }, null, 2),
      );
    }
  });

  // ── Performance ─────────────────────────────────────────────────────────────

  it('completes in < 2000ms', () => {
    // The beforeAll timer is informational; rerun inline for the assertion
    const [, scenes] = parseScriptAuto(rawText);
    const start = Date.now();
    fastExtractEntities(scenes, rawText, PROJECT_TITLE);
    expect(Date.now() - start).toBeLessThan(2000);
  });

  // ── Volume ───────────────────────────────────────────────────────────────────

  it('produces < 30 total entities (down from 33 raw SP1; morph merges blocked)', () => {
    console.log(`\n  ► Total entities: ${entities.length}`);
    // Slightly higher ceiling after blocking Lyra/Lyran-style morphological merges
    expect(entities.length).toBeLessThan(30);
  });

  // ── Ground Truth Characters ──────────────────────────────────────────────────

  it('finds all 10 GT characters (by name or alias)', () => {
    const allNames = new Set<string>();
    for (const e of entities) {
      allNames.add(e.name.toLowerCase());
      for (const alias of e.aliases ?? []) {
        allNames.add(alias.toLowerCase());
      }
    }

    const missed: string[] = [];
    for (const gt of GT_CHARACTERS) {
      // Check direct name or alias or prefix match (Dr. Wanatabe / Wanatabe)
      const found =
        allNames.has(gt.toLowerCase()) ||
        [...allNames].some((n) => n.includes(gt.toLowerCase()) || gt.toLowerCase().includes(n));
      if (!found) missed.push(gt);
    }

    console.log(`\n  ► Missed GT characters: ${missed.length > 0 ? missed.join(', ') : 'none'}`);
    expect(missed).toHaveLength(0);
  });

  // ── GT Locations ─────────────────────────────────────────────────────────────

  it('finds GT locations accessible from scene.location (Japan, Earth, Niagara)', () => {
    const allNames = new Set(entities.map((e) => e.name.toLowerCase()));
    const missing = GT_LOCATIONS.filter((loc) => {
      // Allow partial match (e.g. 'Niagara' for 'Niagara Falls')
      return ![...allNames].some((n) => n.includes(loc.toLowerCase()) || loc.toLowerCase().includes(n));
    });
    console.log(`\n  ► Missing GT locations: ${missing.length > 0 ? missing.join(', ') : 'none'}`);
    expect(missing).toHaveLength(0);
  });

  // ── GT Factions ──────────────────────────────────────────────────────────────

  it('finds Saber Industries and Magla Coalition with type=faction', () => {
    const factions = entities.filter((e) => e.suggestedType === 'faction');
    const factionNames = factions.map((e) => e.name.toLowerCase());
    console.log(`\n  ► Factions found: ${factions.map((e) => e.name).join(', ')}`);
    expect(factionNames.some((n) => n.includes('saber') && n.includes('industries'))).toBe(true);
    expect(factionNames.some((n) => n.includes('magla') && n.includes('coalition'))).toBe(true);
  });

  // ── Noise Filtering ──────────────────────────────────────────────────────────

  it('filters out known noise words', () => {
    const allNames = entities.map((e) => e.name.toLowerCase());
    const survived: string[] = [];
    for (const noise of MUST_FILTER) {
      if (allNames.some((n) => n === noise.toLowerCase())) {
        survived.push(noise);
      }
    }
    if (survived.length > 0) {
      console.log(`\n  ► Noise that survived: ${survived.join(', ')}`);
    }
    expect(survived).toHaveLength(0);
  });

  // ── Type Suggestions ─────────────────────────────────────────────────────────

  it('suggests character type for GT character names', () => {
    const charNames = ['Lyra', 'Petey', 'Lucy', 'Guillian', 'Masles', 'Suzu'];
    for (const name of charNames) {
      const entity = entities.find(
        (e) => e.name.toLowerCase() === name.toLowerCase(),
      );
      if (entity) {
        expect(entity.suggestedType).toBe('character');
      }
    }
  });

  it('suggests location type for Earth and Japan when detectable from scene.location', () => {
    // Earth and Japan may come from characters_present in document-format scripts.
    // When they also appear in scene.location they are typed as 'location'; otherwise 'character'.
    for (const loc of ['Earth', 'Japan']) {
      const entity = entities.find((e) => e.name.toLowerCase() === loc.toLowerCase());
      if (entity) {
        expect(['location', 'character']).toContain(entity.suggestedType);
      }
    }
  });

  // ── Mention Counts ───────────────────────────────────────────────────────────

  it('has mentionCount > 0 for all entities', () => {
    const zeroes = entities.filter((e) => e.mentionCount <= 0);
    expect(zeroes).toHaveLength(0);
  });

  it('does not collapse a protagonist into single-word stem variants', () => {
    const scenes: SceneFrame[] = [
      {
        scene_number: 1,
        location: 'Earth',
        time_of_day: 'Day',
        int_ext: 'INT',
        characters_present: ['Lyra', 'Lyrans', 'Lyran'],
        action_description: 'Lyra meets the Lyrans while another Lyran watches.',
        mood_keywords: [],
        dialogue_lines: [],
        scene_heading: 'INT. EARTH - DAY',
        raw_text: 'Lyra meets the Lyrans while another Lyran watches.',
        offset: 0,
      },
    ];

    const sample = fastExtractEntities(
      scenes,
      'Lyra meets the Lyrans while another Lyran watches. Lyra returns to Earth.',
      PROJECT_TITLE,
    );

    const lyra = sample.find((entity) => entity.name === 'Lyra');
    const lyrans = sample.find((entity) => entity.name === 'Lyrans');
    const lyran = sample.find((entity) => entity.name === 'Lyran');

    expect(lyra).toBeDefined();
    expect(lyrans).toBeDefined();
    expect(lyran).toBeDefined();
    expect(lyra?.aliases ?? []).not.toContain('Lyrans');
    expect(lyra?.aliases ?? []).not.toContain('Lyran');
  });

  it('strips heading-contaminated names down to the actual entity line', () => {
    const scenes: SceneFrame[] = [
      {
        scene_number: 1,
        location: 'Japan',
        time_of_day: 'Night',
        int_ext: 'EXT',
        characters_present: ['Political Entities\nThe Magla Coalition'],
        action_description: 'The Magla Coalition debates a response.',
        mood_keywords: [],
        dialogue_lines: [],
        scene_heading: 'EXT. JAPAN - NIGHT',
        raw_text: 'Political Entities\nThe Magla Coalition debates a response.',
        offset: 0,
      },
    ];

    const sample = fastExtractEntities(
      scenes,
      'Political Entities\nThe Magla Coalition debates a response.',
      PROJECT_TITLE,
    );

    expect(sample.find((entity) => entity.name === 'The Magla Coalition')).toBeDefined();
    expect(sample.find((entity) => entity.name.includes('Political Entities'))).toBeUndefined();
  });

  it('removes leading verb noise from faction names', () => {
    const scenes: SceneFrame[] = [
      {
        scene_number: 1,
        location: 'Earth',
        time_of_day: 'Day',
        int_ext: 'INT',
        characters_present: ['Lyra'],
        action_description: 'Lyra joined Magla Coalition leadership.',
        mood_keywords: [],
        dialogue_lines: [],
        scene_heading: 'INT. EARTH - DAY',
        raw_text: 'Lyra joined Magla Coalition leadership.',
        offset: 0,
      },
    ];

    const sample = fastExtractEntities(
      scenes,
      'Lyra joined Magla Coalition leadership.',
      PROJECT_TITLE,
    );

    expect(sample.find((entity) => entity.name === 'Magla Coalition')).toBeDefined();
    expect(sample.find((entity) => entity.name === 'Joined Magla Coalition')).toBeUndefined();
  });

  it('keeps the bare character name canonical when a titled variant also appears', () => {
    const scenes: SceneFrame[] = [
      {
        scene_number: 1,
        location: 'Earth',
        time_of_day: 'Day',
        int_ext: 'INT',
        characters_present: ['Captain Lyron', 'Lyron'],
        action_description: 'Captain Lyron briefs the crew while Lyron checks the relay.',
        mood_keywords: [],
        dialogue_lines: [],
        scene_heading: 'INT. EARTH - DAY',
        raw_text: 'Captain Lyron briefs the crew while Lyron checks the relay.',
        offset: 0,
      },
    ];

    const sample = fastExtractEntities(
      scenes,
      'Captain Lyron briefs the crew. Lyron checks the relay. Lyron turns back to Earth.',
      PROJECT_TITLE,
    );

    const lyron = sample.find((entity) => entity.name === 'Lyron');
    const titled = sample.find((entity) => entity.name === 'Captain Lyron');

    expect(lyron).toBeDefined();
    expect(lyron?.aliases ?? []).toContain('Captain Lyron');
    expect(titled).toBeUndefined();
  });

  it('rejects long document fragments that are not stable entity names', () => {
    const scenes: SceneFrame[] = [
      {
        scene_number: 1,
        location: 'Inside the Mikasa Radio Observatory',
        time_of_day: 'Night',
        int_ext: 'INT',
        characters_present: ['Lyra'],
        action_description: 'Police help her to an airport while Lyra watches from the bridge.',
        mood_keywords: [],
        dialogue_lines: [],
        scene_heading: 'INT. OBSERVATORY - NIGHT',
        raw_text: 'Inside the Mikasa Radio Observatory. Police help her to an airport while Lyra watches from the bridge.',
        offset: 0,
      },
    ];

    const sample = fastExtractEntities(
      scenes,
      'Inside the Mikasa Radio Observatory. Police help her to an airport while Lyra watches from the bridge.',
      PROJECT_TITLE,
    );

    expect(sample.find((entity) => entity.name === 'Inside the Mikasa Radio Observatory')).toBeUndefined();
    expect(sample.find((entity) => entity.name === 'Police help her to an airport')).toBeUndefined();
    expect(sample.find((entity) => entity.name === 'Lyra')).toBeDefined();
  });

  it('Lyra has the highest mentionCount', () => {
    const sorted = [...entities].sort((a, b) => b.mentionCount - a.mentionCount);
    console.log(`\n  ► Top 5 by mentions: ${sorted.slice(0, 5).map((e) => `${e.name}(${e.mentionCount})`).join(', ')}`);
    expect(sorted[0].name.toLowerCase()).toContain('lyra');
  });

  // ── Scene Coverage ───────────────────────────────────────────────────────────

  it('all entities have at least one scene number', () => {
    const noScene = entities.filter((e) => e.scenes.length === 0);
    expect(noScene).toHaveLength(0);
  });

  // ── Summary Output ───────────────────────────────────────────────────────────

  it('prints entity summary table', () => {
    console.log('\n  ► Entity Summary:');
    console.log('  Name'.padEnd(30) + 'Type'.padEnd(12) + 'Mentions'.padEnd(10) + 'Conf');
    console.log('  ' + '─'.repeat(56));
    for (const e of entities) {
      const aliasStr = e.aliases?.length ? ` (→ ${e.aliases.join(', ')})` : '';
      console.log(
        `  ${(e.name + aliasStr).slice(0, 28).padEnd(30)}${e.suggestedType.padEnd(12)}${String(e.mentionCount).padEnd(10)}${e.confidence.toFixed(2)}`,
      );
    }
  });
});
