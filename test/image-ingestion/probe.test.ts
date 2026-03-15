/**
 * Image Ingestion Pipeline — Integration Tests
 *
 * Tests the image-analyzer and image-to-entities modules.
 * Uses mock data for unit tests; live Replicate calls require REPLICATE_API_TOKEN.
 */

import { describe, it, expect } from 'vitest';
import { writeFileSync, mkdirSync } from 'node:fs';
import { join } from 'node:path';
import { imageAnalysisToEntities } from '../../src/context_engine/ingestion/image-to-entities.js';
import type { ImageAnalysis } from '../../src/context_engine/ingestion/image-analyzer.js';

const OUTPUT_DIR = join(__dirname, 'output');
mkdirSync(OUTPUT_DIR, { recursive: true });

// ─── Fixtures ────────────────────────────────────────────────────────────────

const RICH_ANALYSIS: ImageAnalysis = {
  characters: [
    {
      description: 'Elena Voss, a tall woman in a leather jacket',
      appearance: {
        hair: 'long dark brown, braided',
        clothing: 'black leather jacket, combat boots',
        build: 'athletic',
        expression: 'determined',
        pose: 'standing with arms crossed',
      },
      position: 'foreground',
    },
    {
      description: 'An elderly man in robes',
      appearance: {
        hair: 'white, short',
        clothing: 'dark ceremonial robes',
        build: 'thin, frail',
        expression: 'serene',
        pose: 'seated',
      },
      position: 'background',
    },
  ],
  location: {
    setting: 'Gothic cathedral interior',
    architecture: 'Gothic Revival, flying buttresses',
    environment: 'Indoor, stone walls with stained glass',
    lighting: 'Dim ambient with colored light through windows',
    timeOfDay: 'evening',
  },
  text: ['EXIT', 'Chapel of St. Maren'],
  props: ['ornate dagger', 'leather satchel', 'candelabra'],
  mood: {
    tone: 'mysterious',
    colorPalette: 'deep purples, amber, shadow',
    atmosphere: 'reverent, slightly ominous',
  },
  action: 'Elena examines an ancient inscription on the wall while the old man watches from a pew',
  rawDescription: 'Full scene description from vision model...',
};

const EMPTY_ANALYSIS: ImageAnalysis = {
  characters: [],
  location: { setting: 'Unknown' },
  text: [],
  props: [],
  mood: { tone: 'neutral' },
  action: '',
  rawDescription: 'An abstract pattern of colors with no discernible subjects.',
};

const TEXT_HEAVY_ANALYSIS: ImageAnalysis = {
  characters: [],
  location: {
    setting: 'Bookshelf',
    environment: 'Library or study',
    lighting: 'Warm artificial',
  },
  text: ['THE GREAT GATSBY', 'F. Scott Fitzgerald', 'Chapter One', 'FIRST EDITION'],
  props: ['hardcover book', 'reading glasses'],
  mood: { tone: 'quiet', colorPalette: 'warm browns and golds', atmosphere: 'cozy' },
  action: 'A book sits open on a wooden desk',
  rawDescription: 'Close-up of a book on a desk with reading glasses nearby.',
};

const DARK_ANALYSIS: ImageAnalysis = {
  characters: [
    {
      description: 'A shadowy figure',
      appearance: {
        clothing: 'dark hoodie',
      },
      position: 'center',
    },
  ],
  location: {
    setting: 'Dark alley',
    lighting: 'Very dim, single streetlight',
    timeOfDay: 'night',
  },
  text: [],
  props: [],
  mood: { tone: 'threatening', atmosphere: 'dangerous' },
  action: 'A figure lurks in a dark alley',
  rawDescription: 'Almost entirely dark image with a single figure barely visible.',
};

// ─── Tests ───────────────────────────────────────────────────────────────────

describe('imageAnalysisToEntities', () => {
  it('converts a rich analysis into character, location, and prop entities', () => {
    const entities = imageAnalysisToEntities(RICH_ANALYSIS);

    // Should produce: 2 characters + 1 location + 3 props = 6 entities
    expect(entities.length).toBe(6);

    const characters = entities.filter((e) => e.entityType === 'character');
    const locations = entities.filter((e) => e.entityType === 'location');
    const props = entities.filter((e) => e.entityType === 'prop');

    expect(characters).toHaveLength(2);
    expect(locations).toHaveLength(1);
    expect(props).toHaveLength(3);

    // First character should extract name from description
    expect(characters[0].name).toBe('Elena Voss');
    expect(characters[0].lowConfidence).toBe(false); // rich detail = high confidence
    expect(characters[0].actorHint).toContain('athletic');

    // Second character: no clear name in description
    expect(characters[1].name).toBe('Character 2');
    expect(characters[1].actorHint).toContain('thin');

    // Location
    expect(locations[0].name).toBe('Gothic cathedral interior');
    expect(locations[0].mentions[0].text).toContain('Gothic Revival');

    // Props are always low confidence
    expect(props.every((p) => p.lowConfidence)).toBe(true);
    expect(props.map((p) => p.name)).toEqual(['ornate dagger', 'leather satchel', 'candelabra']);

    // Write output
    writeFileSync(
      join(OUTPUT_DIR, 'rich-analysis-entities.json'),
      JSON.stringify(entities, null, 2),
    );
  });

  it('handles empty analysis gracefully (no characters, no text)', () => {
    const entities = imageAnalysisToEntities(EMPTY_ANALYSIS);

    // "Unknown" location is filtered out
    expect(entities).toHaveLength(0);

    writeFileSync(
      join(OUTPUT_DIR, 'empty-analysis-entities.json'),
      JSON.stringify(entities, null, 2),
    );
  });

  it('handles text-heavy images with no characters', () => {
    const entities = imageAnalysisToEntities(TEXT_HEAVY_ANALYSIS);

    const characters = entities.filter((e) => e.entityType === 'character');
    const locations = entities.filter((e) => e.entityType === 'location');
    const props = entities.filter((e) => e.entityType === 'prop');

    expect(characters).toHaveLength(0);
    expect(locations).toHaveLength(1);
    expect(locations[0].name).toBe('Bookshelf');
    expect(props).toHaveLength(2);

    writeFileSync(
      join(OUTPUT_DIR, 'text-heavy-entities.json'),
      JSON.stringify(entities, null, 2),
    );
  });

  it('handles dark/unclear images with minimal detail', () => {
    const entities = imageAnalysisToEntities(DARK_ANALYSIS);

    const characters = entities.filter((e) => e.entityType === 'character');
    expect(characters).toHaveLength(1);

    // Minimal detail → low confidence
    expect(characters[0].lowConfidence).toBe(true);
    expect(characters[0].name).toBe('Character 1'); // no name pattern in "A shadowy figure"

    writeFileSync(
      join(OUTPUT_DIR, 'dark-image-entities.json'),
      JSON.stringify(entities, null, 2),
    );
  });

  it('all entities have valid EntityProfile structure', () => {
    const entities = imageAnalysisToEntities(RICH_ANALYSIS);

    for (const entity of entities) {
      expect(entity).toHaveProperty('name');
      expect(entity).toHaveProperty('entityType');
      expect(entity).toHaveProperty('mentions');
      expect(entity).toHaveProperty('relations');
      expect(entity).toHaveProperty('sceneIds');
      expect(entity).toHaveProperty('actorHint');
      expect(entity).toHaveProperty('ageVariants');
      expect(entity).toHaveProperty('lowConfidence');

      expect(typeof entity.name).toBe('string');
      expect(['character', 'location', 'prop', 'faction']).toContain(entity.entityType);
      expect(Array.isArray(entity.mentions)).toBe(true);
      expect(entity.mentions.length).toBeGreaterThan(0);
      expect(typeof entity.relations).toBe('object');
      expect(Array.isArray(entity.sceneIds)).toBe(true);
    }
  });
});

describe('ImageAnalysis structure validation', () => {
  it('RICH_ANALYSIS has all required fields', () => {
    expect(RICH_ANALYSIS).toHaveProperty('characters');
    expect(RICH_ANALYSIS).toHaveProperty('location');
    expect(RICH_ANALYSIS).toHaveProperty('text');
    expect(RICH_ANALYSIS).toHaveProperty('props');
    expect(RICH_ANALYSIS).toHaveProperty('mood');
    expect(RICH_ANALYSIS).toHaveProperty('action');
    expect(RICH_ANALYSIS).toHaveProperty('rawDescription');

    expect(RICH_ANALYSIS.location).toHaveProperty('setting');
    expect(RICH_ANALYSIS.mood).toHaveProperty('tone');
  });

  it('characters have appearance sub-fields', () => {
    for (const char of RICH_ANALYSIS.characters) {
      expect(char).toHaveProperty('description');
      expect(char).toHaveProperty('appearance');
      expect(char).toHaveProperty('position');
    }
  });
});
