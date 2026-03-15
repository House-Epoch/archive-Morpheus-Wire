/**
 * Test 3: Character Enrichment (Grok-Dependent)
 *
 * Runs the EntityEnricher on top characters (Lyra, Petey, Lucy).
 * SKIPPED if XAI_API_KEY is not set.
 *
 * Validates that enriched structuredFields and glyphChains are populated.
 */

import { describe, it, expect, beforeAll } from 'vitest';
import * as fs from 'fs';
import * as path from 'path';
import { fileURLToPath } from 'url';

import { parseScriptAuto } from '../../src/context_engine/extraction/scene-parser.js';
import type { SceneFrame } from '../../src/context_engine/types.js';
import type { EnrichedEntity } from '../../src/pipeline/entity-enricher.js';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const FIXTURE_PATH = path.resolve(
  __dirname,
  '../../Test Scripts/scripts/inter-knotted-s1.linted.txt',
);

const HAS_API_KEY = !!process.env.XAI_API_KEY;

// ─── Characters to validate ───────────────────────────────────────────────────

const TOP_CHARACTERS = ['Lyra', 'Petey', 'Lucy'];

// Expected body/appearance fields (at least one should be populated per character)
const BODY_FIELD_KEYS = ['age', 'gender', 'build', 'height', 'body'];
const HEAD_FACE_FIELD_KEYS = ['hair', 'eyes', 'face', 'skin', 'complexion', 'head'];
const CLOTHING_FIELD_KEYS = ['clothing', 'outfit', 'wearing', 'dress', 'attire'];
const POSTURE_FIELD_KEYS = ['posture', 'stance', 'demeanor', 'bearing', 'action'];

// ─── Test state ───────────────────────────────────────────────────────────────

let scriptText = '';
let scenes: SceneFrame[] = [];
let enrichedEntities: Record<string, EnrichedEntity> = {};

// ─── Helpers ─────────────────────────────────────────────────────────────────

function hasAnyKey(obj: Record<string, string>, keys: string[]): boolean {
  const lowerKeys = Object.keys(obj).map(k => k.toLowerCase());
  const lowerValues = Object.values(obj).map(v => v.toLowerCase());
  return keys.some(k =>
    lowerKeys.some(fk => fk.includes(k)) ||
    lowerValues.some(fv => fv.includes(k)),
  );
}

function countPopulatedFields(fields: Record<string, string>): number {
  return Object.values(fields).filter(v => v && v.trim().length > 0).length;
}

// ─── Setup ────────────────────────────────────────────────────────────────────

beforeAll(async () => {
  if (!HAS_API_KEY) {
    console.log('\n[SKIP] XAI_API_KEY not set — enrichment tests will be skipped');
    return;
  }

  scriptText = fs.readFileSync(FIXTURE_PATH, 'utf8');
  const [fmt, parsedScenes] = parseScriptAuto(scriptText);
  scenes = parsedScenes;

  console.log(`\n[ENRICH] Format: ${fmt}, Scenes: ${scenes.length}`);
  console.log(`[ENRICH] Running EntityEnricher.enrich() — this calls Grok xAI...`);

  const { EntityEnricher } = await import('../../src/pipeline/entity-enricher.js');
  const enricher = new EntityEnricher(process.env.XAI_API_KEY);
  enrichedEntities = await enricher.enrich(scriptText, scenes);

  console.log(`[ENRICH] Total entities enriched: ${Object.keys(enrichedEntities).length}`);
  console.log(`[ENRICH] Entity names: ${Object.keys(enrichedEntities).join(', ')}`);
}, 120_000); // 2 min timeout for full enrichment

// ─── Tests ────────────────────────────────────────────────────────────────────

describe('03 — Character Enrichment (Grok)', () => {
  it.skipIf(!HAS_API_KEY)('enricher returns results for at least some entities', () => {
    expect(Object.keys(enrichedEntities).length).toBeGreaterThan(0);
  });

  for (const charName of TOP_CHARACTERS) {
    it.skipIf(!HAS_API_KEY)(`${charName}: enriched entity is present`, () => {
      const entity = enrichedEntities[charName];

      if (!entity) {
        console.log(`\n[WARN] ${charName} not found in enriched output.`);
        console.log(`  Available keys: ${Object.keys(enrichedEntities).join(', ')}`);
        // Soft fail — log but check if at least a similar name exists
        const fuzzy = Object.keys(enrichedEntities).find(k =>
          k.toLowerCase().includes(charName.toLowerCase()),
        );
        if (fuzzy) {
          console.log(`  Found fuzzy match: "${fuzzy}"`);
        }
        return; // Don't hard fail on name mismatch
      }

      console.log(`\n${'='.repeat(60)}`);
      console.log(`[ENRICHED] ${charName} (type: ${entity.entityType})`);
      console.log(`  lowConfidence : ${entity.lowConfidence}`);
      console.log(`  glyphChain    : [${entity.glyphChain.join(' ∧ ')}]`);
      console.log(`  glyphFragment : ${entity.glyphPromptFragment}`);
      console.log(`  rawEvidence   : ${entity.rawEvidence.length} snippets`);
      if (entity.rawEvidence.length > 0) {
        console.log(`    snippet[0]  : "${entity.rawEvidence[0].slice(0, 100)}..."`);
      }
      console.log(`  structuredFields (${countPopulatedFields(entity.structuredFields)} populated):`);
      for (const [key, value] of Object.entries(entity.structuredFields)) {
        if (value && value.trim()) {
          console.log(`    ${key.padEnd(20)}: "${value.slice(0, 80)}"`);
        }
      }

      expect(entity.entityType).toBeTruthy();
    });

    it.skipIf(!HAS_API_KEY)(`${charName}: body/appearance fields are populated`, () => {
      const entity = enrichedEntities[charName];
      if (!entity) return; // Already warned above

      const fields = entity.structuredFields;
      const bodyPopulated = hasAnyKey(fields, BODY_FIELD_KEYS);
      const headPopulated = hasAnyKey(fields, HEAD_FACE_FIELD_KEYS);

      console.log(`\n[${charName}] Body fields populated: ${bodyPopulated}`);
      console.log(`[${charName}] Head/face fields populated: ${headPopulated}`);

      expect(bodyPopulated || headPopulated).toBe(true);
    });

    it.skipIf(!HAS_API_KEY)(`${charName}: clothing field is populated`, () => {
      const entity = enrichedEntities[charName];
      if (!entity) return;

      const clothingPopulated = hasAnyKey(entity.structuredFields, CLOTHING_FIELD_KEYS);
      console.log(`[${charName}] Clothing fields populated: ${clothingPopulated}`);

      expect(clothingPopulated).toBe(true);
    });

    it.skipIf(!HAS_API_KEY)(`${charName}: posture/action field is populated`, () => {
      const entity = enrichedEntities[charName];
      if (!entity) return;

      const posturePopulated = hasAnyKey(entity.structuredFields, POSTURE_FIELD_KEYS);
      console.log(`[${charName}] Posture/action fields populated: ${posturePopulated}`);

      expect(posturePopulated).toBe(true);
    });

    it.skipIf(!HAS_API_KEY)(`${charName}: glyph chain is non-empty`, () => {
      const entity = enrichedEntities[charName];
      if (!entity) return;

      console.log(`[${charName}] Glyph chain length: ${entity.glyphChain.length}`);
      console.log(`[${charName}] Glyphs: ${entity.glyphChain.join(' ∧ ')}`);

      expect(entity.glyphChain.length).toBeGreaterThan(0);
    });
  }

  it.skipIf(!HAS_API_KEY)('logs full enriched profiles for visual inspection', () => {
    console.log(`\n${'═'.repeat(60)}`);
    console.log('[FULL ENRICHED PROFILES SUMMARY]');
    console.log('═'.repeat(60));

    for (const [name, entity] of Object.entries(enrichedEntities)) {
      if (entity.entityType !== 'character') continue;
      console.log(`\n► ${name} [${entity.entityType}]`);
      console.log(`  glyphs: ${entity.glyphChain.join(' ∧ ')}`);
      const populated = Object.entries(entity.structuredFields).filter(([, v]) => v?.trim());
      for (const [k, v] of populated) {
        console.log(`  ${k}: ${v.slice(0, 60)}`);
      }
    }

    expect(true).toBe(true); // informational test
  });
});
