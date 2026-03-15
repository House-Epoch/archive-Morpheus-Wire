/**
 * Test 1: Character Field Extraction
 *
 * Validates that the parse + extract + resolve pipeline produces
 * extractable character data for inter-knotted-s1.linted.txt.
 *
 * Console output is as important as assertions — we want to SEE what's extracted.
 */

import { describe, it, expect, beforeAll } from 'vitest';
import * as fs from 'fs';
import * as path from 'path';
import { fileURLToPath } from 'url';

import { parseScriptAuto } from '../../src/context_engine/extraction/scene-parser.js';
import {
  extractCharacterFields,
  getCharacterContext,
} from '../../src/context_engine/extraction/entity-extractor.js';
import { runResolve } from '../../src/context_engine/extraction/resolve-pipeline.js';
import type { EntityCandidate } from '../../src/context_engine/types.js';
import type { SceneFrame } from '../../src/context_engine/types.js';

// ─── Fixture path ─────────────────────────────────────────────────────────────

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const FIXTURE_PATH = path.resolve(
  __dirname,
  '../../Test Scripts/scripts/inter-knotted-s1.linted.txt',
);

// ─── Known characters from the script ────────────────────────────────────────

const EXPECTED_CHARACTERS = [
  'Lyra',
  'Petey',
  'Lucy',
  'Suzu',
  'Hitoshi',
  'Guillian',
  'Masles',
  'Lyron',
];

// Watanabe appears as "Dr. Watanabe" and "Watanabe" in the text
const WATANABE_VARIANTS = ['Watanabe', 'Wanatabe', 'Dr. Watanabe'];

// ─── Helpers ─────────────────────────────────────────────────────────────────

/**
 * Count raw text mentions of a name (case-insensitive).
 */
function countMentions(text: string, name: string): number {
  const lower = text.toLowerCase();
  const lowerName = name.toLowerCase();
  let count = 0;
  let pos = 0;
  while ((pos = lower.indexOf(lowerName, pos)) !== -1) {
    count++;
    pos += lowerName.length;
  }
  return count;
}

/**
 * Build EntityCandidate list from parsed scenes + raw text.
 * Aggregates scene appearances and counts text mentions.
 */
function buildCandidates(scenes: SceneFrame[], text: string): EntityCandidate[] {
  // Count how many scenes each name appears in
  const sceneCounts = new Map<string, number>();
  for (const scene of scenes) {
    for (const name of scene.characters_present) {
      sceneCounts.set(name, (sceneCounts.get(name) || 0) + 1);
    }
  }

  return Array.from(sceneCounts.entries()).map(([name, sceneCount]) => {
    const textCount = countMentions(text, name);
    return {
      name,
      mentionCount: Math.max(sceneCount, textCount),
      contexts: [],
      entityType: 'unknown',
    };
  });
}

// ─── Test state ───────────────────────────────────────────────────────────────

let scriptText = '';
let scenes: SceneFrame[] = [];
let resolveResult: ReturnType<typeof runResolve>;
let confirmedChars: Array<{ name: string; type: string; mentions: number }>;

// ─── Setup ────────────────────────────────────────────────────────────────────

beforeAll(() => {
  scriptText = fs.readFileSync(FIXTURE_PATH, 'utf8');

  const [format, parsedScenes] = parseScriptAuto(scriptText);
  scenes = parsedScenes;

  console.log(`\n${'='.repeat(60)}`);
  console.log(`[PARSE] Format detected: ${format}`);
  console.log(`[PARSE] Scenes/sections: ${scenes.length}`);

  const candidates = buildCandidates(scenes, scriptText);
  console.log(`[CANDIDATES] Total: ${candidates.length}`);

  resolveResult = runResolve(candidates, scriptText, { minMentions: 2 });

  console.log(`[RESOLVE] Confirmed: ${resolveResult.confirmed.length}`);
  console.log(`[RESOLVE] Noise: ${resolveResult.noise.length}`);
  console.log(`[RESOLVE] Stats:`, resolveResult.stats);

  confirmedChars = resolveResult.confirmed
    .filter(e => e.deducedType === 'character')
    .map(e => ({ name: e.name, type: e.deducedType, mentions: e.mentionCount }));

  console.log(`\n[CHARACTERS] Confirmed character entities (${confirmedChars.length}):`);
  for (const c of confirmedChars.slice(0, 20)) {
    console.log(`  ${c.name.padEnd(18)} mentions=${c.mentions}`);
  }
});

// ─── Tests ────────────────────────────────────────────────────────────────────

describe('01 — Character Field Extraction', () => {
  it('parses the script and produces scenes', () => {
    expect(scenes.length).toBeGreaterThan(0);
    expect(scriptText.length).toBeGreaterThan(1000);
  });

  it('resolve pipeline produces confirmed entities', () => {
    expect(resolveResult.confirmed.length).toBeGreaterThan(0);
  });

  it('at least 7 character-typed entities are confirmed (not noise)', () => {
    const charCount = resolveResult.confirmed.filter(
      e => e.deducedType === 'character',
    ).length;
    console.log(`\n[ASSERT] Character-typed entities: ${charCount}`);
    expect(charCount).toBeGreaterThanOrEqual(7);
  });

  it('extracts and logs field report for every confirmed character', () => {
    const allConfirmedNames = resolveResult.confirmed
      .filter(e => e.deducedType !== 'noise')
      .map(e => e.name);

    console.log(`\n${'─'.repeat(60)}`);
    console.log('[FIELD REPORT] Extraction results per character:');
    console.log('─'.repeat(60));

    for (const name of allConfirmedNames.slice(0, 20)) {
      const fields = extractCharacterFields(name, scriptText);
      const sceneCount = scenes.filter(s =>
        s.characters_present.some(c => c.toLowerCase() === name.toLowerCase()),
      ).length;

      console.log(`\n  ► ${name}`);
      console.log(`    mentions   : ${countMentions(scriptText, name)}`);
      console.log(`    scenes     : ${sceneCount}`);
      console.log(`    hair       : length=${fields.hairLength ?? '—'}, style=${fields.hairStyle ?? '—'}, color=${fields.hairColor ?? '—'}`);
      console.log(`    build      : build=${fields.build ?? '—'}, skin=${fields.skin ?? '—'}`);
      console.log(`    clothing   : [${fields.clothing.join(', ') || '—'}]`);
      console.log(`    clothStyle : ${fields.clothingStyle ?? '—'}`);
      console.log(`    props      : [${fields.props.join(', ') || '—'}]`);
      console.log(`    age        : ${fields.ageDescriptor ?? '—'}`);
      console.log(`    era        : ${fields.era ?? '—'}`);
      console.log(`    material   : [${fields.materialContext.join(', ') || '—'}]`);
      console.log(`    vocal      : ${fields.vocalStyle ?? '—'}`);
      console.log(`    spatial    : ${fields.spatialContext ?? '—'}`);
      console.log(`    dynamics   : ${fields.dynamics ?? '—'}`);
      console.log(`    narrative  : ${fields.narrativeDevice ?? '—'}`);
    }

    // Just checking the loop ran
    expect(allConfirmedNames.length).toBeGreaterThan(0);
  });

  it('Lyra is found in confirmed entities', () => {
    const allNames = resolveResult.confirmed.map(e => e.name.toLowerCase());
    const found = allNames.some(n => n.includes('lyra'));
    console.log(`\n[CHECK] Lyra found: ${found}`);
    expect(found).toBe(true);
  });

  it('Petey is found in confirmed entities', () => {
    const allNames = resolveResult.confirmed.map(e => e.name.toLowerCase());
    const found = allNames.some(n => n.includes('petey'));
    console.log(`[CHECK] Petey found: ${found}`);
    expect(found).toBe(true);
  });

  it('Lyra has clothing fields extracted (she gets multiple outfits described)', () => {
    const fields = extractCharacterFields('Lyra', scriptText);

    console.log(`\n[LYRA CLOTHING]`);
    console.log(`  clothing items : [${fields.clothing.join(', ') || 'NONE'}]`);
    console.log(`  clothing style : ${fields.clothingStyle ?? '—'}`);
    console.log(`  material ctx   : [${fields.materialContext.join(', ') || 'NONE'}]`);
    console.log(`  raw ctx snippet: ${fields.rawDescription.slice(0, 200)}...`);

    // Lyra wears shorts, crop t-shirt, swimwear, ski suit, kimono across the script
    expect(
      fields.clothing.length > 0 || fields.clothingStyle !== null || fields.materialContext.length > 0,
    ).toBe(true);
  });

  it('Petey has clothing/material fields (he is a tailor, works with silk/linen/wool)', () => {
    const fields = extractCharacterFields('Petey', scriptText);

    console.log(`\n[PETEY CLOTHING/MATERIAL]`);
    console.log(`  clothing items : [${fields.clothing.join(', ') || 'NONE'}]`);
    console.log(`  clothing style : ${fields.clothingStyle ?? '—'}`);
    console.log(`  material ctx   : [${fields.materialContext.join(', ') || 'NONE'}]`);
    console.log(`  raw ctx snippet: ${fields.rawDescription.slice(0, 200)}...`);

    // Petey is surrounded by silk, linen, wool, broadcloth etc.
    expect(
      fields.clothing.length > 0 || fields.materialContext.length > 0,
    ).toBe(true);
  });

  it('logs mention counts for all expected characters', () => {
    console.log(`\n[MENTION COUNTS] Expected characters in raw text:`);
    for (const name of EXPECTED_CHARACTERS) {
      const count = countMentions(scriptText, name);
      const inConfirmed = resolveResult.confirmed.some(
        e => e.name.toLowerCase() === name.toLowerCase(),
      );
      console.log(`  ${name.padEnd(12)} mentions=${String(count).padStart(3)}  in_confirmed=${inConfirmed}`);
    }

    // Watanabe variants
    for (const variant of WATANABE_VARIANTS) {
      const count = countMentions(scriptText, variant);
      if (count > 0) {
        console.log(`  ${variant.padEnd(20)} mentions=${count}`);
      }
    }

    // Lyra and Petey must have significant mentions
    expect(countMentions(scriptText, 'Lyra')).toBeGreaterThan(10);
    expect(countMentions(scriptText, 'Petey')).toBeGreaterThan(10);
  });

  it('checks character presence per scene', () => {
    console.log(`\n[SCENE PRESENCE] Characters per scene:`);
    for (const name of EXPECTED_CHARACTERS) {
      const sceneCount = scenes.filter(s =>
        s.characters_present.some(c => c.toLowerCase() === name.toLowerCase()),
      ).length;
      console.log(`  ${name.padEnd(12)} appears in ${sceneCount}/${scenes.length} scenes`);
    }
    // This is informational — no hard assertion needed beyond it running
    expect(scenes.length).toBeGreaterThan(0);
  });
});
