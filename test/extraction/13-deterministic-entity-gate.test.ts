/**
 * Unit rules for the deterministic gate — synthetic fixtures only.
 * Do not hardcode franchise / project entity names here.
 */
import { describe, it, expect } from 'vitest';
import {
  gateEntitiesDeterministic,
  isMorphologicalRelative,
  isEthnonymPair,
} from '../../src/context_engine/extraction/deterministic-entity-gate.js';

describe('13 — deterministic entity gate unit rules', () => {
  it('detects morphological / ethnonym relatives generically', () => {
    // stem + ethnonym / plural
    expect(isMorphologicalRelative('Mira', 'Miran')).toBe(true);
    expect(isMorphologicalRelative('Mira', 'Mirans')).toBe(true);
    expect(isEthnonymPair('Valen', 'Valenese')).toBe(true);
    // multi-word containment is not morphology
    expect(isMorphologicalRelative('Ada', 'Ada Corwin')).toBe(false);
    expect(isEthnonymPair('Ada', 'Mira')).toBe(false);
  });

  it('drops prose noise and bare ethnonym adjectives', () => {
    const text = 'Tonight Thirty Wait Chinese people watched. Ada sewed a suit.';
    const { seeds } = gateEntitiesDeterministic(text, [
      { name: 'Tonight', entityType: 'character', mentionCount: 4, confidence: 0.7, aliases: [] },
      { name: 'Thirty', entityType: 'character', mentionCount: 3, confidence: 0.7, aliases: [] },
      { name: 'Wait', entityType: 'character', mentionCount: 5, confidence: 0.7, aliases: [] },
      { name: 'Chinese', entityType: 'character', mentionCount: 6, confidence: 0.7, aliases: [] },
      { name: 'Ada', entityType: 'character', mentionCount: 10, confidence: 0.8, aliases: [] },
    ]);
    const names = seeds.map((s) => s.name.toLowerCase());
    expect(names).toContain('ada');
    expect(names).not.toContain('tonight');
    expect(names).not.toContain('thirty');
    expect(names).not.toContain('wait');
    expect(names).not.toContain('chinese');
  });

  it('collapses repeated surname title forms', () => {
    const text = 'Dr. Corwin Corwin adjusted the dial. Dr. Corwin smiled.';
    const { seeds } = gateEntitiesDeterministic(text, [
      {
        name: 'Dr. Corwin Corwin',
        entityType: 'character',
        mentionCount: 5,
        confidence: 0.8,
        aliases: ['Corwin', 'Dr. Corwin'],
      },
    ]);
    expect(seeds.some((s) => /corwin/i.test(s.name) && !/corwin corwin/i.test(s.name))).toBe(true);
  });

  it('types celestial/preposition locations and keeps characters with agency', () => {
    const text = [
      'On Earth, Ada turned off the television in Riven City.',
      'Mira paced her quarters. Mira said, "I want to go."',
      'The Northwind Coalition sent a way team.',
    ].join(' ');
    const { seeds } = gateEntitiesDeterministic(text, [
      { name: 'Earth', entityType: 'character', mentionCount: 8, confidence: 0.7, aliases: [] },
      { name: 'Ada', entityType: 'character', mentionCount: 12, confidence: 0.8, aliases: [] },
      { name: 'Mira', entityType: 'location', mentionCount: 20, confidence: 0.7, aliases: [] },
      { name: 'Northwind', entityType: 'character', mentionCount: 3, confidence: 0.6, aliases: [] },
      { name: 'The Northwind Coalition', entityType: 'faction', mentionCount: 4, confidence: 0.85, aliases: [] },
      { name: 'Riven City', entityType: 'location', mentionCount: 3, confidence: 0.8, aliases: [] },
    ]);

    const by = Object.fromEntries(seeds.map((s) => [s.name.toLowerCase(), s]));
    expect(by['earth']?.entityType).toBe('location');
    expect(by['ada']?.entityType).toBe('character');
    expect(by['mira']?.entityType).toBe('character');
    expect(Object.keys(by).some((k) => k.includes('coalition'))).toBe(true);
    expect(by['northwind']).toBeUndefined();
  });

  it('discovers multi-word ships from structural vessel cues', () => {
    const text = 'The patrol vessel, the Silver Meridian, exited the hangar.';
    const { seeds } = gateEntitiesDeterministic(text, [
      { name: 'Silver', entityType: 'character', mentionCount: 3, confidence: 0.7, aliases: [] },
      { name: 'Meridian', entityType: 'character', mentionCount: 3, confidence: 0.7, aliases: [] },
    ]);
    const ship = seeds.find((s) => /silver\s+meridian/i.test(s.name));
    expect(ship).toBeTruthy();
    expect(ship!.entityType).toBe('location');
  });

  it('drops generic establishment nouns and heading-lead fragments', () => {
    const text =
      'Mei watches from Lu Xian brothel. Brothel is crowded. Joined Northwind Coalition flags wave. Female Valen architecture towers.';
    const { seeds } = gateEntitiesDeterministic(text, [
      { name: 'Mei', entityType: 'character', mentionCount: 8, confidence: 0.8, aliases: [] },
      { name: 'Brothel', entityType: 'character', mentionCount: 5, confidence: 0.7, aliases: [] },
      { name: 'Lu Xian', entityType: 'character', mentionCount: 4, confidence: 0.7, aliases: [] },
      { name: 'Joined Northwind Coalition', entityType: 'faction', mentionCount: 2, confidence: 0.7, aliases: [] },
      { name: 'Female Valen', entityType: 'character', mentionCount: 3, confidence: 0.7, aliases: [] },
    ]);
    const names = seeds.map((s) => s.name.toLowerCase());
    expect(names).toContain('mei');
    expect(names).not.toContain('brothel');
    expect(names.some((n) => n.includes('joined'))).toBe(false);
    expect(names.some((n) => n.includes('female'))).toBe(false);
  });

  it('keeps florist/person names as characters over weak location cues', () => {
    const text =
      'From a distance she falls in love with the florist Lin. Lin cares for his flowers. She sends a note to Lin.';
    const { seeds } = gateEntitiesDeterministic(text, [
      { name: 'Lin', entityType: 'location', mentionCount: 8, confidence: 0.7, aliases: [] },
      { name: 'Mei', entityType: 'character', mentionCount: 10, confidence: 0.8, aliases: [] },
    ]);
    const lin = seeds.find((s) => s.name.toLowerCase() === 'lin');
    expect(lin?.entityType).toBe('character');
  });
});
