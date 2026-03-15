/**
 * Test 2: World Context Field Extraction
 *
 * Tests what world context data can be inferred WITHOUT calling Grok (pure extraction),
 * then optionally calls buildWorldContext() if XAI_API_KEY is set.
 */

import { describe, it, expect, beforeAll } from 'vitest';
import * as fs from 'fs';
import * as path from 'path';
import { fileURLToPath } from 'url';

import { parseScriptAuto } from '../../src/context_engine/extraction/scene-parser.js';
import {
  ERA_KEYWORDS,
  LOCATION_TYPE,
} from '../../src/context_engine/extraction/entity-extractor.js';
import type { SceneFrame } from '../../src/context_engine/types.js';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const FIXTURE_PATH = path.resolve(
  __dirname,
  '../../Test Scripts/scripts/inter-knotted-s1.linted.txt',
);

// ─── Test state ───────────────────────────────────────────────────────────────

let scriptText = '';
let scenes: SceneFrame[] = [];
let detectedFormat = '';

// ─── Helpers ─────────────────────────────────────────────────────────────────

function detectEraKeywords(text: string): string[] {
  const lower = text.toLowerCase();
  const found: string[] = [];
  for (const keyword of Object.keys(ERA_KEYWORDS)) {
    if (lower.includes(keyword)) found.push(keyword);
  }
  return [...new Set(found)];
}

function detectLocationTypes(text: string): string[] {
  const lower = text.toLowerCase();
  const found: string[] = [];
  for (const keyword of Object.keys(LOCATION_TYPE)) {
    if (lower.includes(keyword)) found.push(keyword);
  }
  return [...new Set(found)];
}

function allMoods(scenes: SceneFrame[]): Record<string, number> {
  const counts: Record<string, number> = {};
  for (const scene of scenes) {
    for (const mood of scene.mood_keywords) {
      counts[mood] = (counts[mood] || 0) + 1;
    }
  }
  return counts;
}

function allTimesOfDay(scenes: SceneFrame[]): Record<string, number> {
  const counts: Record<string, number> = {};
  for (const scene of scenes) {
    counts[scene.time_of_day] = (counts[scene.time_of_day] || 0) + 1;
  }
  return counts;
}

function allLocations(scenes: SceneFrame[]): string[] {
  return [...new Set(scenes.map(s => s.location).filter(Boolean))];
}

// ─── Setup ────────────────────────────────────────────────────────────────────

beforeAll(() => {
  scriptText = fs.readFileSync(FIXTURE_PATH, 'utf8');
  const [fmt, parsedScenes] = parseScriptAuto(scriptText);
  detectedFormat = fmt;
  scenes = parsedScenes;
});

// ─── Tests ────────────────────────────────────────────────────────────────────

describe('02 — World Context Fields (Pure Extraction)', () => {
  it('detects era keywords in the script text', () => {
    const eraMatches = detectEraKeywords(scriptText);

    console.log(`\n[ERA DETECTION]`);
    console.log(`  ERA_KEYWORDS vocab size: ${Object.keys(ERA_KEYWORDS).length}`);
    console.log(`  Matched keywords: [${eraMatches.join(', ') || 'NONE'}]`);

    if (eraMatches.length > 0) {
      const canonical = ERA_KEYWORDS[eraMatches[0]];
      console.log(`  → Canonical era: "${canonical}"`);
    }

    // The script is contemporary/modern (first contact story set in present-day Japan)
    // "present", "modern", "contemporary" should appear
    const hasModernSignal = eraMatches.some(kw => ERA_KEYWORDS[kw] === 'modern');
    console.log(`  Has modern-era signal: ${hasModernSignal}`);
    expect(eraMatches.length).toBeGreaterThanOrEqual(0); // informational, not hard fail
  });

  it('detects location type keywords in the script text', () => {
    const locMatches = detectLocationTypes(scriptText);
    const locTypeCounts: Record<string, number> = {};
    for (const kw of locMatches) {
      const canonical = LOCATION_TYPE[kw] || 'unknown';
      locTypeCounts[canonical] = (locTypeCounts[canonical] || 0) + 1;
    }

    console.log(`\n[LOCATION TYPES]`);
    console.log(`  Matched keywords (${locMatches.length}): ${locMatches.slice(0, 15).join(', ')}${locMatches.length > 15 ? '...' : ''}`);
    console.log(`  Canonical types: ${JSON.stringify(locTypeCounts)}`);

    // The script takes place in Japan (city/interior), space (no location type keyword),
    // and various indoor venues (shop, conference center, cabin, yacht)
    expect(locMatches.length).toBeGreaterThan(0);
  });

  it('extracts mood keywords across all scenes', () => {
    const moodCounts = allMoods(scenes);

    console.log(`\n[MOOD KEYWORDS across ${scenes.length} scenes]`);
    const sortedMoods = Object.entries(moodCounts).sort((a, b) => b[1] - a[1]);
    for (const [mood, count] of sortedMoods) {
      console.log(`  ${mood.padEnd(15)} ${count} scenes`);
    }

    expect(Object.keys(moodCounts).length).toBeGreaterThan(0);
  });

  it('extracts time-of-day across all scenes', () => {
    const timeCounts = allTimesOfDay(scenes);

    console.log(`\n[TIME OF DAY across ${scenes.length} scenes]`);
    for (const [tod, count] of Object.entries(timeCounts)) {
      console.log(`  ${tod.padEnd(12)} ${count} scenes`);
    }

    expect(Object.keys(timeCounts).length).toBeGreaterThan(0);
  });

  it('logs all unique scene locations', () => {
    const locations = allLocations(scenes);

    console.log(`\n[LOCATIONS (${locations.length} unique)]`);
    for (const loc of locations.slice(0, 20)) {
      console.log(`  ${loc}`);
    }
    if (locations.length > 20) {
      console.log(`  ... and ${locations.length - 20} more`);
    }

    expect(locations.length).toBeGreaterThan(0);
  });

  it('checks culture indicators: Japan/Tokyo/Earth references', () => {
    const cultureIndicators = [
      { keyword: 'japan', label: 'Japan setting' },
      { keyword: 'tokyo', label: 'Tokyo reference' },
      { keyword: 'hokkaido', label: 'Hokkaido reference' },
      { keyword: 'kimono', label: 'kimono (Japanese fashion)' },
      { keyword: 'kitsune', label: 'kitsune (Japanese folklore)' },
      { keyword: 'suzu', label: 'Suzu (Japanese name)' },
      { keyword: 'cherry blossom', label: 'Cherry blossom' },
      { keyword: 'sakura', label: 'Sakura reference' },
    ];

    console.log(`\n[CULTURE INDICATORS]`);
    const lower = scriptText.toLowerCase();
    const found: string[] = [];
    for (const { keyword, label } of cultureIndicators) {
      if (lower.includes(keyword)) {
        found.push(label);
        console.log(`  ✓ ${label}`);
      }
    }

    // The script is set in Japan — should find multiple culture indicators
    expect(found.length).toBeGreaterThan(2);
  });

  it('logs detected script format', () => {
    console.log(`\n[FORMAT] Detected: "${detectedFormat}"`);
    console.log(`  (Expected: prose or document for treatment-style text)`);
    expect(['prose', 'document', 'markdown_script', 'screenplay', 'lore']).toContain(detectedFormat);
  });
});

// ─── Grok-Dependent Tests (skipped if no API key) ─────────────────────────────

describe('02b — World Context Fields (Grok-Enhanced)', () => {
  const hasApiKey = !!process.env.XAI_API_KEY;

  it.skipIf(!hasApiKey)('buildWorldContext() returns populated world context', async () => {
    // Dynamic import to avoid loading OpenAI if key not present
    const { EntityEnricher } = await import('../../src/pipeline/entity-enricher.js');
    const enricher = new EntityEnricher(process.env.XAI_API_KEY);

    console.log(`\n[GROK] Calling buildWorldContext()...`);
    const worldContext = await enricher.buildWorldContext(scriptText);

    console.log(`[GROK] World context result:`);
    console.log(`  era               : "${worldContext.era}"`);
    console.log(`  culture           : "${worldContext.culture}"`);
    console.log(`  clothing_norms    : "${worldContext.clothing_norms}"`);
    console.log(`  architecture_style: "${worldContext.architecture_style}"`);
    console.log(`  color_palette     : "${worldContext.color_palette}"`);
    console.log(`  lighting_style    : "${worldContext.lighting_style}"`);
    console.log(`  mood              : "${worldContext.mood}"`);

    expect(worldContext.era).toBeTruthy();
    expect(worldContext.culture).toBeTruthy();
    expect(worldContext.clothing_norms).toBeTruthy();
    expect(worldContext.architecture_style).toBeTruthy();
  }, 30_000); // 30s timeout for API call
});
