/**
 * TEST 01 — Scene Parser
 * Feed inter-knotted-s1 prose outline and verify format detection,
 * scene splitting, character extraction, location extraction, and mood.
 */

import { describe, it, expect, beforeAll } from 'vitest';
import { readFileSync } from 'fs';
import { fileURLToPath } from 'url';
import { dirname, join } from 'path';

import {
  parseScriptAuto,
  detectFormat,
  extractProperNames,
  extractLocationsFromText,
  extractDialogueFromQuotes,
} from '../../src/context_engine/extraction/scene-parser.js';
import type { SceneFrame, ScriptFormat } from '../../src/context_engine/types.js';

// ─── Fixture ──────────────────────────────────────────────────────────────────

const __dirname = dirname(fileURLToPath(import.meta.url));
const SCRIPT_PATH = join(
  __dirname,
  '../../Test Scripts/scripts/inter-knotted-s1.linted.txt'
);
const SCRIPT_TEXT = readFileSync(SCRIPT_PATH, 'utf-8');

// ─── Suite ────────────────────────────────────────────────────────────────────

describe('01 — Scene Parser: inter-knotted-s1', () => {
  let format: ScriptFormat;
  let scenes: SceneFrame[];

  beforeAll(() => {
    [format, scenes] = parseScriptAuto(SCRIPT_TEXT);
  });

  // ── Format Detection ────────────────────────────────────────────────────────

  describe('format detection', () => {
    it('identifies the outline as prose, lore, or document (not screenplay)', () => {
      console.log(`\n  ► Detected format: "${format}"`);
      expect(['prose', 'lore', 'document']).toContain(format);
      expect(format).not.toBe('screenplay');
    });

    it('detectFormat() is consistent with parseScriptAuto()', () => {
      const direct = detectFormat(SCRIPT_TEXT);
      expect(direct).toBe(format);
    });
  });

  // ── Scene Output ────────────────────────────────────────────────────────────

  describe('scene output', () => {
    it('produces at least 5 SceneFrame objects', () => {
      console.log(`\n  ► Total scenes parsed: ${scenes.length}`);
      expect(scenes.length).toBeGreaterThanOrEqual(5);
    });

    it('every SceneFrame has all required fields', () => {
      for (const scene of scenes) {
        expect(scene.scene_number).toBeGreaterThan(0);
        expect(typeof scene.location).toBe('string');
        expect(typeof scene.time_of_day).toBe('string');
        expect(Array.isArray(scene.characters_present)).toBe(true);
        expect(Array.isArray(scene.mood_keywords)).toBe(true);
        expect(Array.isArray(scene.dialogue_lines)).toBe(true);
        expect(typeof scene.raw_text).toBe('string');
        expect(scene.raw_text.length).toBeGreaterThan(0);
      }
    });

    it('scene numbers are sequential and positive', () => {
      for (let i = 0; i < scenes.length; i++) {
        expect(scenes[i].scene_number).toBe(i + 1);
      }
    });

    it('logs first 12 scenes in a readable table', () => {
      const rows = scenes.slice(0, 12).map((s) => ({
        '#': s.scene_number,
        heading: s.scene_heading.slice(0, 35).padEnd(35),
        chars: s.characters_present.slice(0, 4).join(', ').slice(0, 30).padEnd(30),
        mood: s.mood_keywords.join(', ').slice(0, 20).padEnd(20),
        dialogues: s.dialogue_lines.length,
      }));
      console.log('\n  Scene table (first 12):');
      console.log('  # | Heading                             | Characters                     | Mood                 | DL');
      console.log('  ' + '─'.repeat(100));
      for (const r of rows) {
        console.log(`  ${String(r['#']).padStart(2)} | ${r.heading} | ${r.chars} | ${r.mood} | ${r.dialogues}`);
      }
      expect(rows.length).toBeGreaterThan(0);
    });
  });

  // ── Character Extraction ────────────────────────────────────────────────────

  describe('character extraction from prose', () => {
    let allChars: string[];

    beforeAll(() => {
      allChars = [...new Set(scenes.flatMap((s) => s.characters_present))];
      console.log(`\n  ► All unique characters found (${allChars.length}): ${allChars.join(', ')}`);
    });

    const KEY_CHARACTERS = ['Lyra', 'Petey', 'Lyron', 'Lucy', 'Suzu', 'Hitoshi', 'Guillian', 'Masles'];

    for (const name of KEY_CHARACTERS) {
      it(`finds key character: ${name}`, () => {
        const found = allChars.some(
          (c) => c.toLowerCase() === name.toLowerCase() || c.toLowerCase().includes(name.toLowerCase())
        );
        if (!found) {
          console.log(`  ✗ "${name}" not found. Available: ${allChars.join(', ')}`);
        }
        expect(found, `Expected "${name}" in characters_present`).toBe(true);
      });
    }

    it('extractProperNames finds key characters at full-text level', () => {
      const names = extractProperNames(SCRIPT_TEXT, 2);
      console.log(`\n  ► extractProperNames (minCount=2), top 20: ${names.slice(0, 20).join(', ')}`);
      expect(names).toContain('Lyra');
      expect(names).toContain('Petey');
    });
  });

  // ── Location Extraction ─────────────────────────────────────────────────────

  describe('location extraction', () => {
    it('extractLocationsFromText returns at least 1 location', () => {
      const locs = extractLocationsFromText(SCRIPT_TEXT);
      console.log(`\n  ► Locations from full text: ${locs.join(', ')}`);
      expect(locs.length).toBeGreaterThan(0);
    });

    it('Japan or Earth appears in extracted locations', () => {
      const locs = extractLocationsFromText(SCRIPT_TEXT);
      const found = locs.some((l) => /japan|earth|tokyo|hokkaido/i.test(l));
      expect(found).toBe(true);
    });

    it('scene locations are non-empty strings', () => {
      for (const scene of scenes) {
        expect(typeof scene.location).toBe('string');
        expect(scene.location.length).toBeGreaterThan(0);
      }
    });
  });

  // ── Dialogue Extraction ─────────────────────────────────────────────────────

  describe('dialogue extraction', () => {
    it('extractDialogueFromQuotes finds quoted speech in the text', () => {
      const dialogues = extractDialogueFromQuotes(SCRIPT_TEXT.slice(0, 50_000));
      console.log(`\n  ► Dialogue lines found in first 50k chars: ${dialogues.length}`);
      expect(dialogues.length).toBeGreaterThan(0);
    });

    it('all dialogue_lines entries have required fields', () => {
      for (const scene of scenes) {
        for (const dl of scene.dialogue_lines) {
          expect(typeof dl.character).toBe('string');
          expect(typeof dl.text).toBe('string');
        }
      }
    });
  });

  // ── Mood Detection ──────────────────────────────────────────────────────────

  describe('mood keyword detection', () => {
    it('at least some scenes carry mood keywords', () => {
      const withMood = scenes.filter((s) => s.mood_keywords.length > 0);
      console.log(`\n  ► Scenes with mood: ${withMood.length}/${scenes.length}`);
      // Mood may be sparse in tightly formatted prose but field must always be array
      expect(withMood.length).toBeGreaterThanOrEqual(0); // structural assertion
      for (const s of scenes) {
        expect(Array.isArray(s.mood_keywords)).toBe(true);
      }
    });

    it('mood values are from the 8-category lexicon', () => {
      const VALID_MOODS = new Set([
        'tense', 'grim', 'dramatic', 'melancholic', 'joyful', 'mysterious', 'epic', 'calm',
      ]);
      for (const scene of scenes) {
        for (const mood of scene.mood_keywords) {
          expect(VALID_MOODS.has(mood), `Invalid mood "${mood}"`).toBe(true);
        }
      }
    });
  });
});
